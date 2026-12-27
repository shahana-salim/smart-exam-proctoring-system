from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Examination(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        SCHEDULED = 'SCHEDULED', 'Scheduled'
        ONGOING = 'ONGOING', 'Ongoing'
        COMPLETED = 'COMPLETED', 'Completed'
        UNDER_REVIEW = 'UNDER_REVIEW', 'Under review'
        RESULTS_PUBLISHED = 'RESULTS_PUBLISHED', 'Results published'

    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_examinations',
    )
    institution = models.ForeignKey(
        'accounts.Institution', on_delete=models.PROTECT, related_name='examinations',
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    title = models.CharField(max_length=200)
    subject = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    duration_minutes = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    # Total marks will come from the questions assigned to this examination.
    pass_marks = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))],
    )
    randomize_questions = models.BooleanField(default=False)
    randomize_options = models.BooleanField(default=False)
    auto_submit = models.BooleanField(default=False)
    webcam_monitoring = models.BooleanField(default=False)
    browser_monitoring = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-pk']
        indexes = [models.Index(fields=['institution', 'creator', 'status'])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F('start_time')),
                name='exam_window_ordered',
            ),
            models.CheckConstraint(
                condition=models.Q(duration_minutes__gt=0, pass_marks__gt=0),
                name='exam_positive_duration_and_pass_marks',
            ),
        ]

    def __str__(self):
        return self.title
