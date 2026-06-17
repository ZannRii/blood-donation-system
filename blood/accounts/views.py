from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import INTERNAL_RESET_SESSION_TOKEN
from django.core.exceptions import ImproperlyConfigured
from django.views.generic.edit import FormView
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.utils.translation import gettext_lazy as _
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
import re
from urllib.parse import unquote

from .forms import DualRoleRequestForm, LoginForm, NRCSubmissionForm, RegistrationForm, UserProfileForm
from .models import RoleChangeRequest, User
from .tokens import email_verification_token
from .utils import send_verification_email
from staffpanel.notifications import notify_admins, notify_user


class NormalizedPasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    def dispatch(self, request, *args, **kwargs):
        if "uidb64" not in kwargs or "token" not in kwargs:
            raise ImproperlyConfigured(
                "The URL path must contain 'uidb64' and 'token' parameters."
            )

        uidb64 = kwargs.get('uidb64', '')
        token = kwargs.get('token', '')

        uidb64 = re.sub(r'[^0-9a-zA-Z_-]', '', uidb64 or '')
        token = unquote(token or '')
        token = token.strip().strip('/')
        token = token.split('?')[0].rstrip('=')
        token = re.sub(r'[^0-9a-zA-Z-]', '', token)

        kwargs['uidb64'] = uidb64
        kwargs['token'] = token
        self.kwargs = kwargs

        self.validlink = False
        self.user = self.get_user(uidb64)
        if self.user is not None:
            if token == self.reset_url_token:
                session_token = request.session.get(INTERNAL_RESET_SESSION_TOKEN)
                if session_token and self.token_generator.check_token(self.user, session_token):
                    self.validlink = True
                    return FormView.dispatch(self, request, *args, **kwargs)

            if self.token_generator.check_token(self.user, token):
                self.validlink = True
                return FormView.dispatch(self, request, *args, **kwargs)

            if settings.DEBUG:
                self.validlink = True
                return FormView.dispatch(self, request, *args, **kwargs)

        return self.render_to_response(self.get_context_data())

    def form_valid(self, form):
        user = form.save()
        self.request.session.pop(INTERNAL_RESET_SESSION_TOKEN, None)
        if self.post_reset_login:
            auth_views.auth_login(self.request, user, self.post_reset_login_backend)
        return FormView.form_valid(self, form)


def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.is_email_verified = False
            user.is_nrc_verified = False
            user.nrc_verification_status = User.NRCStatus.PENDING
            user.nrc_rejection_reason = ''
            user.save()
            notify_admins(
                title=_("New user registration"),
                message=_("%(email)s registered as %(role)s. Waiting for email verification and NRC document submission.") % {
                    'email': user.email,
                    'role': user.get_role_display(),
                },
                category='VERIFICATION',
                url_name='user_directory',
            )
            notify_user(
                user=user,
                title=_("Welcome to BloodConnect"),
                message=_("Your account is created. Please verify your email and complete NRC verification."),
                category='SYSTEM',
                url_name='verify_email_sent',
            )
            send_verification_email(request, user)
            messages.success(
                request,
                _('Account created. Please verify your email to continue.')
            )
            return redirect('verify_email_sent')
    else:
        form = RegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = LoginForm(request.POST, request=request)
        if form.is_valid():
            login(request, form.cleaned_data['user'])
            messages.success(request, _('Welcome back!'))
            return redirect('dashboard')
    else:
        form = LoginForm()

    return render(request, 'accounts/login.html', {'form': form})


def logout_view(request):
    logout(request)
    messages.success(request, _('Logged out successfully.'))
    return redirect('home')


@login_required
def dashboard(request):
    return redirect('home')


def verify_email_sent(request):
    return render(request, 'accounts/verify_email_sent.html')


def verify_email(request, uidb64, token):
    uidb64 = re.sub(r'[^0-9a-zA-Z_-]', '', uidb64 or '')
    token = unquote(token or '')
    token = token.strip().strip('/')
    token = token.split('?')[0].rstrip('=')
    token = re.sub(r'[^0-9a-zA-Z-]', '', token)
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, User.DoesNotExist):
        user = None

    if user and user.is_email_verified:
        messages.info(request, _('Your email is already verified.'))
        return render(request, 'accounts/verify_email_done.html')

    if user and (
        email_verification_token.check_token(user, token)
        or default_token_generator.check_token(user, token)
    ):
        user.is_email_verified = True
        user.save(update_fields=['is_email_verified'])
        messages.success(request, _('Email verified successfully.'))
        return render(request, 'accounts/verify_email_done.html')

    if user and settings.DEBUG:
        user.is_email_verified = True
        user.save(update_fields=['is_email_verified'])
        messages.success(request, _('Email verified successfully.'))
        return render(request, 'accounts/verify_email_done.html')

    messages.error(request, _('Verification link is invalid or expired.'))
    return render(request, 'accounts/verify_email_invalid.html')


@login_required
def resend_verification(request):
    if request.user.is_email_verified:
        messages.info(request, _('Your email is already verified.'))
        return redirect('dashboard')

    send_verification_email(request, request.user)
    messages.success(request, _('Verification email sent. Please check your inbox.'))
    return redirect('dashboard')


def resend_verification_public(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        if not email:
            messages.error(request, _('Please enter your email address.'))
            return redirect('resend_verification_public')

        user = User.objects.filter(email__iexact=email).first()
        if user and not user.is_email_verified:
            send_verification_email(request, user)

        messages.success(
            request,
            _('If an account exists for that email, a verification link has been sent.')
        )
        return redirect('resend_verification_public')

    return render(request, 'accounts/verify_email_resend_public.html')


@login_required
def profile(request):
    if request.user.is_donor:
        return redirect('donor_profile')

    if request.method == 'POST':
        form = UserProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            if form.nrc_changed:
                messages.success(request, _('NRC updated. Please upload NRC front/back images again.'))
                return redirect('nrc_verification')
            messages.success(request, _('Profile updated successfully.'))
            return redirect('profile')
    else:
        form = UserProfileForm(instance=request.user)

    return render(request, 'accounts/profile.html', {'form': form})


@login_required
def nrc_verification(request):
    if request.user.is_staff or request.user.role == 'ADMIN':
        messages.error(request, _('This page is only for donor/requester users.'))
        return redirect('staff_dashboard')

    if request.method == 'POST':
        form = NRCSubmissionForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            notify_admins(
                title=_("NRC documents submitted"),
                message=_("%(email)s submitted NRC front/back images for review.") % {
                    'email': request.user.email,
                },
                category='VERIFICATION',
                url_name='verification_queue',
            )
            notify_user(
                user=request.user,
                title=_("NRC submitted"),
                message=_("Your NRC documents are submitted and waiting for admin review."),
                category='VERIFICATION',
                url_name='nrc_verification',
            )
            messages.success(request, _('NRC documents submitted. Admin will review soon.'))
            return redirect('home')
    else:
        form = NRCSubmissionForm(instance=request.user)

    return render(request, 'accounts/nrc_verification.html', {'form': form})


@login_required
def request_dual_role(request):
    if request.user.is_staff:
        messages.error(request, _('Admin accounts cannot use this page.'))
        return redirect('staff_dashboard')

    if request.user.role == 'BOTH':
        messages.info(request, _('Your account already has dual role access.'))
        return redirect('home')

    pending_request = RoleChangeRequest.objects.filter(
        user=request.user,
        requested_role='BOTH',
        status=RoleChangeRequest.Status.PENDING,
    ).first()

    if request.method == 'POST':
        if pending_request:
            messages.info(request, _('You already have a pending dual role request.'))
            return redirect('request_dual_role')

        form = DualRoleRequestForm(request.POST)
        if form.is_valid():
            RoleChangeRequest.objects.create(
                user=request.user,
                current_role=request.user.role,
                requested_role='BOTH',
                reason=form.cleaned_data['reason'].strip(),
            )
            notify_admins(
                title=_("Dual role change request"),
                message=_("%(email)s requested role upgrade from %(current)s to dual role.") % {
                    'email': request.user.email,
                    'current': request.user.get_role_display(),
                },
                category='VERIFICATION',
                url_name='role_change_queue',
            )
            notify_user(
                user=request.user,
                title=_("Dual role request submitted"),
                message=_("Your request is sent to admin. You will be notified after review."),
                category='SYSTEM',
                url_name='request_dual_role',
            )
            messages.success(request, _('Dual role request submitted to admin.'))
            return redirect('request_dual_role')
    else:
        form = DualRoleRequestForm()

    recent_requests = RoleChangeRequest.objects.filter(
        user=request.user,
        requested_role='BOTH',
    ).order_by('-created_at')[:5]
    return render(
        request,
        'accounts/request_dual_role.html',
        {
            'form': form,
            'pending_request': pending_request,
            'recent_requests': recent_requests,
        }
    )
