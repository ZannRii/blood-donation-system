from django import forms
from django.contrib.auth.password_validation import validate_password
from django.utils.translation import gettext_lazy as _

from accounts.models import User
from donors.models import DonorProfile


class StaffUserForm(forms.ModelForm):
    class Meta:
        model = User
        fields = (
            'email',
            'nrc_number',
            'role',
            'preferred_name',
            'gender',
            'is_active',
            'is_email_verified',
            'is_nrc_verified',
        )


class StaffUserCreateForm(StaffUserForm):
    password1 = forms.CharField(
        label=_('Password'),
        widget=forms.PasswordInput
    )
    password2 = forms.CharField(
        label=_('Confirm password'),
        widget=forms.PasswordInput
    )

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError(_('Passwords do not match.'))
        if password1:
            validate_password(password1)
        return cleaned_data


class StaffDonorProfileForm(forms.ModelForm):
    class Meta:
        model = DonorProfile
        fields = (
            'blood_group',
            'weight',
            'phone',
            'last_donation_date',
        )
