from django.urls import path

from . import views

urlpatterns = [
    path('', views.login_view, name='login_views'),
    path('sign_up/', views.signup_view, name='signup'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('logout/', views.logout_view, name='logout'),
    path('addresses/', views.customer_addresses_view, name='customer_addresses'),
    path(
        'addresses/<int:address_id>/edit/',
        views.customer_address_edit_view,
        name='customer_address_edit',
    ),
    path(
        'addresses/<int:address_id>/delete/',
        views.customer_address_delete_view,
        name='customer_address_delete',
    ),
    path(
        'addresses/<int:address_id>/set-default/',
        views.customer_address_set_default_view,
        name='customer_address_set_default',
    ),
    path('profile/', views.customer_profile_view, name='customer_profile'),
]
