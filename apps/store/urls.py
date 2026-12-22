from django.urls import path

from . import views

app_name = "store"

urlpatterns = [
    path("", views.ProductListView.as_view(), name="list"),
    path("cart/", views.CartView.as_view(), name="cart"),
    path("cart/add/", views.AddToCartView.as_view(), name="add_to_cart"),
    path(
        "cart/items/<int:pk>/", views.UpdateCartItemView.as_view(), name="update_item"
    ),
    path("checkout/", views.StoreCheckoutView.as_view(), name="checkout"),
    path("orders/", views.OrderListView.as_view(), name="orders"),
    path("cafe/", views.CafePreOrderView.as_view(), name="cafe"),
    path("gift-cards/", views.GiftCardPurchaseView.as_view(), name="gift_card"),
    path("pos/", views.POSView.as_view(), name="pos"),
    path(
        "products/<slug:slug>/",
        views.ProductDetailView.as_view(),
        name="product_detail",
    ),
]
