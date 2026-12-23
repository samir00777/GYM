from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import ListView, TemplateView, UpdateView, View

from apps.core.mixins import RoleRequiredMixin

from . import services
from .forms import NotificationPreferenceForm
from .models import Delivery, Notification, NotificationPreference


class NotificationListView(LoginRequiredMixin, ListView):
    template_name = "notifications/notification_list.html"
    context_object_name = "notifications"
    paginate_by = 12

    def get_queryset(self):
        queryset = self.request.user.notifications.all()
        category = self.request.GET.get("category")
        if category in Notification.Category.values:
            queryset = queryset.filter(category=category)
        return queryset

    def get_context_data(self, **kwargs):
        from apps.administration.services import live_announcements

        return super().get_context_data(
            categories=Notification.Category.choices,
            category=self.request.GET.get("category", ""),
            announcements=live_announcements(self.request.user),
            **kwargs,
        )


class MarkAllReadView(LoginRequiredMixin, View):
    """Marks everything as read, or one message (field "pk") and opens its page."""

    http_method_names = ["post"]

    def post(self, request):
        pk = request.POST.get("pk", "")
        if not pk:
            count = request.user.notifications.filter(is_read=False).update(
                is_read=True
            )
            messages.success(
                request,
                "All messages are marked as read." if count else "Nothing was unread.",
            )
            return redirect("notifications:list")
        notification = get_object_or_404(
            request.user.notifications, pk=pk if pk.isdecimal() else 0
        )
        notification.mark_read()
        if notification.link and url_has_allowed_host_and_scheme(
            notification.link, {request.get_host()}, request.is_secure()
        ):
            return redirect(notification.link)
        return redirect("notifications:list")


class NotificationBellView(LoginRequiredMixin, TemplateView):
    template_name = "notifications/_bell.html"

    def handle_no_permission(self):
        # The bell keeps polling after a session ends; the login page must not be
        # swapped into the navbar.
        if self.request.headers.get("HX-Request"):
            return HttpResponse(status=204)
        return super().handle_no_permission()

    def get_context_data(self, **kwargs):
        unread = self.request.user.notifications.filter(is_read=False).count()
        return super().get_context_data(unread_notifications=unread, **kwargs)


class PreferenceUpdateView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    form_class = NotificationPreferenceForm
    template_name = "notifications/preferences.html"
    success_url = reverse_lazy("notifications:preferences")
    success_message = "Your notification settings are saved."

    def get_object(self, queryset=None):
        return NotificationPreference.objects.get_or_create(user=self.request.user)[0]


class DeliveryListView(RoleRequiredMixin, ListView):
    """Messages that never left, with a button for another try."""

    allowed_roles = ("BRANCH_MANAGER", "ADMIN")
    template_name = "notifications/deliveries.html"
    context_object_name = "deliveries"
    paginate_by = 20

    def get_queryset(self):
        return services.failed_deliveries(self.request.user).select_related("user")

    def post(self, request):
        pk = request.POST.get("pk", "")
        delivery = get_object_or_404(
            self.get_queryset(), pk=pk if pk.isdecimal() else 0
        )
        if request.POST.get("action") == "close":
            delivery.status = Delivery.Status.SKIPPED
            delivery.save(update_fields=["status", "updated_at"])
            messages.info(request, "The message was put aside. It will not be sent.")
        elif services.send_again(delivery):
            messages.success(request, f"The message to {delivery.address} was sent.")
        else:
            messages.warning(
                request, "It did not work yet. The site tries again by itself."
            )
        return redirect("notifications:deliveries")
