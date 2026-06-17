import re

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.validators import normalize_myanmar_phone
from donors.models import AppointmentLocation

from .models import BloodRequest, RequesterVerification

CASE_REFERENCE_PATTERN = re.compile(r'^[A-Z]{2,8}-[A-Z]{2,8}-\d{4,12}(?:-\d{2,6})?$')


class BloodRequestForm(forms.ModelForm):
    hospital_location = forms.ModelChoiceField(
        queryset=AppointmentLocation.objects.none(),
        label=_('Hospital'),
        empty_label=_('Select hospital'),
        required=True
    )

    class Meta:
        model = BloodRequest
        fields = [
            'patient_name',
            'blood_group',
            'units',
            'needed_date',
            'hospital_location',
            'contact_phone',
            'doctor_instruction_image',
            'notes',
        ]
        widgets = {
            'needed_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        active_locations = AppointmentLocation.objects.filter(is_active=True).order_by('name')
        self.fields['hospital_location'].queryset = active_locations
        self.fields['doctor_instruction_image'].help_text = _(
            "Upload clear doctor instruction form image (mobile: select photo or take photo)."
        )
        self.fields['doctor_instruction_image'].widget.attrs.update({
            'accept': 'image/*',
            'class': 'request-file-native',
        })

    def clean_needed_date(self):
        needed_date = self.cleaned_data['needed_date']
        if needed_date < timezone.now().date():
            raise forms.ValidationError(_('Needed date cannot be in the past.'))
        return needed_date

    def clean_contact_phone(self):
        phone = self.cleaned_data.get('contact_phone')
        return normalize_myanmar_phone(phone)

    def clean(self):
        cleaned_data = super().clean()
        doctor_instruction_image = cleaned_data.get('doctor_instruction_image')
        current_image = getattr(self.instance, 'doctor_instruction_image', None)
        if not doctor_instruction_image and not current_image:
            self.add_error(
                'doctor_instruction_image',
                _('Please upload doctor instruction form image.'),
            )
        return cleaned_data

    def save(self, commit=True):
        blood_request = super().save(commit=False)
        location = self.cleaned_data['hospital_location']
        blood_request.hospital_location = location
        blood_request.hospital = location.name
        blood_request.city = location.city
        if commit:
            blood_request.save()
        return blood_request


class RequesterVerificationForm(forms.ModelForm):
    class Meta:
        model = RequesterVerification
        fields = [
            'hospital_location',
            'patient_relationship',
            'emergency_phone',
            'case_reference',
            'doctor_name',
            'proof_front_image',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['hospital_location'].queryset = AppointmentLocation.objects.filter(is_active=True).order_by('name')
        self.fields['case_reference'].help_text = _(
            "Use hospital-issued case ID format: HOSPITAL-DEPT-NUMBER or HOSPITAL-DEPT-NUMBER-SEQ "
            "(e.g., YGH-ER-20260303-0187, OSC-TRF-9281)."
        )
        self.fields['proof_front_image'].help_text = _('Clear photo of medical proof document.')
        self.fields['proof_front_image'].widget.attrs.update({
            'accept': 'image/*',
            'class': 'kyc-file-native',
        })

    def clean_emergency_phone(self):
        phone = self.cleaned_data.get('emergency_phone')
        return normalize_myanmar_phone(phone)

    def clean_case_reference(self):
        value = (self.cleaned_data.get('case_reference') or '').strip()
        normalized = re.sub(r'\s*-\s*', '-', value.upper())
        normalized = re.sub(r'\s+', '', normalized)
        if not CASE_REFERENCE_PATTERN.match(normalized):
            raise forms.ValidationError(
                _(
                    "Invalid reference ID format. Use HOSPITAL-DEPT-NUMBER or "
                    "HOSPITAL-DEPT-NUMBER-SEQ (e.g., OSC-TRF-9281)."
                )
            )
        return normalized

    def clean(self):
        cleaned_data = super().clean()
        hospital = cleaned_data.get('hospital_location')
        case_reference = cleaned_data.get('case_reference')
        if hospital and case_reference:
            duplicate = RequesterVerification.objects.filter(
                hospital_location=hospital,
                case_reference__iexact=case_reference,
            )
            if self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error(
                    'case_reference',
                    _(
                        "This reference ID is already used for the selected hospital. "
                        "Please check the official case ID and try again."
                    ),
                )

        front_new = cleaned_data.get('proof_front_image')
        front = front_new or getattr(self.instance, 'proof_front_image', None)
        if not front:
            raise forms.ValidationError(_('Please upload a clear medical proof image.'))
        if (
            self.instance.pk
            and self.instance.status == RequesterVerification.Status.REJECTED
            and not front_new
        ):
            raise forms.ValidationError(_('Please re-upload medical proof image before resubmitting.'))
        return cleaned_data
