from django.conf import settings
from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.translation import gettext_lazy as _

from .tokens import email_verification_token


def send_verification_email(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    verify_url = request.build_absolute_uri(
        reverse('verify_email', kwargs={'uidb64': uid, 'token': token})
    )

    subject = _("Verify your email")
    message = _(
        "Hi {email},\n\n"
        "Please verify your email for BloodConnect by clicking the link below:\n"
        "{verify_url}\n\n"
        "If you did not create this account, you can ignore this email."
    ).format(email=user.email, verify_url=verify_url)

    send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )
