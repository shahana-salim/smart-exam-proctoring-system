from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from .models import ProctoringEvent


class Observation(serializers.Serializer):
    client_id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=ProctoringEvent.Kind.choices)
    started_at = serializers.DateTimeField()
    ended_at = serializers.DateTimeField()
    metadata = serializers.DictField()
    confidence = serializers.FloatField(min_value=0, max_value=1, required=False, allow_null=True)

    def validate_confidence(self, value):
        if value is not None and not 0 <= value <= 1:
            raise serializers.ValidationError('Invalid confidence.')
        return value

    def validate(self, attrs):
        if set(self.initial_data) - self.fields.keys():
            raise serializers.ValidationError('Unexpected event fields.')
        kind = attrs['kind']
        meta = attrs['metadata']
        expected = {
            'NO_FACE': {'faces': (0, 0)}, 'MULTIPLE': {'faces': (2, 2)},
            'DEVIATION': {'yaw': (-90, 90), 'pitch': (-90, 90)},
            'REPEATED': {'turns': (3, 3)},
            'CAMERA': {}, 'MODEL': {},
        }[kind]
        if meta.keys() != expected.keys() or any(
                type(meta[k]) is not int or not lo <= meta[k] <= hi for k, (lo, hi) in expected.items()):
            raise serializers.ValidationError('Invalid detection details.')
        if kind == 'DEVIATION' and (abs(meta['yaw']) > 75 or abs(meta['pitch']) > 60 or
                                    (abs(meta['yaw']) < 30 and abs(meta['pitch']) < 25)):
            raise serializers.ValidationError('Invalid deviation.')
        return attrs


def record_event(attempt, exam, data):
    now = timezone.now()
    if not exam.webcam_monitoring or attempt.status != 'ACTIVE' or not attempt.started_at <= now < attempt.deadline:
        return Response({'detail': 'Monitoring unavailable.'}, status=403)
    serializer = Observation(data=data)
    serializer.is_valid(raise_exception=True)
    values = serializer.validated_data
    start, end = values['started_at'], values['ended_at']
    if not attempt.started_at <= start <= end <= min(attempt.deadline, now + timedelta(seconds=2)):
        raise serializers.ValidationError('Outside the attempt window.')
    kind = values['kind']
    duration = round((end - start).total_seconds() * 1000)
    if duration < {'NO_FACE': 4000, 'MULTIPLE': 2000, 'DEVIATION': 4000}.get(kind, 0):
        raise serializers.ValidationError('Observation too short.')
    if kind == 'REPEATED' and not 0 < duration <= 20000:
        raise serializers.ValidationError('Invalid movement window.')
    previous = attempt.events.filter(client_id=values['client_id']).first()
    if previous:
        if previous.kind != kind or previous.started_at != start or previous.metadata != values['metadata']:
            raise serializers.ValidationError('Event ID already used.')
        if end <= previous.ended_at:
            return Response(status=204)
    # Serialize against progress/submit via the attempt lock. Ignore overlapping reports.
    gap = timedelta(seconds=10)
    others = attempt.events.filter(kind=kind, started_at__lt=end + gap, ended_at__gt=start - gap)
    if previous:
        others = others.exclude(pk=previous.pk)
    if others.exists():
        return Response(status=204)
    if previous:
        previous.ended_at, previous.duration_ms = end, duration
        previous.save(update_fields=['ended_at', 'duration_ms'])
    else:
        attempt.events.create(**values, duration_ms=duration, technical=kind in ('CAMERA', 'MODEL'))
    return Response(status=204)
