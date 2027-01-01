from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Count, F, Q, Sum, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import Institution, User
from accounts.permissions import HasRole

from .models import BankQuestion, CandidateAssignment, Examination, Question
from .performance import PerformanceActions
from .attempts import AttemptActions, expire, Attempt
from .assignment import authorized, option, roster, change_roster
from .serializers import (
    BankClassificationSerializer, BankQuestionSerializer, CandidateQuestionSerializer,
    ExaminationSerializer, QuestionOrderSerializer,
    QuestionSerializer, AssignedExamSerializer, readiness,
)


class ExaminerDrafts:
    permission_classes = [HasRole]
    allowed_roles = (User.Role.EXAMINER,)

    def drafts(self):
        return self.owned().filter(status=Examination.Status.DRAFT)

    def owned(self):
        user = self.request.user
        return Examination.objects.filter(
            creator=user, institution_id=user.institution_id,
            institution__is_active=True,
        )


    def bank(self):
        user = self.request.user
        return BankQuestion.objects.filter(
            creator=user, institution_id=user.institution_id, institution__is_active=True,
        ).filter(Q(source=Question.Source.MANUAL) |
                 Q(source=Question.Source.AI_PDF, approved_at__isnull=False))


class BankQuestionViewSet(ExaminerDrafts, viewsets.ModelViewSet):
    serializer_class = BankQuestionSerializer
    http_method_names = ['get', 'post', 'put', 'delete', 'head', 'options']

    def get_queryset(self):
        rows = self.bank()
        params = self.request.query_params
        for field in ('subject', 'topic', 'difficulty', 'kind'):
            if params.get(field):
                rows = rows.filter(**{field + '__iexact': params[field]})
        search = params.get('search', '').strip()
        if search:
            rows = rows.filter(Q(text__icontains=search) | Q(subject__icontains=search) |
                               Q(topic__icontains=search))
        return rows

    def perform_create(self, serializer):
        user = self.request.user
        serializer.save(creator=user, institution=user.institution)


def question_data(item, key):
    return {
        'text': item.text, 'kind': item.kind, 'options': item.options, 'marks': item.marks,
        'difficulty': item.difficulty, 'correct_answers': key.correct_answers,
        'explanation': key.explanation,
    }


class ExaminationViewSet(PerformanceActions, ExaminerDrafts, viewsets.ModelViewSet):
    serializer_class = ExaminationSerializer

    def get_queryset(self):
        counts = CandidateAssignment.objects.filter(
            examination_id=OuterRef('pk'), removed_at=None
        ).values('examination_id').annotate(n=Count('pk')).values('n')
        rows = self.drafts()
        if self.action in ('list', 'retrieve', 'publish', 'unpublish'):
            rows = self.owned().filter(Q(status='DRAFT') | Q(status='SCHEDULED', published_at__isnull=False))
        return rows.select_related(
            'academic_subject__semester__programme__department', 'creator', 'institution'
        ).prefetch_related(
            'allocations__batch',
            Prefetch('questions', queryset=Question.objects.filter(
                examination__status=Examination.Status.DRAFT
            ).select_related('answer_key')),
        ).annotate(
            assigned_count=Coalesce(Subquery(counts), 0),
            question_count=Count('questions'), total_marks=Sum('questions__marks', default=0),
        )

    def lock_scope(self, pk=None):
        # Academic updates also lock this institution. Lock the draft before reading its roster.
        get_object_or_404(Institution.objects.select_for_update(), pk=self.request.user.institution_id, is_active=True)
        if pk is not None:
            return get_object_or_404(self.drafts().select_for_update(), pk=pk)

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        self.lock_scope()
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.lock_scope(kwargs['pk'])
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        self.lock_scope(kwargs['pk'])
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def publish(self, request, pk=None):
        exam = self.lock_scope(pk)
        self.check_revision(request, exam)
        report = readiness(exam)
        if not report['ready']:
            raise ValidationError([row['message'] for row in report['checks'] if not row['passed']])
        exam.publication = dict(subject=exam.academic_subject.name,
                                batches=ExaminationSerializer().get_batches(exam),
                                examiner=exam.creator.get_full_name().strip() or 'Examiner')
        exam.published_at = timezone.now()
        if exam.start_time <= exam.published_at:
            raise ValidationError('The scheduled start has passed.')
        exam.status = Examination.Status.SCHEDULED
        exam.save()
        return self.retrieve(request, pk=pk)

    @staticmethod
    def check_revision(request, exam):
        revision = request.data.get('updated_at')
        if revision and revision != ExaminationSerializer().fields['updated_at'].to_representation(exam.updated_at):
            raise ValidationError('This exam changed. Reopen the details before confirming.')

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def unpublish(self, request, pk=None):
        self.lock_scope()
        exam = get_object_or_404(self.owned().select_for_update(), pk=pk)
        self.check_revision(request, exam)
        if not exam.can_unpublish:
            raise ValidationError('Only scheduled examinations without attempts can be unpublished.')
        exam.status = Examination.Status.DRAFT
        exam.publication = {}
        exam.published_at = None
        exam.save()
        return self.retrieve(request, pk=pk)

    @action(detail=False, methods=['get'], url_path='academic-options')
    def academic_options(self, request):
        return Response([option(row) for row in authorized(request.user)])

    @action(detail=True, methods=['get', 'post'])
    def candidates(self, request, pk=None):
        if request.method == 'GET':
            return Response(roster(get_object_or_404(self.drafts(), pk=pk), request.user))
        try:
            with transaction.atomic():
                exam = self.lock_scope(pk)
                change_roster(exam, request.user, request.data)
                return Response(roster(exam, request.user))
        except IntegrityError:
            raise ValidationError('Conflicting assignment. Refresh and check for duplicates.')

    def perform_create(self, serializer):
        user = self.request.user
        exam = serializer.save(creator=user, institution=user.institution)
        exam.question_count = exam.total_marks = 0


def set_positions(exam, questions):
    if not questions:
        return
    # Move existing positions out of range before swapping unique values.
    exam.questions.update(position=F('position') + len(questions) + 1)
    for position, question in enumerate(questions, start=1):
        question.position = position
    Question.objects.bulk_update(questions, ['position'])


class QuestionViewSet(ExaminerDrafts, viewsets.ViewSet):
    lookup_value_regex = '[0-9]+'

    def parent(self, lock=False):
        drafts = self.drafts()
        if lock:
            drafts = drafts.select_for_update()
        return get_object_or_404(drafts, pk=self.kwargs['exam_id'])

    def list(self, request, **kwargs):
        questions = self.parent().questions.select_related('answer_key')
        return Response(QuestionSerializer(questions, many=True).data)

    def retrieve(self, request, pk, **kwargs):
        question = get_object_or_404(self.parent().questions, pk=pk)
        return Response(QuestionSerializer(question).data)

    @action(detail=False, methods=['get'])
    def preview(self, request, **kwargs):
        questions = self.parent().questions.all()
        return Response(CandidateQuestionSerializer(questions, many=True).data)

    @transaction.atomic
    def create(self, request, **kwargs):
        exam = self.parent(lock=True)
        serializer = QuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(examination=exam, position=exam.questions.count() + 1)
        self.touch(exam)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def update(self, request, pk, **kwargs):
        exam = self.parent(lock=True)
        question = get_object_or_404(exam.questions, pk=pk)
        serializer = QuestionSerializer(question, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        self.touch(exam)
        return Response(serializer.data)

    @transaction.atomic
    def destroy(self, request, pk, **kwargs):
        exam = self.parent(lock=True)
        get_object_or_404(exam.questions, pk=pk).delete()
        set_positions(exam, list(exam.questions.all()))
        self.touch(exam)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['put'])
    @transaction.atomic
    def reorder(self, request, **kwargs):
        exam = self.parent(lock=True)
        serializer = QuestionOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data['ids']
        by_id = exam.questions.in_bulk()
        if len(ids) != len(by_id) or set(ids) != set(by_id):
            raise ValidationError('Include every question in this draft exactly once.')
        set_positions(exam, [by_id[pk] for pk in ids])
        self.touch(exam)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path='save-to-bank')
    @transaction.atomic
    def save_to_bank(self, request, pk, **kwargs):
        exam = self.parent(lock=True)
        question = get_object_or_404(exam.questions.select_related('answer_key'), pk=pk)
        if question.bank_question_id:
            raise ValidationError('This question is already linked to the bank.')
        if question.origin_draft_id:
            raise ValidationError('Save this generated question from its approved review version.')
        classification = BankClassificationSerializer(data=request.data)
        classification.is_valid(raise_exception=True)
        entry = BankQuestionSerializer(data={
            **classification.validated_data, **question_data(question, question.answer_key),
        })
        entry.is_valid(raise_exception=True)
        question.bank_question = entry.save(
            creator=request.user, institution=exam.institution,
            source_metadata={'original_question_id': question.pk, 'exam_id': exam.pk},
        )
        question.save(update_fields=['bank_question'])
        return Response(entry.data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'], url_path='import')
    @transaction.atomic
    def import_questions(self, request, **kwargs):
        exam = self.parent(lock=True)
        selection = QuestionOrderSerializer(data=request.data)
        selection.is_valid(raise_exception=True)
        ids = selection.validated_data['ids']
        if len(set(ids)) != len(ids):
            raise ValidationError('Select each bank question only once.')
        entries = self.bank().select_for_update().in_bulk(ids)
        if len(entries) != len(ids):
            raise ValidationError('One or more selected questions are unavailable.')
        origins = [row.origin_draft_id for row in entries.values() if row.origin_draft_id]
        if exam.questions.filter(Q(bank_question_id__in=ids) | Q(origin_draft_id__in=origins)).exists():
            raise ValidationError('A selected question is already in this examination.')
        count = exam.questions.count()
        for position, key in enumerate(ids, start=count + 1):
            entry = entries[key]
            snapshot = QuestionSerializer(data=question_data(entry, entry))
            snapshot.is_valid(raise_exception=True)
            snapshot.save(
                examination=exam, position=position, bank_question=entry, source=Question.Source.BANK,
                origin_draft_id=entry.origin_draft_id,
                source_metadata={**entry.source_metadata, 'bank_id': key, 'subject': entry.subject, 'topic': entry.topic,
                                 'origin': entry.source},
            )
        self.touch(exam)
        return Response({'imported': len(ids)}, status=status.HTTP_201_CREATED)

    @staticmethod
    def touch(exam):
        Examination.objects.filter(pk=exam.pk).update(updated_at=timezone.now())


class AssignedExamViewSet(AttemptActions, viewsets.ReadOnlyModelViewSet):
    permission_classes = [HasRole]
    allowed_roles = (User.Role.CANDIDATE,)
    serializer_class = AssignedExamSerializer

    def get_queryset(self):
        user = self.request.user
        attempts = Attempt.objects.filter(candidate=user)
        if self.action in ('list', 'retrieve'):
            expire(attempts)
        return Examination.objects.filter(
            institution_id=self.request.user.institution_id, institution__is_active=True,
            assignments__candidate=user, assignments__candidate__is_active=True, assignments__removed_at=None,
            published_at__isnull=False, status=Examination.Status.SCHEDULED,
        ).annotate(
            total_marks=Sum('questions__marks'), question_count=Count('questions'),
            attempt_status=Subquery(attempts.filter(examination=OuterRef('pk')).values('status')[:1]),
        ).order_by('start_time', 'pk')
