from django.contrib import admin
from .models import (
    Appointment,
    AppointmentLocation,
    BloodStock,
    DonorProfile,
    Donation,
    HospitalBloodStock,
)


@admin.register(DonorProfile)
class DonorProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'blood_group',
        'weight',
        'phone',
        'last_donation_date',
    )
    search_fields = ('user__email',)


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = (
        'donor',
        'location',
        'appointment_date',
        'appointment_time',
        'status',
        'created_at',
    )
    list_filter = ('status', 'appointment_date', 'location')
    search_fields = ('donor__user__email',)


@admin.register(AppointmentLocation)
class AppointmentLocationAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'city',
        'capacity_per_slot',
        'is_active',
    )
    list_filter = ('city', 'is_active')
    search_fields = ('name', 'city')


@admin.register(Donation)
class DonationAdmin(admin.ModelAdmin):
    list_display = (
        'donor',
        'blood_group',
        'units',
        'donated_at',
        'appointment',
    )
    list_filter = ('blood_group', 'donated_at')
    search_fields = ('donor__user__email',)


@admin.register(BloodStock)
class BloodStockAdmin(admin.ModelAdmin):
    list_display = (
        'blood_group',
        'units',
        'updated_at',
    )


@admin.register(HospitalBloodStock)
class HospitalBloodStockAdmin(admin.ModelAdmin):
    list_display = (
        'location',
        'blood_group',
        'units',
        'updated_at',
    )
    list_filter = ('location__city', 'blood_group')
    search_fields = ('location__name', 'location__city')
