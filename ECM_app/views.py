import csv
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.db.models import Avg, Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from orders.models import Order, Order_item
from payments.models import Payment

from .forms import (
    AdminProfileForm,
    SystemSettingsForm,
)
from .services import (
    build_order_analytics_data,
    build_revenue_chart_data,
    get_dashboard_metrics,
    get_low_stock_threshold,
    get_top_selling_products,
    get_total_revenue,
)
from .utils import admin_required

User = get_user_model()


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
def admin_customers_view(request):
    customers = (
        User.objects.filter(is_staff=False, is_superuser=False)
        .annotate(
            order_count=Count('user_orders', distinct=True),
            total_spent=Sum('user_orders__total_amount'),
        )
        .prefetch_related('addresses')
        .order_by('-date_joined')
    )

    search_query = request.GET.get('q', '').strip()
    if search_query:
        customers = customers.filter(
            Q(username__icontains=search_query)
            | Q(email__icontains=search_query)
            | Q(phone_number__icontains=search_query)
        )

    context = {
        'active_menu': 'customers',
        'page_title': 'Customers',
        'page_subtitle': 'Manage registered customers, contact details, and order history.',
        'customers': customers,
        'search_query': search_query,
    }
    return render(request, 'admin/customers.html', context)


@admin_required
@require_POST
def admin_customer_toggle_active_view(request, user_id):
    customer = get_object_or_404(User, user_id=user_id, is_staff=False, is_superuser=False)
    customer.is_active = not customer.is_active
    customer.save(update_fields=['is_active'])
    state = 'activated' if customer.is_active else 'deactivated'
    messages.success(request, f'Customer "{customer.username}" has been {state}.')
    return redirect('admin_customers')


@admin_required
def admin_payments_view(request):
    if request.method == 'POST':
        payment_id = request.POST.get('payment_id')
        new_status = request.POST.get('payment_status', '').upper()
        valid_payment_statuses = {code for code, _ in Payment.PAYMENT_STATUS}
        if payment_id and new_status in valid_payment_statuses:
            payment = get_object_or_404(Payment, payment_id=payment_id)
            payment.payment_status = new_status
            payment.save(update_fields=['payment_status', 'updated_at'])
            messages.success(
                request,
                f'Payment #{payment.payment_id} updated to {payment.get_payment_status_display()}.',
            )
            return redirect('admin_payments')

    payments = Payment.objects.select_related('order', 'order__user').order_by('-created_at', '-payment_id')

    status_filter = request.GET.get('status', '').strip().upper()
    method_filter = request.GET.get('method', '').strip().upper()
    search_query = request.GET.get('q', '').strip()

    if status_filter in {code for code, _ in Payment.PAYMENT_STATUS}:
        payments = payments.filter(payment_status=status_filter)
    else:
        status_filter = ''

    if method_filter in {code for code, _ in Payment.PAYMENT_METHODS}:
        payments = payments.filter(payment_method=method_filter)
    else:
        method_filter = ''

    if search_query:
        clean_id = search_query.lstrip('#')
        query_filter = (
            Q(transaction_id__icontains=search_query)
            | Q(order__user__username__icontains=search_query)
            | Q(order__user__email__icontains=search_query)
        )
        if clean_id.isdigit():
            query_filter |= Q(order__order_id=int(clean_id)) | Q(payment_id=int(clean_id))
        payments = payments.filter(query_filter)

    summary = Payment.objects.aggregate(
        total_success=Sum('amount', filter=Q(payment_status='SUCCESS')),
        total_pending=Sum('amount', filter=Q(payment_status='PENDING')),
        success_count=Count('payment_id', filter=Q(payment_status='SUCCESS')),
        failed_count=Count('payment_id', filter=Q(payment_status='FAILED')),
    )

    context = {
        'active_menu': 'payments',
        'page_title': 'Payments',
        'page_subtitle': 'Track customer payment transactions, methods, and settlement statuses.',
        'payments': payments,
        'payment_statuses': Payment.PAYMENT_STATUS,
        'payment_methods': Payment.PAYMENT_METHODS,
        'status_filter': status_filter,
        'method_filter': method_filter,
        'search_query': search_query,
        'summary': summary,
    }
    return render(request, 'admin/payments.html', context)


@admin_required
def admin_reports_view(request):
    total_revenue = get_total_revenue()
    total_orders = Order.objects.count()
    avg_order_value = (
        Order.objects.exclude(order_status='CANCELLED').aggregate(avg=Avg('total_amount'))['avg']
        or Decimal('0.00')
    )

    category_sales = (
        Order_item.objects.exclude(Order__order_status='CANCELLED')
        .values('product__product_category__category_name')
        .annotate(
            units_sold=Sum('quantity'),
            revenue=Sum('subtotal'),
            order_count=Count('Order', distinct=True),
        )
        .order_by('-revenue')
    )

    payment_breakdown = (
        Payment.objects.filter(payment_status='SUCCESS')
        .values('payment_method')
        .annotate(
            tx_count=Count('payment_id'),
            total_amount=Sum('amount'),
        )
        .order_by('-total_amount')
    )

    order_analytics = build_order_analytics_data()
    top_products = get_top_selling_products(limit=10)

    context = {
        'active_menu': 'reports',
        'page_title': 'Business Reports',
        'page_subtitle': 'Sales, category performance, order fulfillment, and payment breakdowns.',
        'total_revenue': total_revenue,
        'total_orders': total_orders,
        'avg_order_value': avg_order_value,
        'category_sales': category_sales,
        'payment_breakdown': payment_breakdown,
        'order_analytics': order_analytics,
        'top_products': top_products,
    }
    return render(request, 'admin/reports.html', context)


@admin_required
def admin_reports_export_csv_view(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="ecm_orders_report.csv"'

    writer = csv.writer(response)
    writer.writerow(['Order ID', 'Customer', 'Email', 'Amount', 'Status', 'City', 'Created At'])

    orders = Order.objects.select_related('user', 'shipping_address').order_by('-created_at')
    for order in orders:
        writer.writerow([
            order.order_id,
            order.user.username,
            order.user.email,
            f'{order.total_amount:.2f}',
            order.get_order_status_display(),
            order.shipping_address.city,
            order.created_at.strftime('%Y-%m-%d %H:%M'),
        ])

    return response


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
