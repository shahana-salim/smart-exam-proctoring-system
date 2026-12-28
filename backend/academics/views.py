from django.core.exceptions import ValidationError as ModelError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Institution, User
from accounts.permissions import HasRole
from .models import Department, Programme, Semester, Subject, Batch, Allocation


# Every parent is immutable after creation. A batch can advance within its programme.
parents = {
    Department: 'institution',
    Programme: 'department',
    Semester: 'programme',
    Batch: 'programme',
    Subject: 'semester',
}


def scoped(model, institution):
    path = []
    while model != Institution:
        field = parents[model]
        path.append(field)
        model = model._meta.get_field(field).related_model
    return {'__'.join(path): institution}


def available(record):
    while record.is_active:
        if isinstance(record, Institution):
            return True
        if isinstance(record, Batch) and not record.current_semester.is_active:
            return False
        record = getattr(record, parents[type(record)])
    return False


class RecordSerializer(serializers.ModelSerializer):
    def get_fields(self):
        fields = super().get_fields()
        for key in ('department', 'programme', 'semester', 'current_semester'):
            if key in fields:
                model = fields[key].queryset.model
                fields[key].queryset = model.objects.filter(**scoped(model, self.context['institution']))
        return fields

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unexpected = set(data) - {key for key, field in self.fields.items() if not field.read_only}
            if unexpected:
                raise serializers.ValidationError({'detail': 'Unsupported or read-only fields: ' + ', '.join(sorted(unexpected))})
        return super().to_internal_value(data)

    def validate(self, attrs):
        model = self.Meta.model
        item = self.instance or model()
        parent = parents[model]
        if model == Department:
            attrs['institution'] = self.context['institution']
        if self.instance and parent in attrs and attrs[parent].pk != getattr(item, parent + '_id'):
            raise serializers.ValidationError('Existing records cannot be moved between parents.')
        if self.instance and 'generate_semesters' in attrs:
            raise serializers.ValidationError('Automatic generation is available only at creation.')
        if 'code' in attrs:
            attrs['code'] = attrs['code'].upper()
            if len(attrs['code']) > 32:
                raise serializers.ValidationError({'code': 'Use at most 32 characters.'})

        previous_semester = getattr(item, 'current_semester_id', None)
        for field, value in attrs.items():
            if field != 'generate_semesters':
                setattr(item, field, value)
        if not self.instance or attrs.get('is_active') or (
            model == Batch and item.current_semester_id != previous_semester
        ) or attrs.get('generate_semesters'):
            if not available(getattr(item, parent)) or (model == Batch and not item.current_semester.is_active):
                raise serializers.ValidationError('Choose an active institution, programme hierarchy and semester.')
            if attrs.get('generate_semesters') and not item.is_active:
                raise serializers.ValidationError('Cannot generate semesters for an inactive programme.')

        key = {Batch: 'name', Semester: 'number'}.get(model, 'code')
        lookup = key if key == 'number' else key + '__iexact'
        if model.objects.filter(**{parent: getattr(item, parent), lookup: getattr(item, key)}).exclude(pk=item.pk).exists():
            raise serializers.ValidationError({key: f'{model.__name__} {key} already exists in this group.'})
        try:
            item.clean()
        except ModelError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        return attrs

    class Meta:
        fields = '__all__'
        validators = []  # Scoped duplicate messages above, backed by database constraints.


class DepartmentSerializer(RecordSerializer):
    class Meta(RecordSerializer.Meta):
        model = Department
        read_only_fields = ['institution']


class ProgrammeSerializer(RecordSerializer):
    generate_semesters = serializers.BooleanField(write_only=True, required=False)

    class Meta(RecordSerializer.Meta):
        model = Programme

    def create(self, validated_data):
        generate = validated_data.pop('generate_semesters', False)
        programme = super().create(validated_data)
        if generate:
            Semester.objects.bulk_create([
                Semester(programme=programme, number=i, name=f'Semester {i}')
                for i in range(1, programme.semester_count + 1)
            ])
        return programme


class SemesterSerializer(RecordSerializer):
    class Meta(RecordSerializer.Meta):
        model = Semester


class SubjectSerializer(RecordSerializer):
    class Meta(RecordSerializer.Meta):
        model = Subject


class BatchSerializer(RecordSerializer):
    class Meta(RecordSerializer.Meta):
        model = Batch

    def update(self, instance, validated_data):
        batch = super().update(instance, validated_data)
        Allocation.objects.filter(batch=batch, ended_at=None).exclude(
            subject__semester=batch.current_semester
        ).update(ended_at=timezone.now())
        return batch


resources = {
    'departments': DepartmentSerializer,
    'programmes': ProgrammeSerializer,
    'semesters': SemesterSerializer,
    'batches': BatchSerializer,
    'subjects': SubjectSerializer,
}


class AcademicStructure(APIView):
    permission_classes = [HasRole]
    allowed_roles = [User.Role.ADMIN]

    def get(self, request, institution_id):
        institution = get_object_or_404(Institution, pk=institution_id)
        return Response({
            name: serializer(
                serializer.Meta.model.objects.filter(**scoped(serializer.Meta.model, institution)),
                many=True, context={'institution': institution},
            ).data for name, serializer in resources.items()
        })


class AcademicWrite(APIView):
    permission_classes = [HasRole]
    allowed_roles = [User.Role.ADMIN]

    def post(self, request, institution_id, resource):
        return self.write(request, institution_id, resource)

    def patch(self, request, institution_id, resource, pk):
        return self.write(request, institution_id, resource, pk)

    def write(self, request, institution_id, resource, pk=None):
        try:
            with transaction.atomic():
                institution = get_object_or_404(Institution.objects.select_for_update(), pk=institution_id)
                serializer = resources[resource]
                model = serializer.Meta.model
                instance = None
                if pk is not None:
                    instance = get_object_or_404(model, pk=pk, **scoped(model, institution))
                form = serializer(instance, data=request.data, partial=instance is not None,
                                  context={'institution': institution})
                form.is_valid(raise_exception=True)
                form.save()
                return Response(form.data, status=201 if instance is None else 200)
        except IntegrityError:
            return Response({'detail': 'Conflicting academic record. Refresh and check for duplicates.'}, status=409)
