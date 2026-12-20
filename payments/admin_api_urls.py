from django.urls import path

from . import api_views

urlpatterns = [
    path('payments/', api_views.AdminPaymentListAPIView.as_view(), name='api_admin_payment_list'),
    path(
        'payments/<int:payment_id>/',
        api_views.AdminPaymentDetailAPIView.as_view(),
        name='api_admin_payment_detail',
    ),
]
