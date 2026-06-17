from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.utils.translation import gettext_lazy as _

from .validators import normalize_nrc, validate_myanmar_nrc, validate_nrc_document_image


def nrc_front_upload_path(instance, filename):
    return f"kyc/nrc/{instance.pk or 'new'}/front/{filename}"


def nrc_back_upload_path(instance, filename):
    return f"kyc/nrc/{instance.pk or 'new'}/back/{filename}"

class UserManager(BaseUserManager):
    def create_user(self, email, nrc_number, password=None, role='REQUESTER'):
        if not email:
            raise ValueError("Email is required")
        if not nrc_number:
            raise ValueError("NRC number is required")

        user = self.model(
            email=self.normalize_email(email),
            nrc_number=normalize_nrc(nrc_number),
            role=role
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, nrc_number, password):
        user = self.create_user(
            email=email,
            nrc_number=nrc_number,
            password=password,
            role='ADMIN'
        )
        user.is_staff = True
        user.is_superuser = True
        user.is_email_verified = True
        user.is_nrc_verified = True
        user.save(using=self._db)
        return user

class User(AbstractBaseUser, PermissionsMixin):

    class Gender(models.TextChoices):
        MALE = 'MALE', _('Male')
        FEMALE = 'FEMALE', _('Female')
        UNSPECIFIED = 'UNSPECIFIED', _('Prefer not to say')

    class NRCStatus(models.TextChoices):
        PENDING = 'PENDING', _('Pending')
        VERIFIED = 'VERIFIED', _('Verified')
        REJECTED = 'REJECTED', _('Rejected')

    ROLE_CHOICES = (
        ('ADMIN', _('Admin')),
        ('DONOR', _('Donor')),
        ('REQUESTER', _('Requester')),
        ('BOTH', _('Dual role')),
    )

    email = models.EmailField(unique=True)

    nrc_number = models.CharField(
        max_length=20,
        unique=True,
        validators=[validate_myanmar_nrc],
        verbose_name=_('NRC number')
    )

    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES
    )

    preferred_name = models.CharField(
        max_length=120,
        blank=True,
        verbose_name=_('Display name'),
        help_text=_('Public name shown in the app')
    )

    gender = models.CharField(
        max_length=12,
        choices=Gender.choices,
        blank=True,
        verbose_name=_('Gender')
    )

    is_active = models.BooleanField(default=True)
    deactivation_reason = models.CharField(max_length=255, blank=True)
    is_staff = models.BooleanField(default=False)
    is_email_verified = models.BooleanField(default=False)
    is_nrc_verified = models.BooleanField(default=False)
    nrc_verification_status = models.CharField(
        max_length=10,
        choices=NRCStatus.choices,
        default=NRCStatus.PENDING,
    )
    nrc_rejection_reason = models.CharField(max_length=255, blank=True)
    nrc_front_image = models.FileField(
        upload_to=nrc_front_upload_path,
        blank=True,
        validators=[validate_nrc_document_image],
        verbose_name=_('NRC front image')
    )
    nrc_back_image = models.FileField(
        upload_to=nrc_back_upload_path,
        blank=True,
        validators=[validate_nrc_document_image],
        verbose_name=_('NRC back image')
    )
    nrc_submitted_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_('NRC submitted at')
    )

    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['nrc_number']

    def __str__(self):
        return f"{self.email} ({self.role})"

    @property
    def is_fully_verified(self):
        return self.is_email_verified and self.is_nrc_verified

    @property
    def has_nrc_documents(self):
        return bool(self.nrc_front_image and self.nrc_back_image)

    @property
    def display_name(self):
        if self.preferred_name:
            return self.preferred_name
        donor_profile = getattr(self, 'donor_profile', None)
        if donor_profile and getattr(donor_profile, 'display_name', None):
            return donor_profile.display_name
        if not self.email:
            return ""
        local = self.email.split('@')[0]
        local = local.replace('.', ' ').replace('_', ' ')
        return local.title()

    @property
    def is_donor(self):
        return self.role in {'DONOR', 'BOTH'}

    @property
    def is_requester(self):
        return self.role in {'REQUESTER', 'BOTH'}

    @property
    def is_requester_verified(self):
        verification = getattr(self, 'requester_verification', None)
        return bool(verification and verification.status == 'VERIFIED')

    def save(self, *args, **kwargs):
        if self.nrc_number:
            self.nrc_number = normalize_nrc(self.nrc_number)
        if self.is_nrc_verified:
            self.nrc_verification_status = self.NRCStatus.VERIFIED
            self.nrc_rejection_reason = ''
        elif self.nrc_verification_status == self.NRCStatus.VERIFIED:
            self.nrc_verification_status = self.NRCStatus.PENDING
        super().save(*args, **kwargs)


class RoleChangeRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', _('Pending')
        APPROVED = 'APPROVED', _('Approved')
        REJECTED = 'REJECTED', _('Rejected')

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='role_change_requests',
    )
    current_role = models.CharField(max_length=10, choices=User.ROLE_CHOICES)
    requested_role = models.CharField(max_length=10, choices=User.ROLE_CHOICES, default='BOTH')
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    admin_note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_role_change_requests',
    )

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'requested_role'],
                condition=models.Q(status='PENDING'),
                name='unique_pending_role_change_request'
            )
        ]

    def __str__(self):
        return f"{self.user.email}: {self.current_role} -> {self.requested_role} ({self.status})"
