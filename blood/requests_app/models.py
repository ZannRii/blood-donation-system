from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from donors.models import AppointmentLocation, DonorProfile
from accounts.validators import validate_myanmar_phone, validate_nrc_document_image


def requester_proof_front_upload_path(instance, filename):
    return f"kyc/requester/{instance.user_id or 'new'}/front/{filename}"


def requester_proof_back_upload_path(instance, filename):
    return f"kyc/requester/{instance.user_id or 'new'}/back/{filename}"


def request_doctor_instruction_upload_path(instance, filename):
    request_id = instance.pk or 'new'
    requester_id = instance.requester_id or 'new'
    return f"requests/{requester_id}/{request_id}/doctor_instruction/{filename}"


class RequesterVerification(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', _('Pending')
        VERIFIED = 'VERIFIED', _('Verified')
        REJECTED = 'REJECTED', _('Rejected')

    class Relationship(models.TextChoices):
        SELF = 'SELF', _('Self')
        FAMILY = 'FAMILY', _('Family')
        RELATIVE = 'RELATIVE', _('Relative')
        FRIEND = 'FRIEND', _('Friend')
        OTHER = 'OTHER', _('Other')

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='requester_verification',
    )
    hospital_location = models.ForeignKey(
        AppointmentLocation,
        on_delete=models.PROTECT,
        related_name='requester_verifications',
    )
    patient_relationship = models.CharField(
        max_length=12,
        choices=Relationship.choices,
    )
    emergency_phone = models.CharField(max_length=20, validators=[validate_myanmar_phone])
    case_reference = models.CharField(max_length=120)
    doctor_name = models.CharField(max_length=120)
    proof_front_image = models.FileField(
        upload_to=requester_proof_front_upload_path,
        validators=[validate_nrc_document_image],
    )
    proof_back_image = models.FileField(
        upload_to=requester_proof_back_upload_path,
        blank=True,
        null=True,
        validators=[validate_nrc_document_image],
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.CharField(max_length=255, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_requester_verifications',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-submitted_at', '-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['hospital_location', 'case_reference'],
                name='uniq_requester_case_reference_per_hospital',
            ),
        ]

    @property
    def has_documents(self):
        return bool(self.proof_front_image)

    def __str__(self):
        return f"{self.user.email} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if self.case_reference:
            self.case_reference = self.case_reference.strip().upper().replace(' ', '')
        super().save(*args, **kwargs)


class BloodRequest(models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = 'PENDING_REVIEW', _('Pending review')
        OPEN = 'OPEN', _('Open')
        FULFILLED = 'FULFILLED', _('Fulfilled')
        CANCELLED = 'CANCELLED', _('Cancelled')

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='blood_requests'
    )

    patient_name = models.CharField(max_length=120)
    blood_group = models.CharField(max_length=3, choices=DonorProfile.BloodGroup.choices)
    units = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    needed_date = models.DateField()
    hospital_location = models.ForeignKey(
        AppointmentLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='blood_requests'
    )
    hospital = models.CharField(max_length=200)
    city = models.CharField(max_length=120)

    contact_phone = models.CharField(max_length=20, validators=[validate_myanmar_phone])
    doctor_instruction_image = models.FileField(
        upload_to=request_doctor_instruction_upload_path,
        blank=True,
        null=True,
        validators=[validate_nrc_document_image],
    )

    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_REVIEW
    )
    fulfilled_from_location = models.ForeignKey(
        AppointmentLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fulfilled_blood_requests'
    )
    fulfilled_at = models.DateTimeField(null=True, blank=True)
    fulfillment_note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def clean(self):
        if self.needed_date and self.needed_date < timezone.now().date():
            raise ValidationError(_('Needed date cannot be in the past.'))

    def __str__(self):
        return f"{self.patient_name} ({self.blood_group})"


class DonationPledge(models.Model):
    class Status(models.TextChoices):
        PLEDGED = 'PLEDGED', _('Pledged')
        WITHDRAWN = 'WITHDRAWN', _('Withdrawn')
        FULFILLED = 'FULFILLED', _('Fulfilled')

    donor = models.ForeignKey(
        DonorProfile,
        on_delete=models.CASCADE,
        related_name='pledges'
    )
    request = models.ForeignKey(
        BloodRequest,
        on_delete=models.CASCADE,
        related_name='pledges'
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PLEDGED
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['donor', 'request'],
                name='unique_donor_request_pledge'
            )
        ]

    def __str__(self):
        return f"{self.donor.user.email} -> {self.request.patient_name}"
