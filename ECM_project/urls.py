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
from django.contrib import admin
from django.urls import include, path
from accounts import views as account_views

urlpatterns = [
    path('admin/', admin.site.urls),
    # path('', account_views.login_view, name='login_views'),
    # path('sign_up/', account_views.signup_view, name='signup'),
    # path('dashboard/', account_views.dashboard_view, name='dashboard'),
    path('admin-dashboard/', include('ECM_app.urls')),
    path('admin-dashboard/', include('products.admin_urls')),
    path('admin-dashboard/', include('orders.admin_urls')),
    path('admin-dashboard/', include('payments.admin_urls')),
    path('logout/', account_views.logout_view, name='logout'),
]
