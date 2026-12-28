from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models.functions import Lower

from accounts.models import Institution, User


class Record(models.Model):
    name = models.CharField(max_length=180)
    is_active = models.BooleanField(default=True)

    class Meta:
        abstract = True
        ordering = ['name', 'pk']

    def __str__(self):
        return self.name


class Department(Record):
    institution = models.ForeignKey(Institution, on_delete=models.PROTECT, related_name='departments')
    code = models.CharField(max_length=32)

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(Lower('code'), 'institution', name='department_code_per_institution')
        ]


class Programme(Record):
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name='programmes')
    code = models.CharField(max_length=32)
    duration_months = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    semester_count = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100)])

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(Lower('code'), 'department', name='programme_code_per_department')
        ]

    def clean(self):
        if self.pk and self.semesters.filter(number__gt=self.semester_count).exists():
            raise ValidationError({'semester_count': 'The count must include all existing semesters, including inactive ones.'})


class Semester(Record):
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name='semesters')
    number = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ['programme_id', 'number']
        constraints = [
            models.UniqueConstraint(fields=['programme', 'number'], name='semester_number_per_programme')
        ]

    def clean(self):
        if self.number > self.programme.semester_count:
            raise ValidationError({'number': 'Semester number exceeds the configured programme count.'})


year_validators = [MinValueValidator(1000), MaxValueValidator(9999)]


class Batch(Record):
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name='batches')
    admission_year = models.PositiveSmallIntegerField(validators=year_validators)
    completion_year = models.PositiveSmallIntegerField(validators=year_validators)
    current_semester = models.ForeignKey(Semester, on_delete=models.PROTECT, related_name='current_batches')

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(Lower('name'), 'programme', name='batch_name_per_programme'),
            models.CheckConstraint(condition=models.Q(completion_year__gte=models.F('admission_year')),
                                   name='batch_year_order'),
        ]

    def clean(self):
        if self.completion_year < self.admission_year:
            raise ValidationError({'completion_year': 'Expected completion cannot precede admission.'})
        if self.current_semester.programme_id != self.programme_id:
            raise ValidationError({'current_semester': 'Select a semester from this batch’s programme.'})


class Subject(Record):
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT, related_name='subjects')
    code = models.CharField(max_length=32)

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(Lower('code'), 'semester', name='subject_code_per_semester')
        ]


class Assignment(models.Model):
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True
        ordering = ['-pk']


class Enrollment(Assignment):
    roll_number = models.CharField(max_length=48)
    registration_number = models.CharField(max_length=80, blank=True)

    class Meta(Assignment.Meta):
        constraints = [
            models.UniqueConstraint(fields=['user'], condition=models.Q(ended_at=None),
                                    name='one_current_enrollment'),
            models.UniqueConstraint(Lower('roll_number'), 'batch', condition=models.Q(ended_at=None),
                                    name='one_current_batch_roll'),
        ]


class Allocation(Assignment):
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)

    class Meta(Assignment.Meta):
        constraints = [
            models.UniqueConstraint(fields=['user', 'batch', 'subject'], condition=models.Q(ended_at=None),
                                    name='one_current_allocation'),
        ]
