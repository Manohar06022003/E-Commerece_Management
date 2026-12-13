from django.urls import path

from . import views

urlpatterns = [
    path('', views.admin_dashboard_view, name='admin_dashboard'),
    path('reports/', views.admin_reports_view, name='admin_reports'),
    path('reports/export-csv/', views.admin_reports_export_csv_view, name='admin_reports_export_csv'),
    path('settings/', views.admin_settings_view, name='admin_settings'),
]
