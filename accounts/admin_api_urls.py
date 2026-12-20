from django.urls import path

from . import api_views

urlpatterns = [
    path(
        'customers/',
        api_views.AdminCustomerListAPIView.as_view(),
        name='api_admin_customer_list',
    ),
    path(
        'customers/<int:user_id>/toggle-active/',
        api_views.AdminCustomerToggleActiveAPIView.as_view(),
        name='api_admin_customer_toggle_active',
    ),
]
