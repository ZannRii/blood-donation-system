from django.urls import NoReverseMatch, reverse

from accounts.models import User

from .models import AdminNotification


def _resolve_link(url_name="", url_kwargs=None):
    link = ""
    if url_name:
        try:
            link = reverse(url_name, kwargs=url_kwargs or {})
        except NoReverseMatch:
            link = ""
    return link


def notify_users(*, users, title, message="", category=AdminNotification.Category.SYSTEM, url_name="", url_kwargs=None):
    user_ids = []
    for user in users:
        user_id = getattr(user, "pk", user)
        if user_id:
            user_ids.append(user_id)
    if not user_ids:
        return

    recipients = User.objects.filter(id__in=user_ids).only("id")
    if not recipients.exists():
        return

    link = _resolve_link(url_name=url_name, url_kwargs=url_kwargs)

    notifications = [
        AdminNotification(
            recipient=recipient,
            category=category,
            title=title,
            message=message,
            link=link,
        )
        for recipient in recipients
    ]
    AdminNotification.objects.bulk_create(notifications)


def notify_user(*, user, title, message="", category=AdminNotification.Category.SYSTEM, url_name="", url_kwargs=None):
    if not user or not getattr(user, "pk", None):
        return
    notify_users(
        users=[user.pk],
        title=title,
        message=message,
        category=category,
        url_name=url_name,
        url_kwargs=url_kwargs,
    )


def notify_admins(*, title, message="", category=AdminNotification.Category.SYSTEM, url_name="", url_kwargs=None):
    admins = User.objects.filter(is_staff=True, is_active=True).values_list("id", flat=True)
    notify_users(
        users=list(admins),
        title=title,
        message=message,
        category=category,
        url_name=url_name,
        url_kwargs=url_kwargs,
    )
