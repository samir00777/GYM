from django.urls import path

from . import views

app_name = "programs"

urlpatterns = [
    path("", views.ProgramListView.as_view(), name="list"),
    path("mine/", views.MyProgramView.as_view(), name="my_program"),
    path("wod/", views.WODView.as_view(), name="wod"),
    path("wod/<int:pk>/score/", views.WODScoreCreateView.as_view(), name="wod_score"),
    path("generator/", views.ProgramGeneratorView.as_view(), name="generator"),
    path("builder/", views.ProgramBuilderView.as_view(), name="builder"),
    path("<slug:slug>/", views.ProgramDetailView.as_view(), name="detail"),
    path("<slug:slug>/pdf/", views.ProgramPDFView.as_view(), name="pdf"),
    path("<slug:slug>/enroll/", views.EnrollView.as_view(), name="enroll"),
]
