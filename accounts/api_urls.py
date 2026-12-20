from django.urls import path

from . import api_views

urlpatterns = [
    path('auth/csrf/', api_views.CsrfTokenAPIView.as_view(), name='api_auth_csrf'),
    path('auth/signup/', api_views.SignupAPIView.as_view(), name='api_auth_signup'),
    path('auth/login/', api_views.LoginAPIView.as_view(), name='api_auth_login'),
    path('auth/logout/', api_views.LogoutAPIView.as_view(), name='api_auth_logout'),
    path('auth/me/', api_views.CustomerProfileAPIView.as_view(), name='api_auth_me'),
    path(
        'customer/dashboard/',
        api_views.CustomerDashboardAPIView.as_view(),
        name='api_customer_dashboard',
    ),
    path(
        'addresses/',
        api_views.AddressListCreateAPIView.as_view(),
        name='api_address_list_create',
    ),
    path(
        'addresses/<int:address_id>/',
        api_views.AddressDetailAPIView.as_view(),
        name='api_address_detail',
    ),
    path(
        'addresses/<int:address_id>/set-default/',
        api_views.AddressSetDefaultAPIView.as_view(),
        name='api_address_set_default',
    ),
]
