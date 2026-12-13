import csv
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.db.models import Avg, Count, ProtectedError, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from orders.models import Order, Order_item
from payments.models import Payment
from products.models import Category, Product

from .forms import (
    AdminProfileForm,
    CategoryForm,
    OrderStatusForm,
    ProductForm,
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

User = get_user_model()


def admin_required(view_func):
    """Restrict access to authenticated staff or superuser accounts."""

    @wraps(view_func)
    @login_required(login_url='login_views')
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, 'Administrator access is required to view that page.')
            return redirect('dashboard')
        return view_func(request, *args, **kwargs)

    return _wrapped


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
def admin_products_view(request):
    low_stock_threshold = get_low_stock_threshold(request)
    if request.method == 'POST':
        form = ProductForm(request.POST)
        if form.is_valid():
            product = form.save()
            messages.success(request, f'Product "{product.product_name}" added successfully.')
            return redirect('admin_products')
        messages.error(request, 'Please correct the errors below to add the product.')
    else:
        form = ProductForm()

    products = Product.objects.select_related('product_category').order_by('-product_updated_at', '-product_id')

    search_query = request.GET.get('q', '').strip()
    category_id = request.GET.get('category', '').strip()
    stock_filter = request.GET.get('stock', '').strip()

    if search_query:
        products = products.filter(
            Q(product_name__icontains=search_query)
            | Q(product_brand__icontains=search_query)
            | Q(product_category__category_name__icontains=search_query)
        )
    if category_id.isdigit():
        products = products.filter(product_category_id=int(category_id))
    if stock_filter == 'low':
        products = products.filter(product_stock__gt=0, product_stock__lte=low_stock_threshold)
    elif stock_filter == 'out':
        products = products.filter(product_stock=0)
    elif stock_filter == 'in':
        products = products.filter(product_stock__gt=low_stock_threshold)

    context = {
        'active_menu': 'products',
        'page_title': 'Products',
        'page_subtitle': 'Add, edit, filter, and remove catalog products.',
        'products': products,
        'categories': Category.objects.order_by('category_name'),
        'form': form,
        'search_query': search_query,
        'selected_category': category_id,
        'stock_filter': stock_filter,
        'low_stock_threshold': low_stock_threshold,
    }
    return render(request, 'admin/products.html', context)


@admin_required
def admin_product_edit_view(request, product_id):
    product = get_object_or_404(Product, product_id=product_id)
    if request.method == 'POST':
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f'Product "{updated.product_name}" updated successfully.')
            return redirect('admin_products')
    else:
        form = ProductForm(instance=product)

    context = {
        'active_menu': 'products',
        'page_title': f'Edit Product: {product.product_name}',
        'page_subtitle': 'Update pricing, stock quantity, category, and product status.',
        'product': product,
        'form': form,
    }
    return render(request, 'admin/product_edit.html', context)


@admin_required
@require_POST
def admin_product_delete_view(request, product_id):
    product = get_object_or_404(Product, product_id=product_id)
    name = product.product_name
    try:
        product.delete()
        messages.success(request, f'Product "{name}" was deleted.')
    except ProtectedError:
        product.is_active = False
        product.save(update_fields=['is_active', 'product_updated_at'])
        messages.warning(
            request,
            f'"{name}" is linked to existing orders or carts, so it was marked inactive instead of deleted.',
        )
    return redirect('admin_products')


@admin_required
def admin_categories_view(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            messages.success(request, f'Category "{category.category_name}" created successfully.')
            return redirect('admin_categories')
        messages.error(request, 'Please correct the errors below to create the category.')
    else:
        form = CategoryForm()

    categories = Category.objects.annotate(product_count=Count('products')).order_by('category_name')

    context = {
        'active_menu': 'categories',
        'page_title': 'Categories',
        'page_subtitle': 'Organize products into active storefront categories.',
        'categories': categories,
        'form': form,
    }
    return render(request, 'admin/categories.html', context)


@admin_required
def admin_category_edit_view(request, category_id):
    category = get_object_or_404(Category, category_id=category_id)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f'Category "{updated.category_name}" updated successfully.')
            return redirect('admin_categories')
    else:
        form = CategoryForm(instance=category)

    context = {
        'active_menu': 'categories',
        'page_title': f'Edit Category: {category.category_name}',
        'page_subtitle': 'Update category name, description, and active visibility.',
        'category': category,
        'form': form,
    }
    return render(request, 'admin/category_edit.html', context)


@admin_required
@require_POST
def admin_category_delete_view(request, category_id):
    category = get_object_or_404(Category, category_id=category_id)
    name = category.category_name
    try:
        category.delete()
        messages.success(request, f'Category "{name}" deleted.')
    except ProtectedError:
        category.is_active = False
        category.save(update_fields=['is_active'])
        messages.warning(
            request,
            f'"{name}" contains products, so it was marked inactive instead of deleted.',
        )
    return redirect('admin_categories')


@admin_required
def admin_orders_view(request):
    orders = (
        Order.objects.select_related('user', 'shipping_address')
        .prefetch_related('payments')
        .order_by('-created_at', '-order_id')
    )

    status_filter = request.GET.get('status', '').strip().upper()
    search_query = request.GET.get('q', '').strip()

    valid_statuses = {code for code, _ in Order.ORDER_STATUS}
    if status_filter in valid_statuses:
        orders = orders.filter(order_status=status_filter)
    else:
        status_filter = ''

    if search_query:
        clean_id = search_query.lstrip('#')
        query_filter = (
            Q(user__username__icontains=search_query)
            | Q(user__email__icontains=search_query)
            | Q(shipping_address__city__icontains=search_query)
        )
        if clean_id.isdigit():
            query_filter |= Q(order_id=int(clean_id))
        orders = orders.filter(query_filter)

    context = {
        'active_menu': 'orders',
        'page_title': 'Orders',
        'page_subtitle': 'View customer orders, inspect details, and update fulfillment statuses.',
        'orders': orders,
        'order_statuses': Order.ORDER_STATUS,
        'status_filter': status_filter,
        'search_query': search_query,
    }
    return render(request, 'admin/orders.html', context)


@admin_required
def admin_order_detail_view(request, order_id):
    order = get_object_or_404(
        Order.objects.select_related('user', 'shipping_address'),
        order_id=order_id,
    )

    if request.method == 'POST':
        form = OrderStatusForm(request.POST, instance=order)
        if form.is_valid():
            updated_order = form.save()
            messages.success(
                request,
                f'Order #{updated_order.order_id} status updated to {updated_order.get_order_status_display()}.',
            )
            return redirect('admin_order_detail', order_id=order.order_id)
    else:
        form = OrderStatusForm(instance=order)

    items = order.items.select_related('product', 'product__product_category').all()
    payments = order.payments.order_by('-created_at')

    context = {
        'active_menu': 'orders',
        'page_title': f'Order #{order.order_id}',
        'page_subtitle': f'Placed on {order.created_at:%b %d, %Y} by {order.user.username}',
        'order': order,
        'items': items,
        'payments': payments,
        'form': form,
    }
    return render(request, 'admin/order_detail.html', context)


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
def admin_inventory_view(request):
    low_stock_threshold = get_low_stock_threshold(request)

    if request.method == 'POST':
        product_id = request.POST.get('product_id')
        new_stock_raw = request.POST.get('product_stock')
        try:
            new_stock = int(new_stock_raw)
            if new_stock < 0:
                raise ValueError('Stock cannot be negative')
            product = get_object_or_404(Product, product_id=product_id)
            product.product_stock = new_stock
            product.save(update_fields=['product_stock', 'product_updated_at'])
            messages.success(
                request,
                f'Updated stock for "{product.product_name}" to {new_stock} units.',
            )
            return redirect('admin_inventory')
        except (TypeError, ValueError):
            messages.error(request, 'Enter a valid non-negative whole number for stock.')

    base_qs = Product.objects.select_related('product_category').order_by('product_stock', 'product_name')

    counts = {
        'out_of_stock': base_qs.filter(is_active=True, product_stock=0).count(),
        'low_stock': base_qs.filter(is_active=True, product_stock__gt=0, product_stock__lte=low_stock_threshold).count(),
        'healthy': base_qs.filter(is_active=True, product_stock__gt=low_stock_threshold).count(),
        'total_units': base_qs.filter(is_active=True).aggregate(total=Sum('product_stock'))['total'] or 0,
    }

    stock_filter = request.GET.get('status', '').strip()
    products = base_qs
    if stock_filter == 'out':
        products = products.filter(product_stock=0)
    elif stock_filter == 'low':
        products = products.filter(product_stock__gt=0, product_stock__lte=low_stock_threshold)
    elif stock_filter == 'healthy':
        products = products.filter(product_stock__gt=low_stock_threshold)

    context = {
        'active_menu': 'inventory',
        'page_title': 'Inventory',
        'page_subtitle': f'Monitor stock availability and restock items at or below {low_stock_threshold} units.',
        'products': products,
        'counts': counts,
        'stock_filter': stock_filter,
        'low_stock_threshold': low_stock_threshold,
    }
    return render(request, 'admin/inventory.html', context)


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
