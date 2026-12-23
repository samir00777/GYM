from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("", views.PlanListView.as_view(), name="plans"),
    path("checkout/", views.CheckoutView.as_view(), name="checkout"),
    path("payment/callback/", views.PaymentCallbackView.as_view(), name="callback"),
    path(
        "payment/<int:pk>/success/", views.PaymentSuccessView.as_view(), name="success"
    ),
    path(
        "payment/<int:pk>/status/",
        views.PaymentStatusView.as_view(),
        name="payment_status",
    ),
    path(
        "payment/<int:pk>/refund/",
        views.RefundRequestView.as_view(),
        name="refund_request",
    ),
    path("refunds/", views.RefundListView.as_view(), name="refunds"),
    path(
        "refunds/<int:pk>/decide/",
        views.RefundDecisionView.as_view(),
        name="refund_decide",
    ),
    path(
        "credit-notes/<int:pk>/",
        views.CreditNoteDownloadView.as_view(),
        name="credit_note",
    ),
    path("payments/check/", views.PaymentCheckView.as_view(), name="payment_checks"),
    path("webhook/<slug:gateway>/", views.PaymentWebhookView.as_view(), name="webhook"),
    path("membership/", views.MySubscriptionView.as_view(), name="subscription"),
    path("membership/freeze/", views.FreezeMembershipView.as_view(), name="freeze"),
    path(
        "membership/transfer/", views.TransferMembershipView.as_view(), name="transfer"
    ),
    path("membership/cancel/", views.CancelMembershipView.as_view(), name="cancel"),
    path("invoices/<int:pk>/", views.InvoiceDownloadView.as_view(), name="invoice"),
]
