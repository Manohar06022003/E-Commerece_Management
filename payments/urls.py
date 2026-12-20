from django.urls import path

from . import views

urlpatterns = [
    path('razorpay/create/<int:order_id>/', views.razorpay_create_order_view, name='razorpay_create_order'),
    path('razorpay/verify/', views.razorpay_verify_payment_view, name='razorpay_verify_payment'),
    path('razorpay/failure/', views.razorpay_payment_failure_view, name='razorpay_payment_failure'),
    path('razorpay/webhook/', views.razorpay_webhook_view, name='razorpay_webhook'),
]
