from django import forms
from django.contrib.auth import get_user_model

from apps.core.models import Branch
from apps.core.utils import validate_image

from .models import BuddyRequest, Comment, Post
from .moderation import clean_words
from .services import AGE_GROUPS, METRICS, PERIODS, branch_id_of


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ["text", "image", "workout_session", "visibility"]
        labels = {
            "text": "What do you want to share",
            "image": "Photo",
            "workout_session": "Finished workout",
            "visibility": "Who can see it",
        }
        help_texts = {
            "image": "JPG, PNG or WebP, up to 5 MB.",
            "workout_session": "Shows its name, length and kilos lifted.",
        }
        widgets = {
            "text": forms.Textarea(attrs={"rows": 4}),
            "image": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user.role == "MEMBER":
            workouts = self.fields["workout_session"]
            workouts.queryset = user.member_profile.workout_sessions.filter(
                ended_at__isnull=False
            )
            workouts.empty_label = "No workout"
        else:
            del self.fields["workout_session"]

    def clean_text(self):
        return clean_words(self.cleaned_data["text"])

    def clean_image(self):
        image = self.cleaned_data.get("image")
        return validate_image(image) if image else image

    def clean(self):
        data = super().clean()
        if not self.errors and not any(
            data.get(name) for name in ("text", "image", "workout_session")
        ):
            raise forms.ValidationError("Write something, or add a photo or a workout.")
        if data.get("visibility") == "BRANCH" and not branch_id_of(self.user):
            self.add_error(
                "visibility", "You have no home branch yet. Choose all members."
            )
        return data


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["text"]
        labels = {"text": "Comment"}
        widgets = {"text": forms.TextInput()}

    def clean_text(self):
        text = clean_words(self.cleaned_data["text"])
        if not text:
            raise forms.ValidationError("Write a comment first.")
        return text


class BuddyRequestForm(forms.ModelForm):
    """The view sets from_member and to_member on the instance."""

    class Meta:
        model = BuddyRequest
        fields = ["message"]
        help_texts = {"message": "For example which days you train."}
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}

    def clean_message(self):
        return clean_words(self.cleaned_data["message"])

    def clean(self):
        data = super().clean()
        sender, receiver = self.instance.from_member, self.instance.to_member
        if sender == receiver:
            raise forms.ValidationError("You cannot ask yourself.")
        if BuddyRequest.objects.filter(from_member=sender, to_member=receiver).exists():
            raise forms.ValidationError("You already asked this member.")
        if BuddyRequest.objects.filter(from_member=receiver, to_member=sender).exists():
            raise forms.ValidationError(
                "This member already asked you. Answer the request on the buddy page."
            )
        return data


class LeaderboardFilterForm(forms.Form):
    metric = forms.ChoiceField(label="Rank by", choices=METRICS.items())
    period = forms.ChoiceField(choices=PERIODS.items())
    branch = forms.ModelChoiceField(
        Branch.objects.all(), required=False, empty_label="All branches"
    )
    gender = forms.ChoiceField(
        choices=[("", "Everyone"), *get_user_model().Gender.choices], required=False
    )
    age_group = forms.ChoiceField(
        label="Age",
        choices=[("", "Any age"), *((name, name) for name in AGE_GROUPS)],
        required=False,
    )
