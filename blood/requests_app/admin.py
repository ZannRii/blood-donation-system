from django.contrib import admin

from .models import BloodRequest, RequesterVerification


@admin.register(BloodRequest)
class BloodRequestAdmin(admin.ModelAdmin):
    list_display = (
        'patient_name',
        'blood_group',
        'units',
        'needed_date',
        'doctor_instruction_image',
        'status',
        'requester',
        'created_at',
    )
    list_filter = ('status', 'blood_group', 'needed_date')
    search_fields = ('patient_name', 'hospital', 'city', 'requester__email')


@admin.register(RequesterVerification)
class RequesterVerificationAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'hospital_location',
        'patient_relationship',
        'status',
        'submitted_at',
        'reviewed_at',
    )
    list_filter = ('status', 'hospital_location', 'patient_relationship')
    search_fields = ('user__email', 'case_reference', 'doctor_name')
