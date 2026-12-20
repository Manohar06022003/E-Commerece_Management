from django.urls import path

from . import api_views

urlpatterns = [
    path(
        'categories/',
        api_views.PublicCategoryListAPIView.as_view(),
        name='api_category_list',
    ),
    path(
        'categories/<int:category_id>/products/',
        api_views.PublicCategoryProductsAPIView.as_view(),
        name='api_category_products',
    ),
    path(
        'products/',
        api_views.PublicProductListAPIView.as_view(),
        name='api_product_list',
    ),
    path(
        'products/latest/',
        api_views.PublicLatestProductsAPIView.as_view(),
        name='api_product_latest',
    ),
    path(
        'products/bestsellers/',
        api_views.PublicBestsellerProductsAPIView.as_view(),
        name='api_product_bestsellers',
    ),
    path(
        'products/suggest/',
        api_views.PublicSearchSuggestAPIView.as_view(),
        name='api_product_suggest',
    ),
    path(
        'products/<int:product_id>/',
        api_views.PublicProductDetailAPIView.as_view(),
        name='api_product_detail',
    ),
]
