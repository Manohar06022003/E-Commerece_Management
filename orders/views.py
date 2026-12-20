from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.models import Address
from accounts.services import create_user_address, get_user_addresses
from cart.services import build_cart_view
from ECM_app.utils import admin_required, customer_required

from .forms import OrderStatusForm
from .models import Order
from .services import (
    cancel_customer_order,
    create_order_from_cart,
    get_customer_order_detail,
    get_customer_orders,
    get_filtered_orders,
    get_order_detail_context_data,
)


@admin_required
def admin_orders_view(request):
    status_filter = request.GET.get('status', '').strip().upper()
    search_query = request.GET.get('q', '').strip()

    orders, status_filter = get_filtered_orders(
        status_filter=status_filter,
        search_query=search_query,
    )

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

    items, payments = get_order_detail_context_data(order)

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



# ===========================
# Customer Checkout & Order Views
# ===========================

def _flash_order_validation_error(request, exc):
    if hasattr(exc, 'message_dict'):
        for field_errors in exc.message_dict.values():
            for msg in field_errors:
                messages.error(request, msg)
    else:
        for msg in exc.messages:
            messages.error(request, msg)


@customer_required
def customer_checkout_view(request):
    """Render checkout summary with address selector & COD/Razorpay payment options."""
    cart_data = build_cart_view(request.user)
    if not cart_data['lines']:
        messages.info(request, 'Your cart is empty. Add items before checking out.')
        return redirect('cart_detail')
    if not cart_data['can_checkout']:
        messages.warning(
            request,
            'Some items in your cart are unavailable or exceed stock. Please resolve them before checkout.',
        )
        return redirect('cart_detail')

    inline_addr_data = {}

    if request.method == 'POST':
        action = request.POST.get('action', '').strip()
        if action == 'add_address':
            inline_addr_data = {
                'address_type': request.POST.get('address_type', 'HOME'),
                'door_no': request.POST.get('door_no', ''),
                'street': request.POST.get('street', ''),
                'city': request.POST.get('city', ''),
                'state': request.POST.get('state', ''),
                'pincode': request.POST.get('pincode', ''),
                'is_default': request.POST.get('is_default') in ('on', 'true', '1', 'True'),
            }
            try:
                create_user_address(request.user, **inline_addr_data)
                messages.success(request, 'Shipping address added and ready for checkout.')
                return redirect('customer_checkout')
            except ValidationError as exc:
                _flash_order_validation_error(request, exc)
        else:
            address_id = request.POST.get('address_id', '').strip()
            payment_method = request.POST.get('payment_method', 'COD').strip().upper()

            if payment_method != 'COD':
                messages.error(
                    request,
                    'Online Razorpay checkout requires JavaScript enabled in your browser.',
                )
                return redirect('customer_checkout')

            try:
                order = create_order_from_cart(
                    user=request.user,
                    address_id=address_id,
                    payment_method='COD',
                )
                messages.success(
                    request,
                    f'Order #{order.order_id} placed successfully! Pay on delivery.',
                )
                return redirect('customer_order_detail', order_id=order.order_id)
            except ValidationError as exc:
                _flash_order_validation_error(request, exc)
                # Re-check cart state in case stock changed concurrently
                cart_data = build_cart_view(request.user)
                if not cart_data['can_checkout']:
                    return redirect('cart_detail')

    addresses = list(get_user_addresses(request.user))
    default_address = next((a for a in addresses if a.is_default), addresses[0] if addresses else None)

    context = {
        'page_title': 'Checkout',
        'active_nav': 'cart',
        **cart_data,
        'addresses': addresses,
        'default_address_id': default_address.address_id if default_address else None,
        'address_types': Address.ADDRESS_TYPE,
        'inline_addr_data': inline_addr_data,
    }
    return render(request, 'customer/orders/checkout.html', context)


@customer_required
@require_GET
def customer_orders_view(request):
    """Display the authenticated customer's order history with status filtering."""
    status_filter = request.GET.get('status', '').strip().upper()
    orders_qs, normalized_status = get_customer_orders(
        request.user,
        status_filter=status_filter,
    )

    paginator = Paginator(orders_qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    context = {
        'page_title': 'My Orders',
        'active_nav': 'orders',
        'orders': page_obj.object_list,
        'page_obj': page_obj,
        'order_statuses': Order.ORDER_STATUS,
        'status_filter': normalized_status,
        'total_matching': paginator.count,
    }
    return render(request, 'customer/orders/order_list.html', context)


@customer_required
@require_GET
def customer_order_detail_view(request, order_id):
    """Display full details for an owned order, with Cancel and Razorpay Retry actions."""
    order = get_customer_order_detail(request.user, order_id)
    items = list(order.items.all())
    payments = list(order.payments.all().order_by('-created_at', '-payment_id'))

    has_success_payment = any(p.payment_status == 'SUCCESS' for p in payments)
    can_cancel = order.order_status == 'PENDING' and not has_success_payment
    can_pay_online = order.order_status == 'PENDING' and not has_success_payment
    just_paid = request.GET.get('paid') == '1'

    context = {
        'page_title': f'Order #{order.order_id}',
        'active_nav': 'orders',
        'order': order,
        'items': items,
        'payments': payments,
        'has_success_payment': has_success_payment,
        'can_cancel': can_cancel,
        'can_pay_online': can_pay_online,
        'just_paid': just_paid,
    }
    return render(request, 'customer/orders/order_detail.html', context)


@customer_required
@require_POST
def customer_order_cancel_view(request, order_id):
    """Cancel an owned unpaid PENDING order and restore stock atomically."""
    try:
        cancel_customer_order(request.user, order_id)
        messages.success(
            request,
            f'Order #{order_id} has been cancelled and item stock has been restored.',
        )
    except ValidationError as exc:
        _flash_order_validation_error(request, exc)
    return redirect('customer_order_detail', order_id=order_id)
