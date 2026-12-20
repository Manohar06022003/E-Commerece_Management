from django.urls import include, path

urlpatterns = [
    # Public & Customer APIs
    path('', include('accounts.api_urls')),
    path('', include('products.api_urls')),
    path('cart/', include('cart.api_urls')),
    path('orders/', include('orders.api_urls')),
    path('payments/', include('payments.api_urls')),

    # Admin Management APIs (staff / superuser only)
    path('admin/', include('ECM_app.admin_api_urls')),
    path('admin/', include('products.admin_api_urls')),
    path('admin/', include('orders.admin_api_urls')),
    path('admin/', include('payments.admin_api_urls')),
    path('admin/', include('accounts.admin_api_urls')),
]
