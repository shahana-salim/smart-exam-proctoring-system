from django.contrib.auth.models import AbstractUser
from django.db import models


class Institution(models.Model):
    name = models.CharField(max_length=180)
    code = models.SlugField(max_length=32, unique=True)
    contact_email = models.EmailField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name', 'id']

    def __str__(self):
        return self.name


class Enquiry(models.Model):
    institution_name = models.CharField(max_length=180)
    email = models.EmailField()
    message = models.CharField(max_length=1500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Administrator'
        EXAMINER = 'EXAMINER', 'Examiner'
        CANDIDATE = 'CANDIDATE', 'Candidate'

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CANDIDATE)
    institution = models.ForeignKey(
        Institution, null=True, blank=True, related_name='members', on_delete=models.PROTECT,
    )
    must_change_password = models.BooleanField(default=False)

    @property
    def effective_role(self):
        return self.Role.ADMIN if self.is_superuser else self.role

    @property
    def has_platform_access(self):
        if self.effective_role == self.Role.ADMIN:
            return self.is_active
        return bool(self.is_active and self.institution_id and self.institution.is_active)

    def __str__(self):
        return f"{self.username} ({self.Role(self.effective_role).label})"
