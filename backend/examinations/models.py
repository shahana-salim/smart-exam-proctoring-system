from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def validate_marks(value):
    if value <= 0 or value % Decimal('0.5'):
        raise ValidationError('Enter positive marks in steps of 0.5, such as 1, 1.5 or 2.')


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
    published_at = models.DateTimeField(null=True, editable=False)
    publication = models.JSONField(default=dict, editable=False)
    first_attempt_at = models.DateTimeField(null=True, editable=False)

    @property
    def lifecycle(self):
        # Persist the publication state only. Window boundaries need no background job.
        if self.status != self.Status.SCHEDULED:
            return self.status
        now = timezone.now()
        if now >= self.end_time:
            return self.Status.COMPLETED
        return self.Status.ONGOING if now >= self.start_time else self.Status.SCHEDULED

    @property
    def can_unpublish(self):
        return bool(self.published_at and self.lifecycle == self.Status.SCHEDULED and not self.first_attempt_at)

    title = models.CharField(max_length=200)
    subject = models.CharField(max_length=160, blank=True)  # Original text on pre-academic drafts.
    academic_subject = models.ForeignKey('academics.Subject', null=True, blank=True, on_delete=models.PROTECT)
    allocations = models.ManyToManyField('academics.Allocation', blank=True)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    duration_minutes = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    # Total marks will come from the questions assigned to this examination.
    pass_marks = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[validate_marks],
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

    def validate_publication_marks(self):
        validate_marks(self.pass_marks)
        total = Decimal('0')
        if self.pk:
            for marks in self.questions.values_list('marks', flat=True):
                validate_marks(marks)
                total += marks
        if self.pass_marks > total:
            raise ValidationError({'pass_marks': 'Pass marks cannot exceed total question marks.'})

    def clean(self):
        super().clean()
        if self.status != self.Status.DRAFT and self.pass_marks is not None:
            self.validate_publication_marks()

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)


class CandidateAssignment(models.Model):
    examination = models.ForeignKey(Examination, on_delete=models.CASCADE, related_name='assignments')
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    enrollment = models.ForeignKey('academics.Enrollment', on_delete=models.PROTECT)
    allocation = models.ForeignKey('academics.Allocation', on_delete=models.PROTECT)
    assigned_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['examination', 'candidate'], condition=models.Q(removed_at=None),
                                    name='one_current_exam_candidate'),
        ]


class QuestionContent(models.Model):
    class Kind(models.TextChoices):
        SINGLE = 'SINGLE', 'Single answer'
        MULTIPLE = 'MULTIPLE', 'Multiple answers'
        TRUE_FALSE = 'TRUE_FALSE', 'True or false'

    class Difficulty(models.TextChoices):
        EASY = 'EASY', 'Easy'
        MEDIUM = 'MEDIUM', 'Medium'
        HARD = 'HARD', 'Hard'

    class Source(models.TextChoices):
        MANUAL = 'MANUAL', 'Manual'
        BANK = 'BANK', 'Question bank'
        AI_PDF = 'AI_PDF', 'Generated from PDF'

    text = models.TextField(max_length=5000)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    options = models.JSONField()
    difficulty = models.CharField(max_length=10, choices=Difficulty.choices)
    marks = models.DecimalField(max_digits=8, decimal_places=2, validators=[validate_marks])

    class Meta:
        abstract = True


class BankQuestion(QuestionContent):
    # Durable provenance survives removal of the source PDF and its review history.
    origin_draft_id = models.PositiveBigIntegerField(null=True, unique=True, editable=False)
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    institution = models.ForeignKey('accounts.Institution', on_delete=models.PROTECT)
    subject = models.CharField(max_length=160)
    topic = models.CharField(max_length=160)
    correct_answers = models.JSONField()
    explanation = models.TextField(blank=True, max_length=5000)
    source = models.CharField(max_length=10, choices=QuestionContent.Source.choices,
                              default=QuestionContent.Source.MANUAL)
    source_metadata = models.JSONField(default=dict, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-pk']
        indexes = [models.Index(fields=['institution', 'creator'])]
        constraints = [
            models.CheckConstraint(condition=models.Q(marks__gt=0), name='positive_bank_marks'),
        ]


class Question(QuestionContent):
    origin_draft_id = models.PositiveBigIntegerField(null=True, editable=False)
    # The link prevents repeat imports. Content and grading never read through it.
    bank_question = models.ForeignKey('BankQuestion', null=True, blank=True, on_delete=models.SET_NULL)
    # Store a draft-specific snapshot so later source changes cannot alter this exam.
    examination = models.ForeignKey(Examination, related_name='questions', on_delete=models.CASCADE)
    position = models.PositiveIntegerField()
    source = models.CharField(max_length=10, choices=QuestionContent.Source.choices, default=QuestionContent.Source.MANUAL)
    source_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['position']
        constraints = [
            models.UniqueConstraint(fields=['examination', 'origin_draft_id'], name='one_generated_copy_per_exam'),
            models.UniqueConstraint(fields=['examination', 'bank_question'], name='one_bank_copy_per_exam'),
            models.UniqueConstraint(fields=['examination', 'position'], name='unique_question_position'),
            models.CheckConstraint(condition=models.Q(marks__gt=0), name='positive_question_marks'),
        ]


class AnswerKey(models.Model):
    question = models.OneToOneField(Question, related_name='answer_key', on_delete=models.CASCADE)
    # Zero-based indexes into the ordered list of plain option strings.
    correct_answers = models.JSONField()
    explanation = models.TextField(blank=True, max_length=5000)


class StudyMaterial(models.Model):
    class Status(models.TextChoices):
        EXTRACTED = 'EXTRACTED', 'Extracted'
        PARTIAL = 'PARTIAL', 'Partial extraction'

    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    institution = models.ForeignKey('accounts.Institution', on_delete=models.PROTECT)
    filename = models.CharField(max_length=255)
    # No storage URL. The bounded original is private and deleted with this row.
    original = models.BinaryField()
    page_count = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    subject = models.CharField(max_length=160, blank=True)
    topic = models.CharField(max_length=160, blank=True)
    question_count = models.PositiveIntegerField(default=5, validators=[MinValueValidator(1)])
    kind = models.CharField(max_length=12, choices=[*Question.Kind.choices, ("MIXED", "Mixed")], default=Question.Kind.SINGLE)
    difficulty = models.CharField(max_length=10, choices=[*Question.Difficulty.choices, ("MIXED", "Mixed")],
                                  default=Question.Difficulty.MEDIUM)
    marks_per_question = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal('1'), validators=[validate_marks],
    )

    class Meta:
        ordering = ['-uploaded_at', '-pk']
        indexes = [models.Index(fields=['institution', 'creator'])]


class MaterialPage(models.Model):
    material = models.ForeignKey(StudyMaterial, related_name='pages', on_delete=models.CASCADE)
    number = models.PositiveIntegerField()
    text = models.TextField(blank=True)

    class Meta:
        ordering = ['number']
        constraints = [
            models.UniqueConstraint(fields=['material', 'number'], name='unique_material_page'),
        ]


class GenerationRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = 'RUNNING', 'Generating'
        COMPLETE = 'COMPLETE', 'Complete'
        FAILED = 'FAILED', 'Failed'

    material = models.ForeignKey(StudyMaterial, related_name='runs', on_delete=models.CASCADE)
    preferences = models.JSONField()
    provider = models.CharField(max_length=40)
    model_name = models.CharField(max_length=100)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    progress = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=320, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-pk']
        constraints = [
            models.UniqueConstraint(fields=['material'], condition=models.Q(status='RUNNING'),
                                    name='one_running_generation_per_pdf'),
        ]


class GeneratedDraft(QuestionContent):
    class Review(models.TextChoices):
        PENDING = 'PENDING', 'Awaiting review'
        REJECTED = 'REJECTED', 'Rejected'
        APPROVED = 'APPROVED', 'Approved'

    run = models.ForeignKey(GenerationRun, related_name='drafts', on_delete=models.CASCADE)
    topic = models.CharField(max_length=160)
    correct_answers = models.JSONField()
    explanation = models.TextField(max_length=5000)
    references = models.JSONField()
    revision = models.PositiveIntegerField(default=1)
    origin = models.CharField(max_length=16, default='ORIGINAL')
    revision_metadata = models.JSONField(default=dict, blank=True)
    regenerating_at = models.DateTimeField(null=True, blank=True)
    review_status = models.CharField(max_length=12, choices=Review.choices, default=Review.PENDING)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['pk']


class DraftVersion(models.Model):
    draft = models.ForeignKey(GeneratedDraft, related_name='versions', on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    snapshot = models.JSONField()
    archived_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['revision']
        constraints = [
            models.UniqueConstraint(fields=['draft', 'revision'], name='unique_draft_revision'),
        ]


class Attempt(models.Model):
    examination = models.ForeignKey(Examination, on_delete=models.PROTECT)
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    started_at = models.DateTimeField()
    deadline = models.DateTimeField()
    submitted_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=12, default='ACTIVE')
    reason = models.CharField(max_length=12, blank=True)
    revision = models.PositiveIntegerField(default=0)
    current = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['examination', 'candidate'], name='one_exam_attempt')]
        indexes = [models.Index(fields=['status', 'deadline'])]


class PresentedQuestion(models.Model):
    attempt = models.ForeignKey(Attempt, related_name='items', on_delete=models.CASCADE)
    question = models.ForeignKey(Question, on_delete=models.PROTECT)
    position = models.PositiveIntegerField()
    text = models.TextField()
    kind = models.CharField(max_length=12)
    marks = models.DecimalField(max_digits=8, decimal_places=2)
    options = models.JSONField()
    selected = models.JSONField(default=list)
    marked = models.BooleanField(default=False)
    visited = models.BooleanField(default=False)
    saved_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['position']
        constraints = [models.UniqueConstraint(fields=['attempt', 'position'], name='unique_attempt_position')]


class Evaluation(models.Model):
    """A completed academic result. Integrity and publication decisions belong in separate records."""
    attempt = models.OneToOneField(Attempt, on_delete=models.PROTECT)
    examination = models.ForeignKey(Examination, on_delete=models.PROTECT)
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    identity = models.JSONField()
    maximum = models.DecimalField(max_digits=16, decimal_places=2)
    awarded = models.DecimalField(max_digits=16, decimal_places=2)
    percentage = models.DecimalField(max_digits=5, decimal_places=2)
    pass_marks = models.DecimalField(max_digits=8, decimal_places=2)
    provisional_pass = models.BooleanField()
    correct = models.PositiveIntegerField()
    incorrect = models.PositiveIntegerField()
    unanswered = models.PositiveIntegerField()
    evaluated_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=16, default='EVALUATED')
    policy = models.CharField(max_length=32, default='exact-match-v1')


class QuestionEvaluation(models.Model):
    evaluation = models.ForeignKey(Evaluation, related_name='results', on_delete=models.PROTECT)
    item = models.OneToOneField(PresentedQuestion, on_delete=models.PROTECT)
    correct_ids = models.JSONField()
    selected_ids = models.JSONField()
    maximum = models.DecimalField(max_digits=8, decimal_places=2)
    awarded = models.DecimalField(max_digits=8, decimal_places=2)
    verdict = models.CharField(max_length=12)
