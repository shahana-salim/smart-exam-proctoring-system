"""Draft-only targeting. Bind to specific academic records, never future batch membership."""
from django.db.models import F
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from academics.assignments import RecordID, current
from academics.models import Allocation, Enrollment
from .models import CandidateAssignment


def authorized(user):
    return current(Allocation, user.institution).filter(
        user=user, batch__programme__department__institution__is_active=True,
    ).select_related('batch__programme__department', 'subject__semester')


def option(row):
    programme = row.batch.programme
    return dict(id=row.pk, programme_id=programme.pk, programme=programme.name,
                department=programme.department.name, subject_id=row.subject_id,
                subject=row.subject.name, code=row.subject.code, semester=row.subject.semester.name,
                batch_id=row.batch_id, batch=row.batch.name)


class Target(serializers.Serializer):
    subject = RecordID(allow_null=True)
    allocations = serializers.ListField(child=RecordID())
    confirm_removals = serializers.ListField(child=RecordID(), required=False)

    def validate(self, data):
        if 'subject' not in data or 'allocations' not in data:
            raise ValidationError('Send both the subject and the selected allocations when changing academic links.')
        choices = authorized(self.context['request'].user).filter(subject_id=data['subject'])
        ids = data['allocations']
        if data['subject'] and not choices.exists():
            raise ValidationError('Choose a currently allocated subject.')
        if len(ids) != choices.filter(pk__in=ids).count():
            raise ValidationError('Choose distinct, authorized batches for this subject.')
        return data


def set_target(exam, target):
    ids = target['allocations']
    affected = exam.assignments.filter(removed_at=None).exclude(allocation_id__in=ids)
    if set(affected.values_list('pk', flat=True)) != set(target.get('confirm_removals', [])):
        raise ValidationError('Assignments would change. Review affected candidates and confirm removal before saving.')
    affected.update(removed_at=timezone.now())
    exam.allocations.set(ids)


def selected(exam, user):
    return authorized(user).filter(
        examination=exam, examination__creator=user, examination__institution_id=user.institution_id,
        subject_id=F('examination__academic_subject_id'),
    )


def eligible(exam, user):
    return current(Enrollment, user.institution).filter(
        batch_id__in=selected(exam, user).values('batch_id')
    ).select_related('user', 'batch__programme', 'batch__current_semester')


def eligible_assignments(exam):
    """Recheck stored assignments against live records before any future use."""
    return exam.assignments.filter(
        removed_at=None, allocation__in=selected(exam, exam.creator),
        enrollment__in=eligible(exam, exam.creator), candidate_id=F('enrollment__user_id'),
        allocation__batch_id=F('enrollment__batch_id'),
    )


def roster(exam, user):
    valid = set(selected(exam, user).values_list('pk', flat=True))
    verified = set(eligible_assignments(exam).values_list('pk', flat=True))
    available = {row.pk: row for row in eligible(exam, user)}
    assignments = exam.assignments.filter(removed_at=None).select_related(
        'enrollment__user', 'enrollment__batch__programme', 'enrollment__batch__current_semester',
        'allocation__subject__semester')
    rows = []

    def append(enrollment, assignment=None, issue=''):
        batch = enrollment.batch
        account = enrollment.user
        visible = account.institution_id == exam.institution_id and account.effective_role == 'CANDIDATE'
        semester = assignment.allocation.subject.semester if assignment else batch.current_semester
        rows.append(dict(
            enrollment=enrollment.pk, assignment=assignment.pk if assignment else None,
            allocation=assignment.allocation_id if assignment else None, issue=issue,
            name=(account.get_full_name() or account.username) if visible else 'Unavailable account',
            roll=enrollment.roll_number, programme=batch.programme.name, batch=batch.name,
            batch_id=batch.pk, semester=semester.name,
        ))

    for assignment in assignments:
        enrollment = assignment.enrollment
        issue = ''
        if assignment.allocation_id not in valid or assignment.allocation.batch_id != enrollment.batch_id:
            issue = 'Examiner allocation or academic link is no longer active.'
        elif assignment.pk not in verified:
            issue = 'Enrollment ended or candidate is inactive.'
        append(enrollment, assignment, issue)
        available.pop(enrollment.pk, None)
    for enrollment in available.values():
        append(enrollment)
    return {'rows': rows, 'authorized': sorted(valid)}


class RosterChange(serializers.Serializer):
    operation = serializers.ChoiceField(choices=['assign', 'remove'])
    ids = serializers.ListField(child=RecordID(), allow_empty=False)

    def validate_ids(self, ids):
        if len(ids) != len(set(ids)):
            raise ValidationError('Select each candidate once.')
        return ids


def change_roster(exam, user, payload):
    form = RosterChange(data=payload)
    form.is_valid(raise_exception=True)
    ids = form.validated_data['ids']
    existing = exam.assignments.filter(removed_at=None)
    if form.validated_data['operation'] == 'remove':
        rows = existing.filter(pk__in=ids)
        if rows.count() != len(ids):
            raise ValidationError('Some assignments have changed. Refresh and try again.')
        rows.update(removed_at=timezone.now())
    else:
        allocations = {row.batch_id: row for row in selected(exam, user)}
        enrollments = list(eligible(exam, user).filter(pk__in=ids))
        if len(enrollments) != len(ids):
            raise ValidationError('Some candidates are no longer eligible. Check the batch and current allocation.')
        if existing.filter(candidate_id__in=[row.user_id for row in enrollments]).exists():
            raise ValidationError('A candidate is already assigned. Remove any previous assignment first.')
        CandidateAssignment.objects.bulk_create([
            CandidateAssignment(examination=exam, candidate_id=row.user_id, enrollment=row,
                                allocation=allocations[row.batch_id]) for row in enrollments
        ])
    exam.save(update_fields=['updated_at'])
