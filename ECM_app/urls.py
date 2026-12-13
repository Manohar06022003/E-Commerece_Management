from django.urls import path

from . import views

urlpatterns = [
    path('', views.admin_dashboard_view, name='admin_dashboard'),
    path('customers/', views.admin_customers_view, name='admin_customers'),
    path('customers/<int:user_id>/toggle-active/', views.admin_customer_toggle_active_view, name='admin_customer_toggle_active'),
    path('payments/', views.admin_payments_view, name='admin_payments'),
    path('reports/', views.admin_reports_view, name='admin_reports'),
    path('reports/export-csv/', views.admin_reports_export_csv_view, name='admin_reports_export_csv'),
    path('settings/', views.admin_settings_view, name='admin_settings'),
]
