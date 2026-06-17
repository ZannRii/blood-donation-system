from django.conf import settings
from django.core.mail import send_mail
from django.utils.translation import gettext_lazy as _


def send_appointment_status_email(appointment):
    if not appointment or not appointment.donor:
        return

    user = appointment.donor.user
    if not user or not user.email:
        return

    status_label = appointment.get_status_display()
    if appointment.status == 'COMPLETED':
        status_label = _("%(status)s (%(units)s unit(s))") % {
            'status': status_label,
            'units': appointment.donated_units,
        }
    date_str = appointment.appointment_date.strftime('%Y-%m-%d')
    time_str = appointment.appointment_time.strftime('%I:%M %p')
    location = appointment.location.name if appointment.location else _("TBD")

    subject = _("Appointment status updated")
    body = _(
        "Hello %(name)s,\n\n"
        "Your appointment on %(date)s at %(time)s (%(location)s) is now marked as %(status)s.\n"
    ) % {
        'name': user.display_name or user.email,
        'date': date_str,
        'time': time_str,
        'location': location,
        'status': status_label,
    }

    if appointment.status == 'NO_SHOW':
        body += _("\nPlease reschedule from your dashboard.\n")

    body += _("\nThank you,\nBloodConnect")

    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', None)
    send_mail(
        subject,
        body,
        from_email,
        [user.email],
        fail_silently=True,
    )


def send_account_deactivation_email(user, reason):
    if not user or not user.email:
        return

    subject = _("Account temporarily deactivated")
    body = _(
        "Hello %(name)s,\n\n"
        "Your BloodConnect account has been temporarily deactivated.\n"
        "Reason: %(reason)s\n\n"
        "Please contact system admin to reactivate your account.\n\n"
        "Thank you,\nBloodConnect"
    ) % {
        'name': user.display_name or user.email,
        'reason': reason,
    }

    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', None)
    send_mail(
        subject,
        body,
        from_email,
        [user.email],
        fail_silently=True,
    )
