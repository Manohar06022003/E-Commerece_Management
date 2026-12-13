from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from ECM_app.utils import admin_required

from .forms import OrderStatusForm
from .models import Order
from .services import get_filtered_orders, get_order_detail_context_data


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
