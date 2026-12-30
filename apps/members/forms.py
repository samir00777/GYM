"""Member profile and dashboard: forms."""

from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.accounts.forms import check_birthday
from apps.core.legal import Purpose, has_consent
from apps.core.models import Branch
from apps.core.utils import clean_indian_phone

from .models import (
    FitnessGoal,
    GuardianConsent,
    HealthDeclaration,
    MemberNote,
    MemberProfile,
)
from .services import ENDING_SOON_DAYS

SCREENING_QUESTIONS = {
    "heart": "Has a doctor told you that you have a heart condition or high blood pressure?",
    "chest_pain": "Do you get chest pain, at rest or when you are active?",
    "dizziness": "Have you fainted or lost your balance from dizziness in the last 12 months?",
    "condition": "Do you have another long-term condition, such as diabetes, asthma or epilepsy?",
    "medicine": "Do you take prescribed medicine for a long-term condition?",
    "joints": "Do you have a bone, joint or muscle problem that exercise could make worse?",
    "pregnancy": "Are you pregnant, or did you give birth in the last 6 months?",
    "supervision": "Has a doctor told you to exercise only under medical supervision?",
}
WAIVER_VERSION = "2026-1"
# Only when somebody deleted the statement under Legal documents.
WAIVER_TEXT = (
    "My answers are true and complete. I will tell the gym when my health changes. "
    "I understand that exercise carries a risk of injury, that I should stop and ask for "
    "help if I feel unwell, and that I must follow the instructions of the staff and "
    "the safety signs."
)

# Unit of each goal type; other goals name their own.
GOAL_UNITS = {"WEIGHT": "kg", "BODY_FAT": "%", "LIFT": "kg", "VISITS": "visits"}


class MemberProfileForm(forms.ModelForm):
    date_of_birth = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="Used for calorie targets and heart-rate zones.",
    )
    gender = forms.ChoiceField(
        required=False,
        choices=[("", "Prefer not to say"), *get_user_model().Gender.choices],
        help_text="Used for calorie targets, strength levels and women-only classes.",
    )

    health_consent = forms.BooleanField(
        required=False,
        label="I agree that the gym stores my medical notes to keep me safe while I "
        "train. I can take this back at any time under My data.",
    )

    class Meta:
        model = MemberProfile
        fields = [
            "branch",
            "goal",
            "experience_level",
            "height_cm",
            "weight_kg",
            "date_of_birth",
            "gender",
            "medical_notes",
            "health_consent",
            "emergency_name",
            "emergency_phone",
            "company_name",
            "company_gstin",
        ]
        labels = {
            "branch": "Home branch",
            "goal": "Main goal",
            "height_cm": "Height (cm)",
            "weight_kg": "Weight (kg)",
            "emergency_name": "Emergency contact",
            "emergency_phone": "Emergency contact's phone",
            "company_name": "Company for the invoice",
            "company_gstin": "GSTIN of the company",
        }
        help_texts = {
            "weight_kg": "A new weight is added to your progress chart for today.",
            "medical_notes": "Injuries, conditions or allergies. Your branch manager can read this.",
            "company_name": "Only when your company pays for you.",
        }
        widgets = {
            "height_cm": forms.NumberInput(attrs={"inputmode": "decimal"}),
            "weight_kg": forms.NumberInput(attrs={"inputmode": "decimal"}),
            "medical_notes": forms.Textarea(attrs={"rows": 3}),
            "emergency_phone": forms.TextInput(
                attrs={"type": "tel", "autocomplete": "off"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].empty_label = "Choose a branch"
        self.fields["date_of_birth"].initial = self.instance.user.date_of_birth
        self.fields["gender"].initial = self.instance.user.gender
        if has_consent(self.instance.user, Purpose.HEALTH):
            del self.fields["health_consent"]

    def clean_height_cm(self):
        height = self.cleaned_data["height_cm"]
        if height is not None and not 100 <= height <= 250:
            raise ValidationError("Enter a height between 100 and 250 cm.")
        return height

    def clean_weight_kg(self):
        weight = self.cleaned_data["weight_kg"]
        if weight is not None and not 25 <= weight <= 350:
            raise ValidationError("Enter a weight between 25 and 350 kg.")
        return weight

    def clean_date_of_birth(self):
        return check_birthday(self.cleaned_data["date_of_birth"], self.instance.user)

    def clean(self):
        data = super().clean()
        if data.get("medical_notes") and data.get("health_consent") is False:
            self.add_error(
                "health_consent", "We may store your notes only when you agree."
            )
        return data

    def clean_emergency_phone(self):
        phone = self.cleaned_data["emergency_phone"]
        return clean_indian_phone(phone) if phone else ""

    def clean_company_gstin(self):
        gstin = "".join(self.cleaned_data["company_gstin"].split()).upper()
        if gstin and not self.cleaned_data.get("company_name"):
            raise ValidationError("Enter the name of the company too.")
        return gstin


class FitnessGoalForm(forms.ModelForm):
    unit = forms.CharField(
        max_length=20,
        required=False,
        help_text="Only for something else, for example km or minutes.",
    )

    class Meta:
        model = FitnessGoal
        fields = ["goal_type", "start_value", "target_value", "unit", "target_date"]
        labels = {
            "goal_type": "What do you want to change?",
            "start_value": "Where you are now",
            "target_value": "Target",
            "target_date": "Reach it by",
        }
        help_texts = {
            "goal_type": "Weight, body fat and visits update by themselves from what you log.",
            "start_value": "For gym visits, enter 0.",
        }
        widgets = {
            "start_value": forms.NumberInput(attrs={"inputmode": "decimal", "min": 0}),
            "target_value": forms.NumberInput(attrs={"inputmode": "decimal", "min": 0}),
            "target_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def clean_target_date(self):
        day = self.cleaned_data["target_date"]
        if day <= timezone.localdate():
            raise ValidationError("Pick a date after today.")
        return day

    def clean(self):
        data = super().clean()
        goal_type = data.get("goal_type")
        start, target = data.get("start_value"), data.get("target_value")
        if goal_type in GOAL_UNITS:
            data["unit"] = GOAL_UNITS[goal_type]
        elif goal_type and not data.get("unit"):
            self.add_error("unit", "Say what the numbers count, for example km.")
        if start is None or target is None:
            return data
        if min(start, target) < 0:
            raise ValidationError("Use numbers of 0 or more.")
        if start == target:
            self.add_error("target_value", "The target must differ from today's value.")
        elif goal_type in ("LIFT", "VISITS") and target < start:
            self.add_error("target_value", "The target must be higher than today.")
        elif goal_type == "WEIGHT" and not 25 <= target <= 350:
            self.add_error("target_value", "Enter a weight between 25 and 350 kg.")
        elif goal_type == "BODY_FAT" and not 3 <= target <= 60:
            self.add_error("target_value", "Enter a body fat between 3 and 60%.")
        return data


class GoalProgressForm(forms.ModelForm):
    """The member types today's value of a goal the app cannot measure itself."""

    class Meta:
        model = FitnessGoal
        fields = ["current_value"]
        labels = {"current_value": "Value today"}
        widgets = {
            "current_value": forms.NumberInput(attrs={"inputmode": "decimal", "min": 0})
        }

    def clean_current_value(self):
        value = self.cleaned_data["current_value"]
        if value is None or value < 0:
            raise ValidationError("Enter a number of 0 or more.")
        return value


class HealthDeclarationForm(forms.ModelForm):
    details = forms.CharField(
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 3}),
        label="If you said yes to a question, tell us more",
    )
    consent = forms.BooleanField(
        label="I agree that the gym stores these health answers to keep me safe while I train.",
        help_text="You can take this back at any time under My data. Then the answers are deleted.",
        error_messages={
            "required": "We can only keep your declaration if you agree to store it."
        },
    )

    class Meta:
        model = HealthDeclaration
        fields = ["waiver_accepted", "signed_name"]
        labels = {
            "waiver_accepted": "I have read and accept the statement above.",
            "signed_name": "Type your full name to sign",
        }
        widgets = {"signed_name": forms.TextInput(attrs={"autocomplete": "name"})}

    def __init__(self, *args, user=None, waiver_version=WAIVER_VERSION, **kwargs):
        super().__init__(*args, **kwargs)
        self.user, self.waiver_version = user, waiver_version
        for key, question in SCREENING_QUESTIONS.items():
            self.fields[key] = forms.ChoiceField(
                label=question,
                choices=[("no", "No"), ("yes", "Yes")],
                widget=forms.RadioSelect,
                error_messages={"required": "Answer yes or no."},
            )
        self.order_fields([*SCREENING_QUESTIONS, "details"])

    def question_fields(self):
        """The bound question fields and the details box, for the template."""
        return [self[name] for name in (*SCREENING_QUESTIONS, "details")]

    def signature_fields(self):
        return [self[name] for name in ("waiver_accepted", "consent", "signed_name")]

    def clean(self):
        data = super().clean()
        if not data.get("waiver_accepted"):
            self.add_error("waiver_accepted", "Accept the statement to continue.")
        typed = " ".join(data.get("signed_name", "").split())
        name = self.user.get_full_name() if self.user else ""
        if typed and name and typed.casefold() != " ".join(name.split()).casefold():
            self.add_error(
                "signed_name", f"Sign with the name on your account: {name}."
            )
        data["signed_name"] = typed
        answers = {key: data.get(key) for key in SCREENING_QUESTIONS}
        self.instance.has_risk = "yes" in answers.values()
        self.instance.answers = {
            **answers,
            "details": data.get("details", ""),
            "consent_to_store": bool(data.get("consent")),
            "waiver_version": self.waiver_version,
        }
        return data


class MemberNoteForm(forms.ModelForm):
    class Meta:
        model = MemberNote
        fields = ["note"]
        labels = {"note": "New note"}
        help_texts = {"note": "Only staff can read notes."}
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def clean_note(self):
        note = self.cleaned_data["note"].strip()
        if len(note) < 3:
            raise ValidationError("Write at least a few words.")
        return note


class MemberFilterForm(forms.Form):
    """Search and filters of the staff member list."""

    q = forms.CharField(
        required=False,
        label="Search",
        widget=forms.TextInput(
            attrs={"type": "search", "placeholder": "Name, phone, email or code"}
        ),
    )
    membership = forms.ChoiceField(
        required=False,
        choices=[
            ("", "Any"),
            ("active", "Active"),
            ("ending", "Ends within 14 days"),
            ("none", "No membership"),
        ],
    )
    goal = forms.ChoiceField(
        required=False, choices=[("", "Any"), *MemberProfile.Goal.choices]
    )
    health = forms.ChoiceField(
        required=False,
        choices=[
            ("", "Any"),
            ("clearance", "Needs doctor clearance"),
            ("missing", "No declaration"),
        ],
    )
    branch = forms.ModelChoiceField(
        Branch.objects.all(), required=False, empty_label="All branches"
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if user.role != "ADMIN":
            del self.fields["branch"]

    def filter_queryset(self, queryset):
        """Apply the filters to members that carry the staff columns."""
        if not self.is_valid():
            return queryset
        data = self.cleaned_data
        for word in data["q"].split():
            queryset = queryset.filter(
                Q(user__first_name__icontains=word)
                | Q(user__last_name__icontains=word)
                | Q(user__email__icontains=word)
                | Q(user__phone__icontains=word)
                | Q(member_code__icontains=word)
            )
        soon = timezone.localdate() + timedelta(days=ENDING_SOON_DAYS)
        rules = {
            "active": Q(membership_end__isnull=False),
            "ending": Q(membership_end__lte=soon),
            "none": Q(membership_end__isnull=True),
            "clearance": Q(needs_clearance=True),
            "missing": Q(needs_clearance__isnull=True),
        }
        for name in ("membership", "health"):
            if data[name]:
                queryset = queryset.filter(rules[data[name]])
        if data["goal"]:
            queryset = queryset.filter(goal=data["goal"])
        if data.get("branch"):
            queryset = queryset.filter(branch=data["branch"])
        return queryset


class DeleteAccountForm(forms.Form):
    password = forms.CharField(
        label="Your password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    confirm = forms.BooleanField(
        label="I understand that my data cannot be brought back.",
        error_messages={"required": "Tick the box to go on."},
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if not user.has_usable_password():  # Joined with Google.
            self.fields["password"] = forms.EmailField(
                label="Type your email address",
                widget=forms.EmailInput(attrs={"autocomplete": "off"}),
            )

    def clean_password(self):
        given = self.cleaned_data["password"]
        if not self.user.has_usable_password():
            if given.lower() != self.user.email.lower():
                raise ValidationError("That is not your email address. Try again.")
        elif not self.user.check_password(given):
            raise ValidationError("That is not your password. Try again.")
        return given


class GuardianConsentForm(forms.ModelForm):
    """Filled in by the parent, on the phone of the child."""

    field_order = ["name", "relation", "phone", "agree", "signed_name"]

    agree = forms.BooleanField(
        label="I am the parent or legal guardian. I agree that my child trains at the "
        "gym and that the gym keeps the data described in the privacy notice."
    )

    class Meta:
        model = GuardianConsent
        fields = ["name", "relation", "phone", "signed_name"]
        labels = {
            "name": "Full name of the parent",
            "relation": "You are the",
            "phone": "Mobile number of the parent",
            "signed_name": "Type your full name to sign",
        }
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "off"}),
            "phone": forms.TextInput(attrs={"type": "tel", "autocomplete": "off"}),
            "signed_name": forms.TextInput(attrs={"autocomplete": "off"}),
        }

    def __init__(self, *args, member, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member

    def clean_phone(self):
        return clean_indian_phone(self.cleaned_data["phone"])

    def clean(self):
        data = super().clean()

        def plain(text):
            return " ".join((text or "").split()).casefold()

        name = plain(data.get("name"))
        if name and name == plain(self.member.user.get_full_name()):
            self.add_error("name", "This is your own name. Ask your parent.")
        if data.get("signed_name") and plain(data["signed_name"]) != name:
            self.add_error("signed_name", "Sign with the name of the parent above.")
        return data
