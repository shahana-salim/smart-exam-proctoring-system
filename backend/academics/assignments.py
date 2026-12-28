from django.db import IntegrityError, transaction
from django.db.models import Count, F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Institution, User
from accounts.permissions import HasRole
from .models import Allocation, Batch, Enrollment, Subject
from .views import available, scoped


class RecordID(serializers.IntegerField):
    def __init__(self, **kwargs):
        super().__init__(min_value=1, max_value=2**63 - 1, **kwargs)


class Entry(serializers.Serializer):
    user = RecordID()
    roll_number = serializers.CharField(max_length=48, required=False)
    registration_number = serializers.CharField(max_length=80, required=False, allow_blank=True)


class Change(serializers.Serializer):
    operation = serializers.ChoiceField(choices=['add', 'edit', 'deactivate', 'reactivate'])
    record = RecordID(required=False)
    batch = RecordID(required=False)
    subject = RecordID(required=False)
    entries = Entry(many=True, required=False, allow_empty=False, max_length=500)

    def validate(self, data):
        if data['operation'] != 'add' and 'record' not in data:
            raise ValidationError('Choose a record.')
        if data['operation'] in ('add', 'edit'):
            if not data.get('batch') or not data.get('entries'):
                raise ValidationError('Select a batch and at least one account.')
            ids = [entry['user'] for entry in data['entries']]
            if len(set(ids)) != len(ids):
                raise ValidationError('Select each account only once.')
        return data


def members(model, institution):
    role = User.Role.CANDIDATE if model == Enrollment else User.Role.EXAMINER
    return User.objects.filter(institution=institution, is_superuser=False, role=role)


def records(model, institution):
    rows = model.objects.filter(user__in=members(model, institution),
                                batch__programme__department__institution=institution,
                                batch__current_semester__programme=F('batch__programme'))
    if model == Allocation:
        rows = rows.filter(subject__semester__programme=F('batch__programme'))
    return rows


def close(row):
    row.ended_at = timezone.now()
    row.save(update_fields=['ended_at'])


def apply_change(model, institution, data):
    operation = data['operation']
    previous = None
    if operation != 'add':
        previous = get_object_or_404(records(model, institution), pk=data['record'])
        if bool(previous.ended_at) != (operation == 'reactivate'):
            raise ValidationError('Record status has changed. Refresh and try again.')
        if operation == 'deactivate':
            close(previous)
            return
        if operation == 'reactivate':
            entry = {'user': previous.user_id}
            if model == Enrollment:
                entry.update(roll_number=previous.roll_number, registration_number=previous.registration_number)
            else:
                data['subject'] = previous.subject_id
            data.update(batch=previous.batch_id, entries=[entry])
        elif [entry['user'] for entry in data['entries']] != [previous.user_id]:
            raise ValidationError('Edit the original account only.')

    batch = get_object_or_404(Batch, pk=data['batch'], **scoped(Batch, institution))
    if batch.current_semester.programme_id != batch.programme_id or not available(batch):
        raise ValidationError('Select an active batch with an active programme and current semester.')
    if model == Allocation:
        subject = Subject.objects.filter(pk=data.get('subject'), semester=batch.current_semester, is_active=True).first()
        if not subject:
            raise ValidationError('Choose an active subject in the current semester of this batch.')

    users = members(model, institution).select_for_update().filter(
        is_active=True, pk__in=[entry['user'] for entry in data['entries']]
    ).in_bulk()
    if len(users) != len(data['entries']):
        raise ValidationError('Select active accounts with the correct role in this institution.')

    # Close and replace in the same transaction. A conflict rolls back the closure too.
    if operation == 'edit':
        close(previous)
    for entry in data['entries']:
        user = users[entry['user']]
        if model == Enrollment:
            roll = entry.get('roll_number')
            if not roll:
                raise ValidationError(f'Enter a roll number for {user.username}.')
            if Enrollment.objects.filter(user=user, ended_at=None).exists():
                raise ValidationError(f'{user.username} is already enrolled. Edit that enrollment to transfer.')
            if Enrollment.objects.filter(batch=batch, roll_number__iexact=roll).exclude(user=user).exists():
                raise ValidationError(f'Roll number {roll} is already assigned in this batch.')
            Enrollment.objects.create(batch=batch, user=user, roll_number=roll,
                                      registration_number=entry.get('registration_number', ''))
        else:
            if Allocation.objects.filter(user=user, batch=batch, subject=subject, ended_at=None).exists():
                raise ValidationError(f'{user.username} already has this allocation.')
            Allocation.objects.create(user=user, batch=batch, subject=subject)


class Assignments(APIView):
    permission_classes = [HasRole]
    allowed_roles = [User.Role.ADMIN]
    model = None

    def get(self, request, institution_id):
        institution = get_object_or_404(Institution, pk=institution_id)
        return Response({
            'users': list(members(self.model, institution).order_by('username').values(
                'id', 'username', 'email', 'is_active')),
            'rows': list(records(self.model, institution).values()),
        })

    def post(self, request, institution_id):
        form = Change(data=request.data)
        if not form.is_valid():
            errors = form.errors.get('entries')
            if isinstance(errors, dict):
                raise ValidationError(next(iter(errors.values())))
            if isinstance(errors, list):
                for index, error in enumerate(errors, 1):
                    if error and isinstance(error, dict):
                        field, messages = next(iter(error.items()))
                        raise ValidationError(f'Account {index}, {field.replace("_", " ")}: {messages[0]}')
            raise ValidationError(form.errors)
        try:
            with transaction.atomic():
                institution = get_object_or_404(Institution.objects.select_for_update(), pk=institution_id)
                apply_change(self.model, institution, form.validated_data)
        except IntegrityError:
            raise ValidationError('Conflicting assignment. Refresh and check for duplicates.')
        return self.get(request, institution_id)


def current(model, institution):
    rows = records(model, institution).filter(
        ended_at=None, user__is_active=True, batch__is_active=True, batch__programme__is_active=True,
        batch__programme__department__is_active=True, batch__current_semester__is_active=True,
    )
    if model == Allocation:
        rows = rows.filter(subject__is_active=True, subject__semester=F('batch__current_semester'))
    return rows


class MyAcademics(APIView):
    permission_classes = [HasRole]
    allowed_roles = [User.Role.CANDIDATE, User.Role.EXAMINER]

    def get(self, request):
        user = request.user
        institution = user.institution
        if not institution or not institution.is_active:
            return Response([])
        model = Enrollment if user.effective_role == User.Role.CANDIDATE else Allocation
        rows = current(model, institution).filter(user=user).select_related(
            'batch__programme__department', 'batch__current_semester')
        if model == Allocation:
            rows = rows.select_related('subject')
            counts = dict(current(Enrollment, institution).filter(batch_id__in=rows.values('batch_id'))
                          .order_by().values_list('batch_id').annotate(total=Count('pk')))
        result = []
        for row in rows:
            batch = row.batch
            item = dict(institution=institution.name, department=batch.programme.department.name,
                        programme=batch.programme.name, batch=batch.name, semester=batch.current_semester.name)
            if model == Enrollment:
                item.update(roll_number=row.roll_number)
            else:
                item.update(subject=row.subject.name, subject_code=row.subject.code,
                            candidate_count=counts.get(batch.pk, 0))
            result.append(item)
        return Response(result)
