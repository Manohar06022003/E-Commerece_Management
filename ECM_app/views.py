import csv
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.db.models import Avg, Count, Sum
from django.http import HttpResponse
from django.shortcuts import redirect, render

from orders.models import Order, Order_item
from payments.models import Payment

from .forms import (
    AdminProfileForm,
    SystemSettingsForm,
)
from .services import (
    build_order_analytics_data,
    build_orders_csv_response,
    build_revenue_chart_data,
    get_business_reports_data,
    get_dashboard_metrics,
    get_low_stock_threshold,
    get_top_selling_products,
    get_total_revenue,
)
from .utils import admin_required


@admin_required
def admin_dashboard_view(request):
    low_stock_threshold = get_low_stock_threshold(request)
    metrics = get_dashboard_metrics(low_stock_threshold=low_stock_threshold)
    revenue_chart_data = build_revenue_chart_data()
    order_analytics_data = build_order_analytics_data()
    recent_orders = (
        Order.objects.select_related('user', 'shipping_address')
        .order_by('-created_at', '-order_id')[:6]
    )
    top_products = get_top_selling_products(limit=5)

    context = {
        'active_menu': 'dashboard',
        'page_title': 'Admin Dashboard',
        'page_subtitle': 'Overview of store revenue, orders, inventory, and top-performing products.',
        'low_stock_threshold': low_stock_threshold,
        'metrics': metrics,
        'revenue_chart_data': revenue_chart_data,
        'order_analytics_data': order_analytics_data,
        'recent_orders': recent_orders,
        'top_products': top_products,
    }
    return render(request, 'admin_dashboard.html', context)


@admin_required
def admin_reports_view(request):
    report_data = get_business_reports_data()

    context = {
        'active_menu': 'reports',
        'page_title': 'Business Reports',
        'page_subtitle': 'Sales, category performance, order fulfillment, and payment breakdowns.',
        **report_data,
    }
    return render(request, 'admin/reports.html', context)


@admin_required
def admin_reports_export_csv_view(request):
    return build_orders_csv_response()


@admin_required
def admin_settings_view(request):
    low_stock_threshold = get_low_stock_threshold(request)
    profile_form = AdminProfileForm(instance=request.user)
    password_form = PasswordChangeForm(user=request.user)
    system_form = SystemSettingsForm(initial={'low_stock_threshold': low_stock_threshold})

    for field in password_form.fields.values():
        field.widget.attrs['class'] = 'form-control'

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'profile':
            profile_form = AdminProfileForm(request.POST, instance=request.user)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, 'Admin profile updated successfully.')
                return redirect('admin_settings')
        elif action == 'password':
            password_form = PasswordChangeForm(user=request.user, data=request.POST)
            for field in password_form.fields.values():
                field.widget.attrs['class'] = 'form-control'
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, 'Password changed successfully.')
                return redirect('admin_settings')
        elif action == 'system':
            system_form = SystemSettingsForm(request.POST)
            if system_form.is_valid():
                request.session['low_stock_threshold'] = system_form.cleaned_data['low_stock_threshold']
                messages.success(request, 'System dashboard preferences saved.')
                return redirect('admin_settings')

    context = {
        'active_menu': 'settings',
        'page_title': 'Settings',
        'page_subtitle': 'Manage administrator account details, security, and inventory thresholds.',
        'profile_form': profile_form,
        'password_form': password_form,
        'system_form': system_form,
    }
    return render(request, 'admin/settings.html', context)
