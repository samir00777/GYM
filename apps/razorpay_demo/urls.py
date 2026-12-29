from django.urls import path

from . import views

app_name = "razorpay_demo"

urlpatterns = [
    path("pay/", views.StartPaymentView.as_view(), name="start"),
    path("pay/<slug:payment_id>/", views.FinishPaymentView.as_view(), name="finish"),
]
