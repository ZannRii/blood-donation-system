from django.db.models import F, Q
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings

from .models import BloodStock, DonorProfile, Donation, HospitalBloodStock


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_donor_profile(sender, instance, created, **kwargs):
    if instance.role in {'DONOR', 'BOTH'}:
        DonorProfile.objects.get_or_create(user=instance)


@receiver(post_save, sender=Donation)
def update_stock_on_donation(sender, instance, created, **kwargs):
    if not created:
        return

    stock, _ = BloodStock.objects.get_or_create(
        blood_group=instance.blood_group
    )
    BloodStock.objects.filter(pk=stock.pk).update(
        units=F('units') + instance.units
    )
    effective_date = instance.donated_at.date()
    if instance.appointment and instance.appointment.appointment_date:
        effective_date = instance.appointment.appointment_date

    if instance.appointment and instance.appointment.location:
        hospital_stock, _ = HospitalBloodStock.objects.get_or_create(
            location=instance.appointment.location,
            blood_group=instance.blood_group
        )
        HospitalBloodStock.objects.filter(pk=hospital_stock.pk).update(
            units=F('units') + instance.units
        )

    DonorProfile.objects.filter(
        pk=instance.donor_id
    ).filter(
        Q(last_donation_date__isnull=True) | Q(last_donation_date__lt=effective_date)
    ).update(
        last_donation_date=effective_date
    )
