import logging
from datetime import timedelta

from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import (
    DetailView,
    FormView,
    ListView,
    TemplateView,
    View,
)

from apps.administration.services import log_action
from apps.core.mixins import MemberRequiredMixin, RoleRequiredMixin
from apps.core.utils import client_ip, format_inr
from apps.notifications.services import leave_waiting

from . import refunds, services
from .documents import credit_note_pdf
from .forms import (
    CancelForm,
    CheckoutForm,
    CoveredMemberForm,
    FreezeForm,
    RefundForm,
    TransferForm,
)
from .models import (
    ClassPack,
    CreditNote,
    Invoice,
    MembershipPlan,
    Payment,
    Refund,
    Subscription,
)
from .webhooks import handle_webhook

logger = logging.getLogger(__name__)

NOT_PAID = "The payment did not go through. Try again, or pay at the front desk."
STATUS_TRIES = 20
ANSWERS = {
    "paid": "it is paid.",
    "pending": "the bank still works on it.",
    "failed": "it was not paid.",
    "open": "nobody has tried to pay it.",
    "unknown": "the provider gave no clear answer.",
}
BUYERS = ("MEMBER", "FRONT_DESK", "BRANCH_MANAGER", "ADMIN")
YEAR = 12


class PlanListView(ListView):
    template_name = "billing/plans.html"
    context_object_name = "plans"

    @cached_property
    def period(self):
        period = self.request.GET.get("period")
        if period in ("monthly", "yearly"):
            return period
        yearly = MembershipPlan.objects.filter(is_active=True, duration_months__gte=12)
        return "yearly" if yearly.exists() else "monthly"

    def get_queryset(self):
        plans = MembershipPlan.objects.filter(is_active=True)
        if self.period == "yearly":
            return plans.filter(duration_months__gte=YEAR)
        return plans.filter(duration_months__lt=YEAR)

    def get_context_data(self, **kwargs):
        user = self.request.user
        return super().get_context_data(
            period=self.period,
            packs=[
                (pack, services.quote_pack(pack).total)
                for pack in ClassPack.objects.filter(is_active=True)
            ],
            has_guest_passes=any(plan.guest_passes for plan in self.object_list),
            can_buy=not user.is_authenticated or user.role in BUYERS,
            **kwargs,
        )


class CheckoutView(RoleRequiredMixin, FormView):
    """?plan=<slug or id>, ?pack=<id> or ?renew=<id>; staff add ?member=GF-000123."""

    allowed_roles = BUYERS
    form_class = CheckoutForm
    template_name = "billing/checkout.html"

    @cached_property
    def at_desk(self):
        return self.request.user.is_staff_role()

    @cached_property
    def member(self):
        if self.at_desk:
            return services.desk_member(self.request.user, self.request.GET["member"])
        return self.request.user.member_profile

    @cached_property
    def pack(self):
        pk = self.request.GET.get("pack")
        if not pk:
            return None
        if not pk.isdigit():
            raise Http404("There is no such class pack.")
        return get_object_or_404(ClassPack, pk=pk, is_active=True)

    @cached_property
    def renewal(self):
        """An unpaid renewal that the daily command prepared for this member."""
        pk = self.request.GET.get("renew", "")
        if not pk.isdigit():
            return None
        return get_object_or_404(
            self.member.subscriptions.select_related("plan"),
            pk=pk,
            status=Subscription.Status.PENDING,
            payment=None,
        )

    def get(self, request, *args, **kwargs):
        if self.at_desk and not request.GET.get("member"):
            return render(
                request,
                "billing/desk_member.html",
                {"page_title": "Sell to a member", "submit": "Open checkout"},
            )
        if request.headers.get("HX-Request"):
            return render(request, "billing/_summary.html", self._summary())
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if self.at_desk and not request.GET.get("member"):
            return redirect("billing:checkout")
        return super().post(request, *args, **kwargs)

    def _chosen_plan(self):
        plans = MembershipPlan.objects.filter(is_active=True)
        value = self.request.POST.get("plan") or self.request.GET.get("plan") or ""
        if value.isdigit():
            plan = plans.filter(pk=value).first()
        else:
            plan = plans.filter(slug=value).first()
        if plan is None and self.renewal:
            plan = self.renewal.plan
        return plan or plans.filter(is_popular=True).first() or plans.first()

    def _summary(self):
        if self.pack:
            return {"quote": services.quote_pack(self.pack), "pack": self.pack}
        plan, coupon, error = self._chosen_plan(), None, ""
        code = self.request.POST.get("coupon_code") or self.request.GET.get(
            "coupon_code"
        )
        try:
            coupon = services.try_coupon(code, plan, self.request.user)
        except ValidationError as problem:
            error = problem.message
        return {
            "plan": plan,
            "quote": services.quote_plan(plan, self.member, coupon) if plan else None,
            "coupon": coupon,
            "coupon_error": error,
        }

    def get_initial(self):
        if self.pack:
            return {"method": Payment.Method.UPI}
        start = self.renewal.start_date if self.renewal else None
        return {
            "plan": self._chosen_plan(),
            "branch": self.member.branch,
            "start_date": max(
                start or timezone.localdate(), services.next_start_date(self.member)
            ),
            "method": Payment.Method.UPI,
        }

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "member": self.member,
            "at_desk": self.at_desk,
            "pack": self.pack,
        }

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            at_desk=self.at_desk, member=self.member, **self._summary(), **kwargs
        )

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            if self.pack:
                payment = services.start_pack_purchase(
                    self.member, self.pack, method=data["method"]
                )
            else:
                payment = services.start_membership(
                    self.member,
                    data["plan"],
                    data["branch"],
                    data["start_date"],
                    coupon_code=data["coupon_code"],
                    method=data["method"],
                    replaces=self.renewal,
                )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        if payment.method == Payment.Method.CASH:
            services.settle_cash(payment)
        return services.payment_page(self.request, payment)


class PaymentCallbackView(RoleRequiredMixin, View):
    """The pay page posts the gateway's answer here. Posting twice is harmless."""

    allowed_roles = BUYERS
    http_method_names = ["post"]

    def post(self, request):
        order_id = request.POST.get("order_id", "")
        payment = get_object_or_404(
            services.payments_for(request.user).exclude(gateway_order_id=""),
            gateway_order_id=order_id,
        )
        if not services.confirm_payment(payment, request.POST):
            state = services.check_payment(payment)
            if state in ("pending", "unknown"):
                return redirect("billing:payment_status", pk=payment.pk)
            if state != "paid":
                messages.error(request, NOT_PAID)
        return redirect("billing:success", pk=payment.pk)


@method_decorator(csrf_exempt, name="dispatch")
class PaymentWebhookView(View):
    """The payment provider reports here, also when the browser of the member is closed."""

    http_method_names = ["post"]

    def post(self, request, gateway):
        raw_body = request.body
        provider = services.get_gateway()
        if gateway != provider.name:
            raise Http404
        signature = request.headers.get(provider.signature_header, "")
        if not provider.verify_webhook(raw_body, signature):
            logger.warning("Webhook with a wrong signature from %s", client_ip(request))
            return HttpResponseBadRequest("Wrong signature.")
        event_id = request.headers.get(provider.event_id_header, "")
        with leave_waiting():
            done = handle_webhook(provider, raw_body, event_id)
        return HttpResponse(status=200 if done else 500)


class PaymentStatusView(RoleRequiredMixin, DetailView):
    """Asks for a payment that is not confirmed yet, every 3 seconds for a minute."""

    allowed_roles = BUYERS
    template_name = "billing/payment_status.html"
    context_object_name = "payment"

    def get_queryset(self):
        return services.payments_for(self.request.user)

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        number = request.GET.get("try", "")
        self.number = min(int(number), STATUS_TRIES) if number.isdecimal() else 0
        receipt = reverse("billing:success", args=[self.object.pk])
        # The provider is asked at most every 8 seconds, however many tabs are open.
        if self.object.status not in (Payment.Status.CREATED, Payment.Status.FAILED):
            state = "paid"
        elif cache.add(f"ask-provider:{self.object.pk}", True, 8):
            state = services.check_payment(self.object)
        else:
            state = "pending"
        if state in ("failed", "open"):
            messages.error(request, NOT_PAID)
        if state in ("paid", "failed", "open"):
            if request.headers.get("HX-Request"):
                return HttpResponse(headers={"HX-Redirect": receipt})
            return redirect(receipt)
        return self.render_to_response(self.get_context_data())

    def get_template_names(self):
        if self.request.headers.get("HX-Request"):
            return ["billing/_payment_status.html"]
        return super().get_template_names()

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            next_try=self.number + 1, gave_up=self.number >= STATUS_TRIES, **kwargs
        )


class PaymentCheckView(RoleRequiredMixin, ListView):
    """Payments with a difference: a wrong amount, a second payment, a dispute."""

    allowed_roles = ("BRANCH_MANAGER", "ADMIN")
    template_name = "billing/payment_checks.html"
    context_object_name = "payments"
    paginate_by = 20

    def get_queryset(self):
        return services.payments_to_check(self.request.user)

    def post(self, request):
        pk = request.POST.get("pk", "")
        payment = get_object_or_404(self.get_queryset(), pk=pk if pk.isdecimal() else 0)
        if request.POST.get("action") == "done":
            log_action(
                "UPDATE",
                "Payment",
                payment.pk,
                {"checked": payment.failure_reason or "yes"},
            )
            Payment.objects.filter(pk=payment.pk).update(needs_check=False)
            messages.success(request, f"Payment {payment.pk} is marked as checked.")
        else:
            state = services.check_payment(payment)
            messages.info(request, f"Payment {payment.pk}: {ANSWERS[state]}")
        return redirect("billing:payment_checks")


class PaymentSuccessView(RoleRequiredMixin, DetailView):
    """The receipt. A payment that is still open shows the pay page again."""

    allowed_roles = BUYERS
    template_name = "billing/success.html"
    context_object_name = "payment"

    def get_queryset(self):
        return services.payments_for(self.request.user)

    def get(self, request, *args, **kwargs):
        payment = self.get_object()
        if payment.status in (Payment.Status.CREATED, Payment.Status.FAILED):
            # Perhaps it was paid, and only the way back to this site was lost.
            if payment.created_at < timezone.now() - timedelta(minutes=1):
                state = services.check_payment(payment)
                if state == "paid":
                    return redirect("billing:success", pk=payment.pk)
                if state == "pending":
                    return redirect("billing:payment_status", pk=payment.pk)
            return services.payment_page(request, payment)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        paid_at = self.object.paid_at
        return super().get_context_data(
            description=services.describe_payment(self.object),
            invoice=getattr(self.object, "invoice", None),
            is_new=bool(paid_at and paid_at > timezone.now() - timedelta(minutes=2)),
            at_desk=self.request.user.is_staff_role(),
            refunds=self.object.refunds.select_related("credit_note"),
            can_refund=not refunds.why_no_refund(self.object),
            **kwargs,
        )


class MySubscriptionView(MemberRequiredMixin, TemplateView):
    """Everything about the member's plan, credits, referrals and payments."""

    template_name = "billing/subscription.html"

    @cached_property
    def member(self):
        return self.request.user.member_profile

    def get_context_data(self, **kwargs):
        member, today = self.member, timezone.localdate()
        subscription = member.active_subscription()
        others = member.subscriptions.select_related("plan", "branch", "payer")
        context = {
            "member": member,
            "subscription": subscription,
            "upcoming": others.filter(
                status=Subscription.Status.ACTIVE, start_date__gt=today
            ).order_by("start_date"),
            "renewals": others.filter(
                status=Subscription.Status.PENDING, payment=None
            ).order_by("start_date"),
            "wallet": getattr(member, "credit_wallet", None),
            "referrals": member.referrals_made.count(),
            "rewards": member.referrals_made.filter(reward_given=True).count(),
            "reward_days": services.REFERRAL_FREE_DAYS,
            "reward_credits": services.REFERRAL_CREDITS,
            "signup_link": self.request.build_absolute_uri(
                f"{reverse('accounts:signup')}?ref={member.referral_code}"
            ),
            "page_obj": Paginator(
                services.payments_for(self.request.user).exclude(
                    status__in=[Payment.Status.CREATED, Payment.Status.FAILED]
                ),
                12,
            ).get_page(self.request.GET.get("page")),
        }
        if subscription:
            length = (subscription.end_date - subscription.start_date).days or 1
            plan = subscription.plan
            context |= {
                "is_owner": services.is_owner(subscription),
                "days_percent": min(
                    100, round(subscription.days_left() * 100 / length)
                ),
                "freeze_left": max(
                    0, plan.freeze_days_allowed - subscription.freeze_days_used
                ),
                "covered": services.covered_subscriptions(subscription),
                "covered_form": CoveredMemberForm(),
            }
        else:
            context["last"] = (
                others.exclude(status=Subscription.Status.PENDING)
                .order_by("-end_date")
                .first()
            )
        return super().get_context_data(**(context | kwargs))

    def post(self, request):
        """Resume, renewal reminder, and people on a shared plan."""
        subscription = self.member.active_subscription()
        if subscription is None:
            raise Http404("There is no running membership.")
        action = request.POST.get("action")
        try:
            if action == "resume":
                services.resume_membership(subscription)
                messages.success(request, "Your membership is active again.")
            elif action == "auto_renew" and services.is_owner(subscription):
                subscription.auto_renew = not subscription.auto_renew
                subscription.save(update_fields=["auto_renew", "updated_at"])
                messages.success(
                    request,
                    (
                        "We will prepare your renewal a week before the end."
                        if subscription.auto_renew
                        else "We will not prepare a renewal."
                    ),
                )
            elif action == "add_member":
                form = CoveredMemberForm(request.POST)
                if not form.is_valid():
                    return self.render_to_response(
                        self.get_context_data(covered_form=form)
                    )
                try:
                    services.add_covered_member(
                        subscription, form.cleaned_data["email"]
                    )
                except ValidationError as error:
                    form.add_error("email", error)
                    return self.render_to_response(
                        self.get_context_data(covered_form=form)
                    )
                messages.success(request, "They are on your plan now.")
            elif action == "remove_member" and services.is_owner(subscription):
                pk = request.POST.get("covered", "")
                if not pk.isdigit():
                    raise Http404("There is no such person on this plan.")
                services.remove_covered_member(subscription, pk)
                messages.success(request, "They are off your plan.")
            else:
                raise Http404("There is no such action.")
        except Subscription.DoesNotExist as error:
            raise Http404("There is no such person on this plan.") from error
        except ValidationError as error:
            messages.error(request, error.message)
        return redirect("billing:subscription")


class MembershipChangeMixin(MemberRequiredMixin):
    """Freeze, transfer and cancel: only for the payer of a running membership."""

    template_name = "components/form_page.html"
    success_url = reverse_lazy("billing:subscription")
    needs_active = True

    @cached_property
    def subscription(self):
        return self.request.user.member_profile.active_subscription()

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if user.is_authenticated and user.role == "MEMBER":
            problem = self.why_not()
            if problem:
                messages.error(request, problem)
                return redirect(self.success_url)
        return super().dispatch(request, *args, **kwargs)

    def why_not(self):
        subscription = self.subscription
        if subscription is None:
            return "You have no running membership."
        if not services.is_owner(subscription):
            return "Only the person who pays for this plan can change it."
        if self.needs_active and subscription.status != Subscription.Status.ACTIVE:
            return "Your membership is frozen. Resume it first."
        return ""

    def get_context_data(self, **kwargs):
        return super().get_context_data(cancel_url=self.success_url, **kwargs)


class FreezeMembershipView(MembershipChangeMixin, FormView):
    form_class = FreezeForm
    extra_context = {
        "page_title": "Freeze your membership",
        "page_text": "You cannot check in during a freeze. The end date moves back by "
        "the same number of days, also for the people on your plan. Classes booked "
        "in that time are cancelled.",
        "submit_label": "Freeze membership",
    }

    def why_not(self):
        problem = super().why_not()
        if problem:
            return problem
        plan = self.subscription.plan
        if self.subscription.freeze_days_used >= plan.freeze_days_allowed:
            return (
                "You have used all your freeze days."
                if plan.freeze_days_allowed
                else "This plan has no freeze days."
            )
        return ""

    def get_initial(self):
        return {"start_date": timezone.localdate()}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "subscription": self.subscription}

    def form_valid(self, form):
        start, days = form.cleaned_data["start_date"], form.cleaned_data["days"]
        try:
            services.freeze_membership(self.subscription, start, days)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(
            self.request,
            f"Frozen from {start:%d %b %Y} for {days} day{'' if days == 1 else 's'}.",
        )
        return super().form_valid(form)


class TransferMembershipView(MembershipChangeMixin, FormView):
    form_class = TransferForm
    template_name = "billing/transfer.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "subscription": self.subscription}

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            subscription=self.subscription,
            quote=services.transfer_quote(self.subscription),
            **kwargs,
        )

    def form_valid(self, form):
        try:
            transfer = services.request_transfer(
                self.subscription, form.cleaned_data["to_email"]
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        return services.payment_page(self.request, transfer.payment)


class CancelMembershipView(MembershipChangeMixin, FormView):
    form_class = CancelForm
    needs_active = False
    extra_context = {
        "page_title": "Cancel your membership",
        "page_text": "Your access ends today, also for the people on your plan, and "
        "your booked classes are cancelled. If you only need a break, freeze it.",
        "submit_label": "Cancel membership",
    }

    def form_valid(self, form):
        services.cancel_membership(self.subscription, form.cleaned_data["reason"])
        messages.success(self.request, "Your membership is cancelled.")
        return super().form_valid(form)


class InvoiceDownloadView(RoleRequiredMixin, View):
    allowed_roles = BUYERS

    def get(self, request, pk):
        invoice = get_object_or_404(
            Invoice.objects.select_related("payment__member__user", "payment__branch"),
            pk=pk,
            payment__in=services.payments_for(request.user),
        )
        response = HttpResponse(
            services.invoice_pdf(invoice), content_type="application/pdf"
        )
        name = services.invoice_filename(invoice)
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response


class RefundRequestView(RoleRequiredMixin, FormView):
    """A member asks for money back, or staff ask for them."""

    sensitive = True
    allowed_roles = BUYERS
    form_class = RefundForm
    template_name = "billing/refund_form.html"

    @cached_property
    def payment(self):
        return get_object_or_404(
            services.payments_for(self.request.user), pk=self.kwargs["pk"]
        )

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.role in BUYERS:
            problem = refunds.why_no_refund(self.payment)
            if not problem and request.user.is_member():
                amount, text = refunds.suggested_refund(self.payment)
                problem = "" if amount else f"{text} Please talk to the front desk."
            if problem:
                messages.error(request, problem)
                return redirect("billing:success", pk=self.payment.pk)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "payment": self.payment,
            "user": self.request.user,
        }

    def form_valid(self, form):
        data, is_member = form.cleaned_data, self.request.user.is_member()
        try:
            refunds.request_refund(
                self.payment,
                form.suggested if is_member else data["amount"],
                data["reason"],
                self.request.user,
                note=data["note"],
                method=data.get("method", ""),
                end_product=data.get("end_product", True),
                ends_on=data.get("ends_on"),
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        messages.success(
            self.request,
            (
                "We got your request and write to you soon."
                if is_member
                else "The refund is requested. Another person decides about it."
            ),
        )
        if is_member:
            return redirect("billing:success", pk=self.payment.pk)
        return redirect("billing:refunds")

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            payment=self.payment,
            description=services.describe_payment(self.payment),
            **kwargs,
        )


class RefundListView(RoleRequiredMixin, ListView):
    """Open refunds with their buttons, and the ones that are finished."""

    sensitive = True
    allowed_roles = ("FRONT_DESK", "BRANCH_MANAGER", "ADMIN")
    template_name = "billing/refund_list.html"
    context_object_name = "refunds"
    paginate_by = 12

    def get(self, request, *args, **kwargs):
        # The search opens the refund form of a payment or an invoice.
        words = request.GET.get("payment", "").strip()
        if words:
            found = services.payments_for(request.user).filter(
                Q(invoice__number__iexact=words)
                | Q(pk=int(words) if words.isdecimal() and len(words) < 18 else 0)
            )
            if found:
                return redirect("billing:refund_request", pk=found[0].pk)
            messages.error(request, f"No payment or invoice has the number {words}.")
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        found = refunds.visible_refunds(self.request.user)
        if self.request.GET.get("show") == "finished":
            return found.exclude(status__in=refunds.OPEN).select_related("credit_note")
        return found.filter(status__in=refunds.OPEN).order_by("created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(
            show=self.request.GET.get("show", ""), **kwargs
        )
        for refund in context["refunds"]:
            refund.problem = refunds.why_not_decide(refund, self.request.user)
            refund.is_mine = refund.requested_by_id == self.request.user.pk
            refund.description = services.describe_payment(refund.payment)
        return context


class RefundDecisionView(RoleRequiredMixin, View):
    sensitive = True
    allowed_roles = ("FRONT_DESK", "BRANCH_MANAGER", "ADMIN")
    http_method_names = ["post"]

    def post(self, request, pk):
        refund = get_object_or_404(refunds.visible_refunds(request.user), pk=pk)
        action, note = request.POST.get("action"), request.POST.get("note", "")
        try:
            if action == "approve":
                refund = refunds.approve_refund(refund, request.user)
            elif action == "reject":
                refund = refunds.reject_refund(refund, request.user, note)
            elif action == "retry":
                refund = refunds.try_again(refund, request.user)
            elif action == "cash":
                refund = refunds.try_again(refund, request.user, in_cash=True)
            elif action == "paid":
                refund = self.paid_out(refund)
            else:
                return HttpResponseBadRequest("Unknown action.")
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            state = refund.get_status_display()
            messages.success(
                request, f"Refund of {format_inr(refund.amount)}: {state}."
            )
        return redirect("billing:refunds")

    def paid_out(self, refund):
        """Cash left the till, or a manager saw it as done in the provider's dashboard."""
        is_cash = refund.method == Refund.Method.CASH
        if not is_cash and self.request.user.role == "FRONT_DESK":
            raise ValidationError("A manager or an admin checks this.")
        if is_cash and refund.status != Refund.Status.APPROVED:
            raise ValidationError("This refund is not waiting for cash.")
        return refunds.complete_refund(refund)


class CreditNoteDownloadView(RoleRequiredMixin, View):
    allowed_roles = BUYERS

    def get(self, request, pk):
        credit_note = get_object_or_404(
            CreditNote.objects.select_related("refund", "invoice__payment__branch"),
            pk=pk,
            invoice__payment__in=services.payments_for(request.user),
        )
        response = HttpResponse(
            credit_note_pdf(credit_note), content_type="application/pdf"
        )
        name = services.invoice_filename(credit_note)
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response
