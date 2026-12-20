from django.urls import path

from . import api_views

urlpatterns = [
    path('dashboard/', api_views.AdminDashboardAPIView.as_view(), name='api_admin_dashboard'),
    path('settings/', api_views.AdminSettingsAPIView.as_view(), name='api_admin_settings'),
    path('reports/', api_views.AdminReportsAPIView.as_view(), name='api_admin_reports'),
    path(
        'reports/export-csv/',
        api_views.AdminReportsExportCSVAPIView.as_view(),
        name='api_admin_reports_export_csv',
    ),
]
