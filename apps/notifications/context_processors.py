def unread_count(request):
    """Unread notifications for the bell in the navbar."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"unread_notifications": user.notifications.filter(is_read=False).count()}
