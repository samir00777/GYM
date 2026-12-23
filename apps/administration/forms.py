from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from apps.core.models import Branch
from apps.core.utils import check_year

from .models import Announcement, AuditLog, MaintenanceTicket, StaffShift
from .services import reportable_assets

DATETIME_FORMAT = "%Y-%m-%dT%H:%M"
MAX_REPORT_DAYS = 731


def date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def datetime_input():
    return forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DATETIME_FORMAT)


class BranchLimitedFormMixin:
    """Admins choose a branch. Other staff only ever work with their own."""

    def limit_branch(self, user):
        self.user = user
        if user.role != "ADMIN":
            del self.fields["branch"]

    def chosen_branch(self, data):
        if self.user.role == "ADMIN":
            return data.get("branch")
        return self.user.home_branch


class AnnouncementForm(BranchLimitedFormMixin, forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["title", "body", "branch", "audience", "starts_at", "ends_at"]
        labels = {
            "body": "Message",
            "audience": "Who sees it",
            "starts_at": "Show from",
            "ends_at": "Show until",
        }
        widgets = {
            "body": forms.Textarea(attrs={"rows": 5}),
            "starts_at": datetime_input(),
            "ends_at": datetime_input(),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_branch(user)
        for name in ("starts_at", "ends_at"):
            self.fields[name].validators.append(check_year)
        if "branch" in self.fields:
            self.fields["branch"].empty_label = "All branches"

    def clean(self):
        data = super().clean()
        start, end = data.get("starts_at"), data.get("ends_at")
        if start and end and end <= start:
            self.add_error("ends_at", "The end must be after the start.")
        elif end and end <= timezone.now():
            self.add_error("ends_at", "Choose an end in the future.")
        if self.user.role != "ADMIN" and self.user.home_branch is None:
            raise forms.ValidationError(
                "Your account has no branch yet. Ask an admin to set one."
            )
        self.instance.branch = self.chosen_branch(data)
        return data


class ReportFilterForm(BranchLimitedFormMixin, forms.Form):
    branch = forms.ModelChoiceField(
        Branch.objects.all(), required=False, empty_label="All branches"
    )
    date_from = forms.DateField(
        label="From", widget=date_input(), validators=[check_year]
    )
    date_to = forms.DateField(label="To", widget=date_input(), validators=[check_year])

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_branch(user)

    def clean(self):
        data = super().clean()
        start, end = data.get("date_from"), data.get("date_to")
        if start and end:
            if end < start:
                self.add_error("date_to", "The end date must not be before the start.")
            elif (end - start).days > MAX_REPORT_DAYS:
                self.add_error("date_from", "Choose a period of two years or less.")
        return data


class MaintenanceTicketForm(forms.ModelForm):
    class Meta:
        model = MaintenanceTicket
        fields = ["asset", "description"]
        labels = {"asset": "Machine", "description": "What is wrong"}
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["asset"].queryset = reportable_assets(user)
        self.fields["asset"].empty_label = "Choose a machine"

    def clean_description(self):
        text = " ".join(self.cleaned_data["description"].split())
        if len(text) < 10:
            raise forms.ValidationError(
                "Describe the problem in a few words, for example what it does or "
                "where it is broken."
            )
        return text


class StaffShiftForm(BranchLimitedFormMixin, forms.ModelForm):
    class Meta:
        model = StaffShift
        fields = ["staff", "branch", "date", "start_time", "end_time"]
        labels = {"staff": "Person"}
        help_texts = {"end_time": "A night shift is two shifts: one up to 23:59."}
        widgets = {
            "date": date_input(),
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_branch(user)
        people = get_user_model().objects.filter(is_active=True).exclude(role="MEMBER")
        if user.role != "ADMIN":
            # A manager without a branch gets nobody, not everybody without a branch.
            branch_id = user.home_branch_id or 0
            people = people.filter(
                Q(home_branch=branch_id) | Q(trainer_profile__branch=branch_id)
            ).exclude(role="ADMIN")
        self.fields["staff"].queryset = people.order_by("first_name", "email")

    def clean(self):
        data = super().clean()
        branch = self.chosen_branch(data)
        if branch is None and "branch" not in self.fields:
            raise forms.ValidationError(
                "Your account has no branch yet. Ask an admin to set one."
            )
        self.instance.branch = branch
        start, end = data.get("start_time"), data.get("end_time")
        if start and end and end <= start:
            self.add_error("end_time", "The end must be after the start.")
        elif start and end and data.get("staff") and data.get("date"):
            clash = (
                StaffShift.objects.filter(
                    staff=data["staff"],
                    date=data["date"],
                    start_time__lt=end,
                    end_time__gt=start,
                )
                .exclude(pk=self.instance.pk)
                .first()
            )
            if clash:
                raise forms.ValidationError(
                    f"{data['staff']} already works from {clash.start_time:%H:%M} to "
                    f"{clash.end_time:%H:%M} that day."
                )
        return data


class AuditFilterForm(forms.Form):
    q = forms.CharField(label="Person", required=False, max_length=80)
    action = forms.ChoiceField(
        choices=[("", "Any action"), *AuditLog.Action.choices], required=False
    )
    model_name = forms.ChoiceField(label="What", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = (
            AuditLog.objects.order_by("model_name")
            .values_list("model_name", flat=True)
            .distinct()
        )
        self.fields["model_name"].choices = [
            ("", "Anything"),
            *((name, name) for name in names),
        ]


def default_period() -> dict:
    today = timezone.localdate()
    return {
        "date_from": (today - timedelta(days=29)).isoformat(),
        "date_to": today.isoformat(),
    }
