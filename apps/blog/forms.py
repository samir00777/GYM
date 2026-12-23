"""Articles and newsletter: forms."""

from django import forms
from django.core.exceptions import ValidationError

from apps.core.forms import ListField
from apps.core.utils import validate_image

from .models import Article, ArticleComment


class ArticleForm(forms.ModelForm):
    class Meta:
        model = Article
        fields = ["title", "category", "tags", "cover", "excerpt", "body"]
        field_classes = {"tags": ListField}
        widgets = {
            "tags": forms.CheckboxSelectMultiple,
            "excerpt": forms.Textarea(attrs={"rows": 2}),
            "body": forms.Textarea(attrs={"rows": 18}),
            "cover": forms.FileInput(
                attrs={"accept": "image/jpeg,image/png,image/webp"}
            ),
        }
        labels = {"excerpt": "Summary", "body": "Article", "cover": "Cover picture"}
        help_texts = {
            "excerpt": "Shown in the list. Up to 250 characters.",
            "body": "Plain text. Leave an empty line between paragraphs.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].empty_label = "Choose a category"

    def clean_title(self):
        title = " ".join(self.cleaned_data["title"].split())
        if len(title) < 8:
            raise ValidationError("Write a title of at least 8 characters.")
        same = Article.objects.filter(title__iexact=title).exclude(pk=self.instance.pk)
        if same.exists():
            raise ValidationError("There is already an article with this title.")
        return title

    def clean_cover(self):
        cover = self.cleaned_data.get("cover")
        return (
            validate_image(cover) if cover and "cover" in self.changed_data else cover
        )

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if len(body.split()) < 100:
            raise ValidationError("An article needs at least 100 words.")
        return body


class ArticleCommentForm(forms.ModelForm):
    class Meta:
        model = ArticleComment
        fields = ["text"]
        labels = {"text": "Your comment"}
        help_texts = {"text": "We check comments before they appear."}
        widgets = {"text": forms.Textarea(attrs={"rows": 3})}

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if len(text) < 3:
            raise ValidationError("Write a few words.")
        if "http://" in text.lower() or "https://" in text.lower():
            raise ValidationError("Please leave links out of comments.")
        return text


class NewsletterForm(forms.Form):
    email = forms.EmailField(
        label="Email address",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    def clean_email(self):
        return self.cleaned_data["email"].lower()
