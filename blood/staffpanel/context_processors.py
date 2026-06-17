from .models import AdminNotification


def admin_notifications(request):
    if not request.user.is_authenticated:
        return {
            "admin_unread_notifications": 0,
            "admin_recent_notifications": [],
        }

    unread_count = AdminNotification.objects.filter(
        recipient=request.user,
        is_read=False,
    ).count()
    recent_notifications = AdminNotification.objects.filter(
        recipient=request.user
    ).order_by("-created_at")[:6]

    return {
        "admin_unread_notifications": unread_count,
        "admin_recent_notifications": recent_notifications,
    }
