from django.urls import path

from . import views

urlpatterns = [
    path('products/', views.admin_products_view, name='admin_products'),
    path('products/<int:product_id>/edit/', views.admin_product_edit_view, name='admin_product_edit'),
    path('products/<int:product_id>/delete/', views.admin_product_delete_view, name='admin_product_delete'),
    path('categories/', views.admin_categories_view, name='admin_categories'),
    path('categories/<int:category_id>/edit/', views.admin_category_edit_view, name='admin_category_edit'),
    path('categories/<int:category_id>/delete/', views.admin_category_delete_view, name='admin_category_delete'),
    path('inventory/', views.admin_inventory_view, name='admin_inventory'),
]
