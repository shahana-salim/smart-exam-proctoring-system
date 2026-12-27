from django.db import transaction
from django.db.models import Count, F, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import User
from accounts.permissions import HasRole

from .models import Examination, Question
from .serializers import (
    CandidateQuestionSerializer, ExaminationSerializer, QuestionOrderSerializer,
    QuestionSerializer,
)


class ExaminerDrafts:
    permission_classes = [HasRole]
    allowed_roles = (User.Role.EXAMINER,)

    def drafts(self):
        user = self.request.user
        return Examination.objects.filter(
            creator=user, institution_id=user.institution_id,
            institution__is_active=True, status=Examination.Status.DRAFT,
        )


class ExaminationViewSet(ExaminerDrafts, viewsets.ModelViewSet):
    serializer_class = ExaminationSerializer

    def get_queryset(self):
        return self.drafts().annotate(
            question_count=Count('questions'), total_marks=Sum('questions__marks', default=0),
        )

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

    @staticmethod
    def touch(exam):
        Examination.objects.filter(pk=exam.pk).update(updated_at=timezone.now())
