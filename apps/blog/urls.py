from django.urls import path

from . import views

app_name = "blog"

urlpatterns = [
    path("", views.ArticleListView.as_view(), name="list"),
    path("write/", views.ArticleCreateView.as_view(), name="create"),
    path("feed/", views.LatestArticlesFeed(), name="feed"),
    path("newsletter/", views.NewsletterSignupView.as_view(), name="newsletter"),
    path(
        "newsletter/<str:token>/",
        views.NewsletterConfirmView.as_view(),
        name="newsletter_confirm",
    ),
    path("<slug:slug>/", views.ArticleDetailView.as_view(), name="detail"),
    path(
        "<slug:slug>/comment/", views.ArticleCommentCreateView.as_view(), name="comment"
    ),
]
