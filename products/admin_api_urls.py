from django.urls import path

from . import api_views

urlpatterns = [
    path(
        'products/',
        api_views.AdminProductListCreateAPIView.as_view(),
        name='api_admin_product_list_create',
    ),
    path(
        'products/<int:product_id>/',
        api_views.AdminProductDetailAPIView.as_view(),
        name='api_admin_product_detail',
    ),
    path(
        'products/<int:product_id>/images/<int:image_id>/set-primary/',
        api_views.AdminProductImageSetPrimaryAPIView.as_view(),
        name='api_admin_product_image_set_primary',
    ),
    path(
        'products/<int:product_id>/images/<int:image_id>/',
        api_views.AdminProductImageDeleteAPIView.as_view(),
        name='api_admin_product_image_delete',
    ),
    path(
        'categories/',
        api_views.AdminCategoryListCreateAPIView.as_view(),
        name='api_admin_category_list_create',
    ),
    path(
        'categories/<int:category_id>/',
        api_views.AdminCategoryDetailAPIView.as_view(),
        name='api_admin_category_detail',
    ),
    path(
        'inventory/',
        api_views.AdminInventoryListAPIView.as_view(),
        name='api_admin_inventory_list',
    ),
    path(
        'inventory/<int:product_id>/stock/',
        api_views.AdminInventoryUpdateStockAPIView.as_view(),
        name='api_admin_inventory_update_stock',
    ),
]
