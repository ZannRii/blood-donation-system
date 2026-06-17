from datetime import time, timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.validators import validate_myanmar_phone


class AppointmentLocation(models.Model):
    name = models.CharField(max_length=150)
    city = models.CharField(max_length=120)
    address = models.CharField(max_length=250, blank=True)
    capacity_per_slot = models.PositiveIntegerField(default=3)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.city})"


class DonorProfile(models.Model):
    """
    Donor-specific profile.
    Auto-created when a User with role=DONOR is created.
    """

    class BloodGroup(models.TextChoices):
        A_POS = 'A+', 'A+'
        A_NEG = 'A-', 'A-'
        B_POS = 'B+', 'B+'
        B_NEG = 'B-', 'B-'
        AB_POS = 'AB+', 'AB+'
        AB_NEG = 'AB-', 'AB-'
        O_POS = 'O+', 'O+'
        O_NEG = 'O-', 'O-'


    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='donor_profile'
    )

    # Donor can fill these later (NOT required at user creation time)
    blood_group = models.CharField(
        max_length=3,
        choices=BloodGroup.choices,
        null=True,
        blank=True
    )

    weight = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Weight in kg (minimum 45kg required)"
    )

    phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[validate_myanmar_phone],
        help_text="Contact phone number"
    )

    last_donation_date = models.DateField(
        null=True,
        blank=True,
        help_text="Last blood donation date (optional)"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def is_eligible(self):
        """
        Business rules for blood donation eligibility:
        1. Weight must be at least 45kg
        2. Last donation must be at least 90 days ago
        """

        # Weight rule
        if self.weight is None or self.weight < 45:
            return False

        # Last donation rule
        if self.last_donation_date:
            days_since_last = (timezone.now().date() - self.last_donation_date).days
            if days_since_last < 90:
                return False

        return True

    def days_since_last_donation(self):
        """
        Utility method (optional, useful for admin / UI)
        """
        if not self.last_donation_date:
            return None
        return (timezone.now().date() - self.last_donation_date).days

    def next_eligible_date(self):
        if not self.last_donation_date:
            return None
        return self.last_donation_date + timedelta(days=90)

    def __str__(self):
        return f"DonorProfile - {self.user.email}"

class Appointment(models.Model):
    STATUS_CHOICES = (
        ('PENDING', _('Pending')),
        ('APPROVED', _('Approved')),
        ('COMPLETED', _('Donated')),
        ('NO_SHOW', _('No show')),
        ('REJECTED', _('Rejected')),
        ('CANCELLED', _('Cancelled')),
    )

    donor = models.ForeignKey(
        DonorProfile,
        on_delete=models.CASCADE,
        related_name='appointments'
    )

    location = models.ForeignKey(
        AppointmentLocation,
        on_delete=models.PROTECT,
        related_name='appointments',
        null=True,
        blank=True
    )

    appointment_date = models.DateField()
    appointment_time = models.TimeField(default=time(9, 0))
    donated_units = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text=_("Used when appointment is marked donated."),
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='PENDING'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-appointment_date', '-appointment_time']
        constraints = [
            models.UniqueConstraint(
                fields=['donor', 'appointment_date', 'appointment_time', 'location'],
                condition=~Q(status__in=['CANCELLED', 'REJECTED']),
                name='one_active_appointment_per_donor_slot'
            )
        ]

    def __str__(self):
        return f"{self.donor.user.email} - {self.appointment_date} {self.appointment_time}"

    def save(self, *args, **kwargs):
        creating = self._state.adding
        previous_status = None
        if not creating and self.pk:
            previous_status = Appointment.objects.filter(pk=self.pk).values_list(
                'status',
                flat=True
            ).first()

        super().save(*args, **kwargs)

        if self.status == 'COMPLETED' and previous_status != 'COMPLETED':
            if self.donor and self.donor.blood_group:
                Donation.objects.get_or_create(
                    appointment=self,
                    defaults={
                        'donor': self.donor,
                        'blood_group': self.donor.blood_group,
                        'units': self.donated_units or 1,
                    }
                )


class Donation(models.Model):
    donor = models.ForeignKey(
        DonorProfile,
        on_delete=models.CASCADE,
        related_name='donations'
    )
    appointment = models.OneToOneField(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='donation'
    )
    blood_group = models.CharField(
        max_length=3,
        choices=DonorProfile.BloodGroup.choices
    )
    units = models.PositiveIntegerField(default=1)
    donated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-donated_at']

    def __str__(self):
        return f"{self.donor.user.email} - {self.blood_group}"


class BloodStock(models.Model):
    blood_group = models.CharField(
        max_length=3,
        choices=DonorProfile.BloodGroup.choices,
        unique=True
    )
    units = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['blood_group']

    def __str__(self):
        return f"{self.blood_group} ({self.units})"


class HospitalBloodStock(models.Model):
    location = models.ForeignKey(
        AppointmentLocation,
        on_delete=models.CASCADE,
        related_name='blood_stocks'
    )
    blood_group = models.CharField(
        max_length=3,
        choices=DonorProfile.BloodGroup.choices
    )
    units = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['location__name', 'blood_group']
        constraints = [
            models.UniqueConstraint(
                fields=['location', 'blood_group'],
                name='unique_hospital_stock_per_group'
            )
        ]

    def __str__(self):
        return f"{self.location.name} - {self.blood_group} ({self.units})"
