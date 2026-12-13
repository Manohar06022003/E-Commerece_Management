from django.urls import path

from . import views

urlpatterns = [
    path('', views.admin_dashboard_view, name='admin_dashboard'),
    path('products/', views.admin_products_view, name='admin_products'),
    path('products/<int:product_id>/edit/', views.admin_product_edit_view, name='admin_product_edit'),
    path('products/<int:product_id>/delete/', views.admin_product_delete_view, name='admin_product_delete'),
    path('categories/', views.admin_categories_view, name='admin_categories'),
    path('categories/<int:category_id>/edit/', views.admin_category_edit_view, name='admin_category_edit'),
    path('categories/<int:category_id>/delete/', views.admin_category_delete_view, name='admin_category_delete'),
    path('orders/', views.admin_orders_view, name='admin_orders'),
    path('orders/<int:order_id>/', views.admin_order_detail_view, name='admin_order_detail'),
    path('customers/', views.admin_customers_view, name='admin_customers'),
    path('customers/<int:user_id>/toggle-active/', views.admin_customer_toggle_active_view, name='admin_customer_toggle_active'),
    path('payments/', views.admin_payments_view, name='admin_payments'),
    path('inventory/', views.admin_inventory_view, name='admin_inventory'),
    path('reports/', views.admin_reports_view, name='admin_reports'),
    path('reports/export-csv/', views.admin_reports_export_csv_view, name='admin_reports_export_csv'),
    path('settings/', views.admin_settings_view, name='admin_settings'),
]
