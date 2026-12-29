"""The two addresses that the payment window calls. Both answer with JSON."""

from django.conf import settings
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.generic import View

from apps.billing.models import Payment
from apps.billing.services import payments_for
from apps.billing.views import BUYERS
from apps.core.mixins import RoleRequiredMixin

from . import services
from .gateway import RazorpayDemoGateway
from .models import DemoPayment


class DemoView(RoleRequiredMixin, View):
    """Works only while the dummy is the payment service of the site."""

    allowed_roles = BUYERS
    http_method_names = ["post"]

    def dispatch(self, request, *args, **kwargs):
        if settings.PAYMENT_GATEWAY != RazorpayDemoGateway.name:
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def site_payment(self, order_id: str) -> Payment:
        """The payment in this site. The order of somebody else gives 404."""
        return get_object_or_404(
            payments_for(self.request.user).filter(gateway=RazorpayDemoGateway.name),
            gateway_order_id=order_id or "none",
        )


class StartPaymentView(DemoView):
    """The person chose a way to pay and pressed the button."""

    def post(self, request):
        order_id = request.POST.get("order_id", "")
        self.site_payment(order_id)
        try:
            payment = services.start_payment(
                order_id, request.POST.get("method", ""), request.POST
            )
        except services.DemoError as error:
            return JsonResponse(
                {
                    "error": {
                        "code": "BAD_REQUEST_ERROR",
                        "description": error.description,
                        "field": error.field,
                    },
                    "is_paid": error.is_paid,
                },
                status=400,
            )
        return JsonResponse(
            {
                "payment_id": payment.payment_id,
                "detail": payment.detail,
                "step": services.next_step(payment),
            }
        )


class FinishPaymentView(DemoView):
    """The OTP, the button on the bank's page, or the answer in the UPI app."""

    def post(self, request, payment_id):
        payment = get_object_or_404(
            DemoPayment.objects.select_related("order"), payment_id=payment_id
        )
        site_payment = self.site_payment(payment.order.order_id)
        payment = services.finish_payment(payment, request.POST.get("answer", ""))
        if payment.status != DemoPayment.Status.CAPTURED:
            return JsonResponse(
                {
                    "status": payment.status,
                    "error": {
                        "code": "BAD_REQUEST_ERROR",
                        "description": payment.error,
                        "source": "customer",
                        "step": "payment_authentication",
                        "reason": "payment_failed",
                        "metadata": {
                            "order_id": payment.order.order_id,
                            "payment_id": payment.payment_id,
                        },
                    },
                }
            )
        self._store_method(site_payment, payment.method)
        return JsonResponse(
            {
                "status": payment.status,
                "answer": RazorpayDemoGateway().success_answer(payment),
            }
        )

    @staticmethod
    def _store_method(site_payment: Payment, used: str) -> None:
        """In the window people can choose another way. The receipt must name that one."""
        names = {used: name for name, used in RazorpayDemoGateway.methods.items()}
        Payment.objects.filter(pk=site_payment.pk).update(method=names[used])
