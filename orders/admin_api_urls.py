from django.urls import path

from . import api_views

urlpatterns = [
    path('orders/', api_views.AdminOrderListAPIView.as_view(), name='api_admin_order_list'),
    path(
        'orders/<int:order_id>/',
        api_views.AdminOrderDetailAPIView.as_view(),
        name='api_admin_order_detail',
    ),
]
