from django.urls import path

from . import views

urlpatterns = [
    path('', views.shop_home_view, name='shop_home'),
    path('categories/', views.shop_categories_view, name='shop_categories'),
    path('category/<int:category_id>/', views.shop_category_view, name='shop_category'),
    path('product/<int:product_id>/', views.shop_product_detail_view, name='shop_product_detail'),
    path('search/', views.shop_search_view, name='shop_search'),
    path('search/suggest/', views.shop_search_suggest_view, name='shop_search_suggest'),
]
