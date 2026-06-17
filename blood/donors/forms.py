from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.validators import normalize_myanmar_phone, normalize_nrc, validate_myanmar_nrc
from accounts.models import User
from .models import Appointment, AppointmentLocation, DonorProfile
from .scheduling import generate_daily_slots, get_slot_choices


class AppointmentForm(forms.ModelForm):
    appointment_time = forms.TimeField(
        label=_('Time'),
        widget=forms.Select(),
        input_formats=['%H:%M']
    )

    class Meta:
        model = Appointment
        fields = ['location', 'appointment_date', 'appointment_time']
        widgets = {
            'appointment_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        available_times = kwargs.pop('available_times', None)
        super().__init__(*args, **kwargs)
        active_locations = AppointmentLocation.objects.filter(is_active=True)
        self.fields['location'].queryset = active_locations
        self.fields['location'].required = True
        self.fields['location'].empty_label = None
        self.fields['location'].label = _('Donation location')
        try:
            only_location = active_locations.get()
        except AppointmentLocation.MultipleObjectsReturned:
            only_location = None
        except AppointmentLocation.DoesNotExist:
            only_location = None
        if only_location:
            self.fields['location'].initial = only_location
            self.fields['location'].widget = forms.HiddenInput()
        self.fields['appointment_time'].widget.choices = get_slot_choices(available_times)
        self.fields['appointment_date'].widget.attrs['min'] = timezone.localdate().isoformat()

    def clean_appointment_date(self):
        date = self.cleaned_data['appointment_date']

        if date < timezone.now().date():
            raise forms.ValidationError(_("Past dates are not allowed."))

        return date

    def clean_appointment_time(self):
        selected_time = self.cleaned_data['appointment_time']
        if selected_time not in generate_daily_slots():
            raise forms.ValidationError(_("Selected time is outside service hours."))
        return selected_time

    def clean(self):
        cleaned_data = super().clean()
        location = cleaned_data.get('location')
        date = cleaned_data.get('appointment_date')
        time_value = cleaned_data.get('appointment_time')
        if location and date and time_value:
            if date == timezone.localdate():
                now_time = timezone.localtime().time()
                if time_value <= now_time:
                    raise forms.ValidationError(_("Selected time is already in the past."))
            existing_count = Appointment.objects.filter(
                appointment_date=date,
                appointment_time=time_value,
                location=location
            ).exclude(status__in=['CANCELLED', 'REJECTED']).count()
            if existing_count >= location.capacity_per_slot:
                raise forms.ValidationError(_("That time slot is already booked."))
        return cleaned_data


class DonorProfileForm(forms.ModelForm):
    nrc_number = forms.CharField(
        label=_('NRC number'),
        required=True,
    )
    display_name = forms.CharField(
        label=_('Display name'),
        required=False,
        help_text=_('Public name shown in the app')
    )
    gender = forms.ChoiceField(
        label=_('Gender'),
        choices=User.Gender.choices,
        required=False
    )

    class Meta:
        model = DonorProfile
        fields = ['blood_group', 'weight', 'phone', 'last_donation_date']
        widgets = {
            'last_donation_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        self.nrc_changed = False
        self.order_fields([
            'display_name',
            'gender',
            'nrc_number',
            'blood_group',
            'weight',
            'phone',
            'last_donation_date',
        ])
        if self.user:
            self.fields['display_name'].initial = self.user.preferred_name
            self.fields['gender'].initial = self.user.gender
            self.fields['nrc_number'].initial = self.user.nrc_number
            self._initial_nrc_number = normalize_nrc(self.user.nrc_number or '')
        else:
            self._initial_nrc_number = ''

    def save(self, commit=True):
        profile = super().save(commit=False)
        if self.user:
            self.user.preferred_name = (self.cleaned_data.get('display_name') or '').strip()
            self.user.gender = self.cleaned_data.get('gender') or ''
            self.user.nrc_number = self.cleaned_data.get('nrc_number') or ''
            new_nrc = normalize_nrc(self.user.nrc_number or '')
            self.nrc_changed = new_nrc != self._initial_nrc_number
            if self.nrc_changed:
                self.user.is_nrc_verified = False
                self.user.nrc_verification_status = User.NRCStatus.PENDING
                self.user.nrc_rejection_reason = ''
                self.user.nrc_front_image = ''
                self.user.nrc_back_image = ''
                self.user.nrc_submitted_at = None
            if commit:
                self.user.save()
        if commit:
            profile.save()
        return profile

    def clean_phone(self):
        phone = self.cleaned_data.get('phone')
        return normalize_myanmar_phone(phone)

    def clean_nrc_number(self):
        nrc_number = normalize_nrc(self.cleaned_data.get('nrc_number', ''))
        validate_myanmar_nrc(nrc_number)
        queryset = User.objects.filter(nrc_number=nrc_number)
        if self.user:
            queryset = queryset.exclude(pk=self.user.pk)
        if queryset.exists():
            raise forms.ValidationError(_('This NRC is already used by another account.'))
        return nrc_number
