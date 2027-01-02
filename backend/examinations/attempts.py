from datetime import timedelta
from secrets import SystemRandom
from uuid import uuid4

from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from proctoring.views import record_event
from .evaluation import try_evaluate
from .models import Attempt, Examination, PresentedQuestion, Question

rng = SystemRandom()


@transaction.atomic
def expire(query):
    due = query.select_for_update().filter(status='ACTIVE', deadline__lte=timezone.now())
    ids = list(due.order_by('pk').values_list('pk', flat=True))
    if ids:
        Attempt.objects.filter(pk__in=ids, status='ACTIVE').update(
            status='EXPIRED', submitted_at=F('deadline'), reason='TIME_EXPIRED')
        for pk in ids:
            try_evaluate(pk)
    return len(ids)


def begin(exam, user, now):
    attempt = Attempt.objects.create(
        examination=exam, candidate=user, started_at=now,
        deadline=min(exam.end_time, now + timedelta(minutes=exam.duration_minutes)))
    Examination.objects.filter(pk=exam.pk, first_attempt_at=None).update(first_attempt_at=now)
    questions = list(exam.questions.order_by('position'))
    if exam.randomize_questions:
        rng.shuffle(questions)
    items = []
    for position, q in enumerate(questions):
        options = [dict(id=uuid4().hex, text=text) for text in q.options]
        if exam.randomize_options and q.kind != Question.Kind.TRUE_FALSE:
            rng.shuffle(options)
        items.append(PresentedQuestion(
            attempt=attempt, question=q, position=position, text=q.text, kind=q.kind,
            marks=q.marks, options=options, visited=position == 0))
    PresentedQuestion.objects.bulk_create(items)
    return attempt


def state(attempt, full=False):
    data = dict(webcam_monitoring=attempt.examination.webcam_monitoring, id=attempt.pk, title=attempt.examination.title, status=attempt.status,
                reason=attempt.reason, submitted_at=attempt.submitted_at, deadline=attempt.deadline,
                current=attempt.current, revision=attempt.revision, auto_submit=attempt.examination.auto_submit)
    if full and attempt.status == 'ACTIVE':
        data['items'] = list(attempt.items.values(
            'id', 'text', 'kind', 'marks', 'options', 'selected', 'marked', 'visited', 'saved_at'))
    return Response(dict(data, server_time=timezone.now()), headers={'Cache-Control': 'no-store'})


class Change(serializers.Serializer):
    item = serializers.IntegerField(min_value=1, max_value=2**63-1)
    selected = serializers.ListField(child=serializers.CharField(max_length=32), allow_empty=True)
    marked = serializers.BooleanField()


class AttemptActions:
    @action(detail=True, methods=['post'])
    @transaction.atomic
    def events(self, request, pk=None):
        exam = self.get_object()
        attempt = get_object_or_404(Attempt.objects.select_for_update(), examination=exam,
                                    candidate=request.user)
        return record_event(attempt, exam, request.data)

    @action(detail=True, methods=['get', 'post'])
    @transaction.atomic
    def attempt(self, request, pk=None):
        if request.method == 'POST' and not isinstance(request.data, dict):
            raise serializers.ValidationError('Expected an object.')
        # Lock before reading the clock or checking whether a concurrent start won.
        exam = get_object_or_404(Examination.objects.select_for_update(), pk=self.get_object().pk,
                                 status=Examination.Status.SCHEDULED, published_at__isnull=False)
        query = Attempt.objects.select_for_update().filter(examination=exam, candidate=request.user)
        attempt = query.first()
        now = timezone.now()
        if now < exam.start_time:
            return Response({'detail': 'Examination has not started.'}, status=403)
        if not attempt:
            if now >= exam.end_time:
                return Response({'detail': 'Examination closed.'}, status=403)
            if exam.webcam_monitoring:
                if request.method == 'GET':
                    return Response(dict(status='READINESS', title=exam.title, webcam_monitoring=True,
                                         auto_submit=exam.auto_submit), headers={'Cache-Control': 'no-store'})
                if request.data.get('camera_ready') is not True:
                    raise serializers.ValidationError('Complete webcam readiness first.')
            if request.method != 'POST' or request.data.get('confirm') is not True:
                return Response({'detail': 'Confirm start on the dashboard.'}, status=400)
            attempt = begin(exam, request.user, now)
        if expire(query):
            attempt.refresh_from_db()
        return state(attempt, full=True)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def progress(self, request, pk=None):
        if not isinstance(request.data, dict):
            raise serializers.ValidationError('Expected an object.')
        exam = self.get_object()
        attempt = get_object_or_404(Attempt.objects.select_for_update(), examination=exam,
                                    candidate=request.user)
        query = Attempt.objects.filter(pk=attempt.pk)
        if expire(query):
            attempt.refresh_from_db()
        if attempt.status != 'ACTIVE':
            return state(attempt, full=False) if request.data.get('submit') else Response(
                {'detail': 'Attempt closed.'}, status=410)
        if timezone.now() < exam.start_time:
            return Response(status=403)
        if type(request.data.get('revision')) is not int or request.data['revision'] != attempt.revision:
            return Response({'detail': 'Attempt changed in another request.'}, status=409)
        submit = request.data.get('submit') is True
        if not submit:
            change = Change(data=request.data)
            change.is_valid(raise_exception=True)
            values = change.validated_data
            item = get_object_or_404(attempt.items, pk=values['item'])
            selected = values['selected']
            if (len(set(selected)) != len(selected)
                    or not set(selected) <= {o['id'] for o in item.options}
                    or (item.kind != Question.Kind.MULTIPLE and len(selected) > 1)):
                raise serializers.ValidationError('Invalid selection.')
        now = timezone.now()
        if now >= attempt.deadline:
            expire(query)
            attempt.refresh_from_db()
            return state(attempt) if submit else Response(status=410)
        if submit:
            attempt.status = 'SUBMITTED'
            attempt.reason = 'MANUAL'
            attempt.submitted_at = now
        else:
            item.selected, item.marked = selected, values['marked']
            item.visited, item.saved_at = True, now
            item.save(update_fields=['selected', 'marked', 'visited', 'saved_at'])
            attempt.current = item.position
        attempt.revision += 1
        attempt.save()
        if submit:
            try_evaluate(attempt.pk)
        return state(attempt)
