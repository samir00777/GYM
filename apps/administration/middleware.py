from contextvars import ContextVar

from apps.core.utils import client_ip

current_actor = ContextVar("current_actor", default=(None, None))


class AuditLogMiddleware:
    """Keeps the current user and IP address so audit entries can name them."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = current_actor.set((request.user, client_ip(request)))
        try:
            return self.get_response(request)
        finally:
            current_actor.reset(token)
