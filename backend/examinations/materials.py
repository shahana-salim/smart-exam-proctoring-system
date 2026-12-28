from datetime import timedelta
import json
import subprocess
import sys
from pathlib import Path

from django.core.files.uploadhandler import FileUploadHandler, StopUpload
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response


from accounts.models import User
from accounts.permissions import HasRole
from .models import BankQuestion, GeneratedDraft, GenerationRun, MaterialPage, Question, StudyMaterial
from .generation import GenerationError, GenerationRequest, generate
from .gemini import GeminiProvider


MAX_BYTES = 10 * 1024 * 1024
SIZE_ERROR = 'The PDF must be 10 MiB or smaller.'


class UploadLimit(FileUploadHandler):
    """Stop oversized file parts during multipart parsing, before extraction."""
    def __init__(self, request):
        super().__init__(request)
        self.size = 0
        self.exceeded = False

    def receive_data_chunk(self, raw_data, start):
        self.size += len(raw_data)
        if self.size > MAX_BYTES:
            self.exceeded = True
            raise StopUpload()
        return raw_data

    def file_complete(self, file_size):
        return None


def extract_pages(data):
    # A separate process keeps native parsing off Django's request threads.
    try:
        process = subprocess.run(
            [sys.executable, '-I', str(Path(__file__).with_name('pdf_worker.py'))],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=30, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        result = json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        raise serializers.ValidationError('Processing timed out. Try a smaller PDF.')
    except (OSError, subprocess.CalledProcessError, ValueError):
        raise serializers.ValidationError('PDF processing failed. Try another file or contact the administrator.')
    if 'error' in result:
        raise serializers.ValidationError(result['error'])
    return result['pages']


class MaterialSerializer(serializers.ModelSerializer):
    question_count = serializers.IntegerField(min_value=1, max_value=100)

    class Meta:
        model = StudyMaterial
        fields = [
            'id', 'filename', 'page_count', 'status', 'uploaded_at', 'subject', 'topic',
            'question_count', 'kind', 'difficulty', 'marks_per_question',
        ]
        read_only_fields = ['id', 'filename', 'page_count', 'status', 'uploaded_at']

    def validate(self, attrs):
        for field in self.initial_data:
            if field not in self.fields or self.fields[field].read_only:
                raise serializers.ValidationError({field: 'This field cannot be changed.'})
        return attrs


class DraftSerializer(serializers.ModelSerializer):
    class Meta:
        model = GeneratedDraft
        fields = ['id', 'text', 'options', 'correct_answers', 'explanation', 'difficulty',
                  'kind', 'marks', 'topic', 'references', 'review_status', 'revision', 'origin',
                  'revision_metadata', 'updated_at']


class RunSerializer(serializers.ModelSerializer):
    drafts = serializers.SerializerMethodField()

    def get_drafts(self, run):
        rows = DraftSerializer(run.drafts.all(), many=True).data
        if not rows:
            return []
        ids = [row['id'] for row in rows]
        pdf = run.material
        bank = dict(BankQuestion.objects.filter(
            creator_id=pdf.creator_id, institution_id=pdf.institution_id, origin_draft_id__in=ids,
        ).values_list('origin_draft_id', 'id'))
        copies = {pk: [] for pk in ids}
        for origin, exam in Question.objects.filter(
            examination__creator_id=pdf.creator_id, examination__institution_id=pdf.institution_id,
            origin_draft_id__in=ids,
        ).values_list('origin_draft_id', 'examination_id'):
            copies[origin].append(exam)
        for row in rows:
            row.update(bank_id=bank.get(row['id']), exam_ids=copies[row['id']])
        return rows

    class Meta:
        model = GenerationRun
        fields = ['id', 'created_at', 'model_name', 'provider', 'preferences', 'status',
                  'progress', 'error', 'drafts']


def running(material):
    active = material.runs.filter(status=GenerationRun.Status.RUNNING)
    active.filter(updated_at__lt=timezone.now() - timedelta(minutes=5)).update(
        status=GenerationRun.Status.FAILED, error='Generation was interrupted. Please try again.',
    )
    return active.exists() or GeneratedDraft.objects.filter(
        run__material=material, regenerating_at__gte=timezone.now() - timedelta(minutes=5),
    ).exists()


@method_decorator(never_cache, name='dispatch')
class MaterialViewSet(viewsets.ModelViewSet):
    permission_classes = [HasRole]
    allowed_roles = (User.Role.EXAMINER,)
    serializer_class = MaterialSerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']
    parser_classes = [MultiPartParser, JSONParser]

    def get_queryset(self):
        user = self.request.user
        return StudyMaterial.objects.filter(
            creator=user, institution_id=user.institution_id, institution__is_active=True,
        ).defer('original')

    def create(self, request):
        limit = UploadLimit(request)
        request.upload_handlers.insert(0, limit)
        files = request.FILES.getlist('file')
        if limit.exceeded:
            raise serializers.ValidationError(SIZE_ERROR)
        if len(files) != 1 or set(request.data) != {'file'}:
            raise serializers.ValidationError('Upload one PDF file at a time.')
        upload = files[0]
        if not upload.size:
            raise serializers.ValidationError('The uploaded file is empty.')
        if upload.size > MAX_BYTES:
            raise serializers.ValidationError(SIZE_ERROR)
        if not upload.name.lower().endswith('.pdf') or upload.content_type not in (
            'application/pdf', 'application/octet-stream',
        ):
            raise serializers.ValidationError('Choose a PDF study material file.')
        data = upload.read()
        if not data.startswith(b'%PDF-'):
            raise serializers.ValidationError('The file is not a valid PDF.')
        pages = extract_pages(data)
        with transaction.atomic():
            material = StudyMaterial.objects.create(
                creator=request.user, institution=request.user.institution,
                filename=upload.name, original=data, page_count=len(pages),
                status=StudyMaterial.Status.EXTRACTED if all(pages) else StudyMaterial.Status.PARTIAL,
            )
            MaterialPage.objects.bulk_create([
                MaterialPage(material=material, number=index, text=text)
                for index, text in enumerate(pages, start=1)
            ])
        return Response(self.get_serializer(material).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'], url_path=r'pages/(?P<number>[0-9]{1,3})')
    def page(self, request, pk, number):
        page = get_object_or_404(self.get_object().pages, number=number)
        return Response({'number': page.number, 'text': page.text})

    def perform_destroy(self, instance):
        if running(instance):
            raise serializers.ValidationError('Wait for generation to finish before removing this PDF.')
        instance.delete()

    def perform_update(self, serializer):
        if running(serializer.instance):
            raise serializers.ValidationError('Generation is in progress. Wait before changing settings.')
        serializer.save()

    @action(detail=True, methods=['get', 'post'])
    def generations(self, request, pk):
        material = self.get_object()
        if request.method == 'GET':
            running(material)
            runs = material.runs.prefetch_related('drafts')
            return Response(RunSerializer(runs, many=True).data)
        if not isinstance(request.data, dict) or request.data.get('consent') is not True:
            raise serializers.ValidationError('Confirm that you may share the extracted text with Google Gemini.')
        if not material.subject.strip():
            raise serializers.ValidationError('Save your subject and preferences before generating.')
        if running(material):
            return Response({'detail': 'This document is already being processed.'}, status=409)
        try:
            provider = GeminiProvider()
        except GenerationError as exc:
            return Response({'detail': str(exc)}, status=503)
        source = GenerationRequest.from_material(material)
        try:
            with transaction.atomic():
                run = GenerationRun.objects.create(
                    material=material, provider=provider.name, model_name=provider.model,
                    preferences=source.preferences(),
                )
        except IntegrityError:
            return Response({'detail': 'Another request has started. Refresh the document.'}, status=409)

        active = GenerationRun.objects.filter(pk=run.pk, status=GenerationRun.Status.RUNNING)

        def report(count):
            if not active.update(progress=count, updated_at=timezone.now()):
                raise GenerationError('This generation request is no longer active.')

        try:
            rows = generate(source, provider, report)
            with transaction.atomic():
                if not active.update(status=GenerationRun.Status.COMPLETE, updated_at=timezone.now()):
                    raise GenerationError('Generation was interrupted.')
                GeneratedDraft.objects.bulk_create([GeneratedDraft(run=run, **row) for row in rows])
        except Exception as exc:
            # Never serialize or log raw SDK errors, which can contain keys and source text.
            message = str(exc) if isinstance(exc, GenerationError) else 'Generation failed. Please retry later.'
            active.update(status=GenerationRun.Status.FAILED, error=message, updated_at=timezone.now())
            return Response({'detail': message}, status=422)
        run.refresh_from_db()
        return Response(RunSerializer(run).data, status=201)
