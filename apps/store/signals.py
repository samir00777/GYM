from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .services import merge_carts


@receiver(user_logged_in)
def keep_visitor_cart(sender, request, user, **kwargs):
    """What a visitor put in the cart is still there after they log in."""
    if hasattr(request, "session"):
        merge_carts(request.session, user)
