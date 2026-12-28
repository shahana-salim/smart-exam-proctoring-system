from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .gemini import GeminiProvider
from .generation import GenerationError, GenerationRequest, generate, similar
from .materials import DraftSerializer, RunSerializer
from .models import BankQuestion, DraftVersion, GeneratedDraft, GenerationRun, Question
from .serializers import BankQuestionSerializer, QuestionContentSerializer, QuestionSerializer
from .views import ExaminerDrafts, question_data


class EditSerializer(QuestionContentSerializer):
    correct_answers = serializers.ListField(child=serializers.IntegerField(min_value=0), allow_empty=False)
    explanation = serializers.CharField(max_length=5000)

    class Meta:
        model = GeneratedDraft
        fields = ['text', 'options', 'correct_answers', 'kind', 'marks', 'topic', 'difficulty', 'explanation']


class Selected(serializers.Serializer):
    id = serializers.IntegerField(min_value=1)
    revision = serializers.IntegerField(min_value=1)
    review_status = serializers.ChoiceField(choices=GeneratedDraft.Review.choices)


class Operation(serializers.Serializer):
    operation = serializers.ChoiceField(choices=['approve', 'reject', 'bank', 'exam', 'edit', 'regenerate'])
    selection = Selected(many=True, allow_empty=False, max_length=100)
    exam_id = serializers.IntegerField(min_value=1, required=False)
    changes = serializers.DictField(required=False)
    feedback = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    consent = serializers.BooleanField(required=False, default=False)

    def validate(self, data):
        op = data['operation']
        rows = data['selection']
        if len({r['id'] for r in rows}) != len(rows):
            raise serializers.ValidationError('Select each question only once.')
        if op in ('edit', 'regenerate') and len(rows) != 1:
            raise serializers.ValidationError('Select exactly one question.')
        if op == 'exam' and 'exam_id' not in data:
            raise serializers.ValidationError('Choose a draft examination.')
        if op == 'regenerate' and self.initial_data.get('consent') is not True:
            raise serializers.ValidationError('Confirm sharing with Google Gemini before regenerating.')
        return data


def replace(draft, fields, origin, metadata):
    DraftVersion.objects.create(draft=draft, revision=draft.revision, snapshot=DraftSerializer(draft).data)
    for field, value in fields.items():
        setattr(draft, field, value)
    draft.origin = origin
    draft.revision += 1
    draft.revision_metadata = metadata
    draft.review_status = GeneratedDraft.Review.PENDING
    draft.regenerating_at = None
    draft.save()


def provenance(run, draft):
    return {
        'material_id': run.material_id, 'filename': run.material.filename, 'run_id': run.id,
        'draft_id': draft.pk, 'revision': draft.revision, 'content_origin': draft.origin,
        'model': draft.revision_metadata.get('model', run.model_name),
        'references': draft.references, 'subject': run.preferences['subject'], 'topic': draft.topic,
    }


def save_to_bank(run, rows):
    if BankQuestion.objects.filter(origin_draft_id__in=[d.pk for d in rows]).exists():
        raise serializers.ValidationError('A selected question is already saved to the bank.')
    for draft in rows:
        serializer = BankQuestionSerializer(data={
            **question_data(draft, draft), 'subject': run.preferences['subject'], 'topic': draft.topic,
        })
        serializer.is_valid(raise_exception=True)
        serializer.save(
            creator_id=run.material.creator_id, institution_id=run.material.institution_id,
            origin_draft_id=draft.pk, source=Question.Source.AI_PDF,
            approved_at=draft.updated_at, source_metadata=provenance(run, draft),
        )


def add_to_exam(run, exam, rows):
    if exam.questions.filter(origin_draft_id__in=[d.pk for d in rows]).exists():
        raise serializers.ValidationError('A selected question is already in this examination.')
    for position, draft in enumerate(rows, start=exam.questions.count() + 1):
        serializer = QuestionSerializer(data=question_data(draft, draft))
        serializer.is_valid(raise_exception=True)
        serializer.save(
            examination=exam, position=position, source=Question.Source.AI_PDF,
            origin_draft_id=draft.pk, source_metadata=provenance(run, draft),
        )
    exam.save(update_fields=['updated_at'])
    return exam.questions.aggregate(question_count=Count('pk'), total_marks=Sum('marks'))


@method_decorator(never_cache, name='dispatch')
class ReviewViewSet(ExaminerDrafts, viewsets.ViewSet):
    lookup_value_regex = '[0-9]+'

    def run(self, lock=False):
        user = self.request.user
        runs = GenerationRun.objects.select_related('material').defer('material__original').filter(
            material__creator=user, material__institution_id=user.institution_id,
            material__institution__is_active=True, status=GenerationRun.Status.COMPLETE,
        )
        return get_object_or_404(runs.select_for_update() if lock else runs, pk=self.kwargs['pk'])

    @action(detail=True, methods=['get'], url_path=r'questions/(?P<draft_id>[0-9]+)/versions')
    def versions(self, request, pk, draft_id):
        run = self.run()
        draft = get_object_or_404(run.drafts, pk=draft_id)
        return Response(list(draft.versions.values_list('snapshot', flat=True)))

    @action(detail=True, methods=['post'])
    def review(self, request, pk):
        operation = Operation(data=request.data)
        operation.is_valid(raise_exception=True)
        data = operation.validated_data
        op = data['operation']
        ids = [row['id'] for row in data['selection']]
        summary = None
        try:
            with transaction.atomic():
                run = self.run(lock=True)
                found = run.drafts.select_for_update().in_bulk(ids)
                if len(found) != len(ids):
                    raise serializers.ValidationError('One or more questions are unavailable in this request.')
                rows = [found[i] for i in ids]
                for item, draft in zip(data['selection'], rows):
                    if item['revision'] != draft.revision or item['review_status'] != draft.review_status:
                        raise serializers.ValidationError('A question changed. Refresh history and review it again.')
                    if draft.regenerating_at and draft.regenerating_at > timezone.now() - timedelta(minutes=5):
                        raise serializers.ValidationError('Regeneration is already in progress.')
                if op in ('approve', 'reject'):
                    decision = 'APPROVED' if op == 'approve' else 'REJECTED'
                    run.drafts.filter(pk__in=ids).update(review_status=decision, updated_at=timezone.now())
                elif op == 'edit':
                    editor = EditSerializer(data=data.get('changes', {}))
                    editor.is_valid(raise_exception=True)
                    model = rows[0].revision_metadata.get('model', run.model_name)
                    replace(rows[0], editor.validated_data, 'EDITED', {'model': model})
                elif op == 'regenerate':
                    started = timezone.now()
                    run.drafts.filter(pk=rows[0].pk).update(regenerating_at=started)
                elif any(d.review_status != 'APPROVED' for d in rows):
                    raise serializers.ValidationError('Only approved questions can be copied.')
                elif op == 'bank':
                    save_to_bank(run, rows)
                elif op == 'exam':
                    exam = get_object_or_404(self.drafts().select_for_update(), pk=data['exam_id'])
                    summary = add_to_exam(run, exam, rows)
            if op == 'regenerate':
                self.regenerate(run, rows[0], data['feedback'], started)
        except IntegrityError:
            raise serializers.ValidationError('A conflicting copy already exists. Refresh history.')
        return Response({'run': RunSerializer(self.run()).data, 'exam': summary})

    def regenerate(self, run, draft, feedback, started):
        # Don't hold the database transaction open during an external request.
        lease = run.drafts.filter(pk=draft.pk, regenerating_at=started, revision=draft.revision)
        try:
            provider = GeminiProvider()
            cited = {ref['page'] for ref in draft.references}
            pages = run.material.pages.filter(number__in=cited).values_list('number', 'text')
            source = GenerationRequest(run.preferences['subject'], draft.topic, 1, draft.kind,
                                       draft.difficulty, draft.marks, tuple(pages))
            previous = list(run.drafts.values('text'))
            result = generate(source, provider, lambda _: None, avoid=previous, feedback=feedback)[0]
            with transaction.atomic():
                current = self.run(lock=True)
                target = get_object_or_404(lease.select_for_update())
                if any(similar(result['text'], text) for text in current.drafts.values_list('text', flat=True)):
                    raise serializers.ValidationError('The replacement duplicates another question.')
                replace(target, result, 'REGENERATED', {
                    'provider': provider.name, 'model': provider.model, 'feedback': feedback,
                })
        except GenerationError as exc:
            raise serializers.ValidationError(str(exc)) from None
        finally:
            lease.update(regenerating_at=None)
