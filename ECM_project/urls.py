"""
URL configuration for ECM_project project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from api.permissions import IsAdminUserOnly

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('accounts.urls')),
    path('shop/', include('products.urls')),
    path('cart/', include('cart.urls')),
    path('orders/', include('orders.urls')),
    path('payments/', include('payments.urls')),
    path('admin-dashboard/', include('ECM_app.urls')),
    path('admin-dashboard/', include('products.admin_urls')),
    path('admin-dashboard/', include('orders.admin_urls')),
    path('admin-dashboard/', include('payments.admin_urls')),
    path('admin-dashboard/', include('accounts.admin_urls')),
    path('api/v1/', include('api.urls')),
    path(
        'api/schema/',
        SpectacularAPIView.as_view(permission_classes=[IsAdminUserOnly]),
        name='api_schema',
    ),
    path(
        'api/docs/',
        SpectacularSwaggerView.as_view(
            url_name='api_schema',
            permission_classes=[IsAdminUserOnly],
        ),
        name='api_docs',
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
