from django.urls import path

from . import views

app_name = "community"

urlpatterns = [
    path("", views.FeedView.as_view(), name="feed"),
    path("posts/new/", views.PostCreateView.as_view(), name="post_create"),
    path("posts/<int:pk>/high-five/", views.HighFiveView.as_view(), name="high_five"),
    path("posts/<int:pk>/comment/", views.CommentCreateView.as_view(), name="comment"),
    path("posts/<int:pk>/delete/", views.PostDeleteView.as_view(), name="post_delete"),
    path("challenges/", views.ChallengeListView.as_view(), name="challenges"),
    path(
        "challenges/<slug:slug>/",
        views.ChallengeDetailView.as_view(),
        name="challenge_detail",
    ),
    path(
        "challenges/<slug:slug>/join/", views.JoinChallengeView.as_view(), name="join"
    ),
    path("leaderboard/", views.LeaderboardView.as_view(), name="leaderboard"),
    path("badges/", views.BadgeListView.as_view(), name="badges"),
    path("buddies/", views.BuddyFinderView.as_view(), name="buddies"),
    path(
        "buddies/<int:pk>/request/",
        views.BuddyRequestView.as_view(),
        name="buddy_request",
    ),
]
