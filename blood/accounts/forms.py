from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import UserCreationForm, UserChangeForm, PasswordResetForm
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import User
from .validators import normalize_nrc, validate_myanmar_nrc


class RegistrationForm(UserCreationForm):
    role = forms.ChoiceField(
        label=_('Role'),
        choices=[
            ('DONOR', _('Donor')),
            ('REQUESTER', _('Requester')),
            ('BOTH', _('Dual role')),
        ]
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('email', 'nrc_number', 'role')


class LoginForm(forms.Form):
    email = forms.EmailField(label=_('Email'))
    password = forms.CharField(label=_('Password'), widget=forms.PasswordInput)

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        email = cleaned_data.get('email')
        password = cleaned_data.get('password')
        if email and password:
            account = User.objects.filter(email__iexact=email).first()
            if not account:
                raise forms.ValidationError(_('No account found with that email.'))
            if not account.is_active:
                raise forms.ValidationError(
                    account.deactivation_reason or _('Your account is deactivated. Please contact system admin.')
                )
            user = authenticate(self.request, email=email, password=password)
            if not user:
                raise forms.ValidationError(_('Incorrect password.'))
            cleaned_data['user'] = user
        return cleaned_data


class CustomUserChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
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


class AdminUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('email', 'nrc_number', 'role')


class CustomPasswordResetForm(PasswordResetForm):
    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip()
        if email:
            account = User.objects.filter(email__iexact=email).first()
            if not account:
                raise forms.ValidationError(_('No account found with that email.'))
            if not account.is_active:
                raise forms.ValidationError(
                    account.deactivation_reason or _('Your account is deactivated. Please contact system admin.')
                )
        return email


class UserProfileForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.nrc_changed = False
        self._initial_nrc_number = normalize_nrc(self.instance.nrc_number or '')

    def save(self, commit=True):
        user = super().save(commit=False)
        new_nrc = normalize_nrc(user.nrc_number or '')
        self.nrc_changed = new_nrc != self._initial_nrc_number
        if self.nrc_changed:
            user.is_nrc_verified = False
            user.nrc_verification_status = User.NRCStatus.PENDING
            user.nrc_rejection_reason = ''
            user.nrc_front_image = ''
            user.nrc_back_image = ''
            user.nrc_submitted_at = None
        if commit:
            user.save()
        return user

    def clean_nrc_number(self):
        nrc_number = normalize_nrc(self.cleaned_data.get('nrc_number', ''))
        validate_myanmar_nrc(nrc_number)
        queryset = User.objects.filter(nrc_number=nrc_number).exclude(pk=self.instance.pk)
        if queryset.exists():
            raise forms.ValidationError(_('This NRC is already used by another account.'))
        return nrc_number

    class Meta:
        model = User
        fields = ('preferred_name', 'gender', 'nrc_number')


class NRCSubmissionForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ('nrc_number', 'nrc_front_image', 'nrc_back_image')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._initial_nrc_number = normalize_nrc(self.instance.nrc_number or '')
        self.fields['nrc_front_image'].help_text = _('Clear photo of NRC front side.')
        self.fields['nrc_back_image'].help_text = _('Clear photo of NRC back side.')
        self.fields['nrc_front_image'].widget.attrs.update({
            'accept': 'image/*',
            'capture': 'environment',
            'class': 'kyc-file-native',
        })
        self.fields['nrc_back_image'].widget.attrs.update({
            'accept': 'image/*',
            'capture': 'environment',
            'class': 'kyc-file-native',
        })

    def clean_nrc_number(self):
        nrc_number = normalize_nrc(self.cleaned_data.get('nrc_number', ''))
        validate_myanmar_nrc(nrc_number)
        queryset = User.objects.filter(nrc_number=nrc_number).exclude(pk=self.instance.pk)
        if queryset.exists():
            raise forms.ValidationError(_('This NRC is already used by another account.'))
        return nrc_number

    def clean(self):
        cleaned_data = super().clean()
        front_new = cleaned_data.get('nrc_front_image')
        back_new = cleaned_data.get('nrc_back_image')
        front = front_new or self.instance.nrc_front_image
        back = back_new or self.instance.nrc_back_image
        if not front or not back:
            raise forms.ValidationError(_('Please upload both front and back NRC images.'))
        if self.instance.nrc_verification_status == User.NRCStatus.REJECTED and (not front_new or not back_new):
            raise forms.ValidationError(_('Please re-upload both front and back NRC images before resubmitting.'))
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.nrc_number = normalize_nrc(user.nrc_number or '')
        user.is_nrc_verified = False
        user.nrc_verification_status = User.NRCStatus.PENDING
        user.nrc_rejection_reason = ''
        user.nrc_submitted_at = timezone.now()
        if commit:
            user.save()
        return user


class DualRoleRequestForm(forms.Form):
    reason = forms.CharField(
        label=_('Why do you need dual role access?'),
        required=True,
        min_length=12,
        widget=forms.Textarea(attrs={'rows': 4}),
        help_text=_('Explain your real use case. Fake or abusive usage will be permanently blocked.')
    )
