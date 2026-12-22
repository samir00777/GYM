from django.utils.functional import SimpleLazyObject

from .services import cart_count


class CartCountMiddleware:
    """Sets request.cart_count for the navbar. Counts only when a page shows it."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.cart_count = SimpleLazyObject(lambda: cart_count(request))
        return self.get_response(request)
