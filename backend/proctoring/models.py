from django.db import models


class ProctoringEvent(models.Model):
    class Kind(models.TextChoices):
        NO_FACE = 'NO_FACE'
        MULTIPLE = 'MULTIPLE'
        DEVIATION = 'DEVIATION'
        REPEATED = 'REPEATED'
        CAMERA = 'CAMERA'
        MODEL = 'MODEL'

    attempt = models.ForeignKey('examinations.Attempt', related_name='events', on_delete=models.CASCADE)
    client_id = models.UUIDField()
    kind = models.CharField(max_length=16, choices=Kind.choices)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField()
    duration_ms = models.PositiveIntegerField()
    confidence = models.FloatField(null=True)
    metadata = models.JSONField(default=dict)
    technical = models.BooleanField()
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['attempt', 'client_id'], name='unique_attempt_event')
        ]
