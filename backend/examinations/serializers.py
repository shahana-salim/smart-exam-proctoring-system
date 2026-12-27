from django.utils import timezone
from rest_framework import serializers

from .models import Examination


class ExaminationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Examination
        fields = [
            'id', 'creator', 'institution', 'status', 'title', 'subject', 'description',
            'instructions', 'start_time', 'end_time', 'duration_minutes', 'pass_marks',
            'randomize_questions', 'randomize_options', 'auto_submit', 'webcam_monitoring',
            'browser_monitoring', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'creator', 'institution', 'status', 'created_at', 'updated_at']

    def validate(self, attrs):
        errors = {}
        for field in self.initial_data:
            if field not in self.fields or self.fields[field].read_only:
                errors[field] = 'This field cannot be set on an examination draft.'

        # PATCH must validate the entire window, even when only one value changes.
        start = attrs.get('start_time', getattr(self.instance, 'start_time', None))
        end = attrs.get('end_time', getattr(self.instance, 'end_time', None))
        minutes = attrs.get('duration_minutes', getattr(self.instance, 'duration_minutes', None))
        if start <= timezone.now():
            errors['start_time'] = 'Choose a future start time.'
        if end <= start:
            errors['end_time'] = 'End time must be after start time.'
        elif minutes * 60 > (end - start).total_seconds():
            errors['duration_minutes'] = 'Duration cannot exceed the examination window.'
        if errors:
            raise serializers.ValidationError(errors)
        return attrs
