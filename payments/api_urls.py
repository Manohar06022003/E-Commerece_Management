from django.urls import path

from . import api_views

urlpatterns = [
    path(
        'razorpay/create/<int:order_id>/',
        api_views.RazorpayCreateOrderAPIView.as_view(),
        name='api_razorpay_create_order',
    ),
    path(
        'razorpay/verify/',
        api_views.RazorpayVerifyPaymentAPIView.as_view(),
        name='api_razorpay_verify_payment',
    ),
    path(
        'razorpay/failure/',
        api_views.RazorpayPaymentFailureAPIView.as_view(),
        name='api_razorpay_payment_failure',
    ),
]
