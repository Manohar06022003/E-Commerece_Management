from django.urls import path

from . import api_views

urlpatterns = [
    path('', api_views.CartDetailAPIView.as_view(), name='api_cart_detail'),
    path('items/', api_views.CartItemAddAPIView.as_view(), name='api_cart_add'),
    path(
        'items/<int:item_id>/',
        api_views.CartItemDetailAPIView.as_view(),
        name='api_cart_item_detail',
    ),
]
