from django.contrib import admin, messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView, View
from django.views.generic.base import ContextMixin

from apps.accounts.services import safe_next
from apps.administration import services as figures
from apps.administration import views as staff
from apps.administration.forms import default_period
from apps.billing.models import Payment

from . import services
from .forms import SalesFilterForm, TaskForm
from .models import Task
from .site import SHOW_SAMPLES

ROWS = 25
HITS = 6


class PanelMixin(ContextMixin):
    """Gives a page the frame of the panel. site is set in PanelSite.get_urls()."""

    site: admin.AdminSite = None
    title = ""

    def get_context_data(self, **kwargs):
        context = {
            **self.site.each_context(self.request),
            "title": self.title,
            "show_samples": not figures.samples_left_out(),
            "sample_sales": services.sample_sales(),
            "test_members": services.test_members(),
            **kwargs,
        }
        return super().get_context_data(**context)


class OverviewView(PanelMixin, TemplateView):
    template_name = "custom_admin/overview.html"
    title = "Overview"

    def get_context_data(self, **kwargs):
        user = self.request.user
        cards = services.overview_cards(user)
        shown = {card["key"] for card in cards}
        return super().get_context_data(
            cards=cards,
            missing=[
                (key, card[0])
                for key, card in services.CARDS.items()
                if key not in shown
            ],
            today=timezone.localdate(),
            **kwargs,
        )


# Sales


class SalesMixin:
    def sales_form(self) -> SalesFilterForm:
        data = {**default_period(), **self.request.GET.dict()}
        return SalesFilterForm(data, user=self.request.user)

    def chosen(self, form) -> tuple:
        """The payments and refunds of a valid form."""
        data = form.cleaned_data
        scope = figures.branch_scope(self.request.user, data.get("branch"))
        period = data["date_from"], data["date_to"], scope
        return (
            form.narrow(figures.paid_payments(*period)),
            form.narrow(figures.refunds_done(*period), "payment__"),
        )


class SalesView(PanelMixin, SalesMixin, TemplateView):
    template_name = "custom_admin/sales.html"
    title = "Sales"

    def get_context_data(self, **kwargs):
        form = self.sales_form()
        context = super().get_context_data(
            form=form, ranges=services.quick_ranges(timezone.localdate()), **kwargs
        )
        if not form.is_valid():
            return context
        payments, refunds = self.chosen(form)
        data = form.cleaned_data
        rows = figures.money_by_period(
            payments, refunds, data["date_from"], data["date_to"]
        )
        kinds = services.split_by_kind(payments)
        page = Paginator(services.sales_table(payments), ROWS).get_page(
            self.request.GET.get("page")
        )
        return {
            **context,
            "summary": services.sales_summary(payments, refunds),
            "rows": rows,
            "chart": services.chart("bar", rows, "net"),
            "kinds": kinds,
            "methods": services.split_by(
                payments, "method", dict(Payment.Method.choices)
            ),
            "branches": services.split_by(payments, "branch__name"),
            "items": services.sold_items(payments),
            "page_obj": page,
            "date_from": data["date_from"],
            "date_to": data["date_to"],
        }


# The other reports: the same figures as in the staff area, in the frame of the panel


class AttendanceReportPage(PanelMixin, staff.AttendanceReportView):
    template_name = "custom_admin/report_attendance.html"
    title = "Attendance report"


class RetentionReportPage(PanelMixin, staff.RetentionReportView):
    template_name = "custom_admin/report_retention.html"
    title = "Retention report"


class PayrollReportPage(PanelMixin, staff.PayrollReportView):
    template_name = "custom_admin/report_payroll.html"
    title = "Payroll report"


class ExportView(SalesMixin, staff.ExportCSVView):
    """One report as a CSV file, with the filters of its page."""

    site: admin.AdminSite = None

    def dated(self, page):
        return super().dated(page.replace("administration:", "admin:report_"))

    def get(self, request, report):
        if report == "revenue":  # Here it is called sales, with more filters.
            raise Http404("There is no such report.")
        return super().get(request, "revenue" if report == "sales" else report)

    def revenue(self):
        form = self.sales_form()
        if not form.is_valid():
            query = self.request.GET.urlencode()
            return redirect(f"{reverse('admin:sales')}?{query}")
        payments, _ = self.chosen(form)
        columns = [
            ("Paid at", lambda p: p.paid_at),
            ("Invoice", lambda p: p.invoice.number if hasattr(p, "invoice") else ""),
            ("Kind", lambda p: p.get_purpose_display()),
            ("Item", lambda p: p.item or ""),
            ("Method", lambda p: p.get_method_display()),
            ("Amount", lambda p: p.amount),
            ("GST in amount", lambda p: p.gst_amount),
            ("Paid back so far", lambda p: p.refunded_amount),
            ("Status", lambda p: p.get_status_display()),
            ("Member code", lambda p: p.member.member_code if p.member else ""),
            ("Member", lambda p: p.member.user if p.member else ""),
            ("Branch", lambda p: p.branch or ""),
        ]
        params = {
            name: str(value) for name, value in form.cleaned_data.items() if value
        }
        return services.sales_table(payments), columns, params


# Search

# The tables a search looks through, the most wanted ones first.
SEARCHED = (
    "accounts.User",
    "members.MemberProfile",
    "billing.Payment",
    "billing.Invoice",
    "store.Order",
    "billing.Subscription",
    "enquiries.Enquiry",
    "core.ContactMessage",
    "trainers.TrainerProfile",
    "store.Product",
    "billing.MembershipPlan",
    "billing.Coupon",
    "core.Branch",
    "classes.ClassType",
    "programs.Program",
    "exercises.Exercise",
    "nutrition.Recipe",
    "blog.Article",
    "core.FAQ",
)


class SearchView(PanelMixin, TemplateView):
    template_name = "custom_admin/search.html"
    title = "Search"

    def get_context_data(self, **kwargs):
        words = self.request.GET.get("q", "").strip()[:100]
        context = super().get_context_data(search_text=words, **kwargs)
        if words:
            context["pages"] = [
                item
                for group in context["panel_menu"]
                for item in group["items"]
                if words.lower() in item["name"].lower()
            ][:12]
            context["found"] = self.found(words)
        return context

    def found(self, words: str) -> list[dict]:
        tables = {
            model._meta.label: page for model, page in self.site._registry.items()
        }
        found = []
        for label in SEARCHED:
            page = tables[label]
            if not page.has_view_permission(self.request):
                continue
            queryset, _ = page.get_search_results(
                self.request, page.get_queryset(self.request), words
            )
            hits = list(queryset.distinct()[: HITS + 1])
            if hits:
                base = f"admin:{page.opts.app_label}_{page.opts.model_name}"
                found.append(
                    {
                        "name": page.opts.verbose_name_plural,
                        "hits": [
                            (str(hit), reverse(f"{base}_change", args=[hit.pk]))
                            for hit in hits[:HITS]
                        ],
                        "has_more": len(hits) > HITS,
                        "url": reverse(f"{base}_changelist"),
                    }
                )
        return found


# Tasks and cards of the overview


class PanelAction(View):
    """A button of the panel. It changes something and shows the result."""

    site: admin.AdminSite = None
    http_method_names = ["post"]


class TaskAnswer(PanelAction):
    def answer(self, error=""):
        """Only the card for htmx, the whole overview without JavaScript."""
        if not self.request.headers.get("HX-Request"):
            if error:
                messages.error(self.request, error)
            return redirect("admin:index")
        card = {
            "key": "tasks",
            "name": "Tasks",
            **services.tasks_card(self.request.user),
        }
        card["details"] = services.CARDS["tasks"][2]
        return render(
            self.request,
            "custom_admin/cards/tasks.html",
            {"card": card, "error": error},
        )


class TaskAddView(TaskAnswer):
    def post(self, request):
        form = TaskForm(request.POST)
        if not form.is_valid():
            return self.answer("Write the task first, up to 120 letters.")
        form.instance.owner = request.user
        form.save()
        return self.answer()


class TaskChangeView(TaskAnswer):
    """Ticks a task, takes the tick away, or deletes the task."""

    def post(self, request, pk):
        task = get_object_or_404(Task, pk=pk, owner=request.user)
        if request.POST.get("action") == "delete":
            task.delete()
        else:
            task.is_done = not task.is_done
            task.save()
        return self.answer()


class CardView(PanelAction):
    """Takes a card away from the overview, or puts it back."""

    def post(self, request):
        key = request.POST.get("card", "")
        if key not in services.CARDS:
            raise Http404("There is no such card.")
        services.show_card(request.user, key, request.POST.get("show") == "1")
        return redirect(f"{reverse('admin:index')}#card-{key}")


class SampleDataView(PanelAction):
    """Counts the sales of the sample accounts too, or leaves them out again."""

    def post(self, request):
        request.session[SHOW_SAMPLES] = request.POST.get("show") == "1"
        return redirect(safe_next(request) or "admin:index")
