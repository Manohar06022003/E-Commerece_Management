from django.urls import path

from . import views

urlpatterns = [
    path('customers/', views.admin_customers_view, name='admin_customers'),
    path(
        'customers/<int:user_id>/toggle-active/',
        views.admin_customer_toggle_active_view,
        name='admin_customer_toggle_active',
    ),
]
