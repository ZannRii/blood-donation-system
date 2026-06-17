from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy

from .views import (
    dashboard,
    login_view,
    logout_view,
    register,
    resend_verification,
    resend_verification_public,
    NormalizedPasswordResetConfirmView,
    verify_email,
    verify_email_sent,
    profile,
    nrc_verification,
    request_dual_role,
)
from .forms import CustomPasswordResetForm

urlpatterns = [
    path('register/', register, name='register'),
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('dashboard/', dashboard, name='dashboard'),
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='registration/password_reset_form.html',
            email_template_name='registration/password_reset_email.html',
            form_class=CustomPasswordResetForm,
            success_url=reverse_lazy('password_reset_done'),
        ),
        name='password_reset'
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='registration/password_reset_done.html'
        ),
        name='password_reset_done'
    ),
    path(
        'reset/<uidb64>/<token>/',
        NormalizedPasswordResetConfirmView.as_view(
            template_name='registration/password_reset_confirm.html',
            success_url=reverse_lazy('password_reset_complete'),
        ),
        name='password_reset_confirm'
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='registration/password_reset_complete.html'
        ),
        name='password_reset_complete'
    ),
    path('verify-email/sent/', verify_email_sent, name='verify_email_sent'),
    path('verify-email/resend/', resend_verification, name='resend_verification'),
    path('verify-email/resend-public/', resend_verification_public, name='resend_verification_public'),
    path('verify-email/<uidb64>/<token>/', verify_email, name='verify_email'),
    path('profile/', profile, name='profile'),
    path('kyc/nrc/', nrc_verification, name='nrc_verification'),
    path('role-request/dual/', request_dual_role, name='request_dual_role'),
]
