from django.urls import path

from . import views

app_name = "tools"

urlpatterns = [
    path("", views.ToolsIndexView.as_view(), name="index"),
    path("save/", views.SaveCalculationView.as_view(), name="save"),
    path("<slug:slug>/", views.CalculatorView.as_view(), name="calculator"),
]
