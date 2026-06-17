from django.conf import settings
from django.core.mail import send_mail
from django.utils.translation import gettext_lazy as _

from .models import BloodRequest


def send_request_status_email(blood_request: BloodRequest) -> None:
    if not blood_request or not blood_request.requester or not blood_request.requester.email:
        return

    subject = _("Blood request update")
    if blood_request.status == BloodRequest.Status.FULFILLED:
        message = _(
            "Your request for {patient} ({group}) is fulfilled.\n"
            "Hospital: {hospital}\n"
            "Details: {details}\n"
        ).format(
            patient=blood_request.patient_name,
            group=blood_request.blood_group,
            hospital=blood_request.hospital,
            details=blood_request.fulfillment_note or _("Fulfilled by admin."),
        )
    elif blood_request.status == BloodRequest.Status.CANCELLED:
        message = _(
            "Your request for {patient} ({group}) was cancelled by admin.\n"
            "Hospital: {hospital}\n"
        ).format(
            patient=blood_request.patient_name,
            group=blood_request.blood_group,
            hospital=blood_request.hospital,
        )
    else:
        return

    send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [blood_request.requester.email],
        fail_silently=True,
    )
