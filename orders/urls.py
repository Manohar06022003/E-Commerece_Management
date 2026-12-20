from django.urls import path

from . import views

urlpatterns = [
    path('', views.customer_orders_view, name='customer_orders'),
    path('checkout/', views.customer_checkout_view, name='customer_checkout'),
    path('<int:order_id>/', views.customer_order_detail_view, name='customer_order_detail'),
    path(
        '<int:order_id>/cancel/',
        views.customer_order_cancel_view,
        name='customer_order_cancel',
    ),
]
