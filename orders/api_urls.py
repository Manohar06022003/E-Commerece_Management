from django.urls import path

from . import api_views

urlpatterns = [
    path('', api_views.CustomerOrderListCreateAPIView.as_view(), name='api_order_list_create'),
    path('<int:order_id>/', api_views.CustomerOrderDetailAPIView.as_view(), name='api_order_detail'),
    path(
        '<int:order_id>/cancel/',
        api_views.CustomerOrderCancelAPIView.as_view(),
        name='api_order_cancel',
    ),
]
