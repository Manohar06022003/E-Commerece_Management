from django.db.models import Q

from .models import Order


def get_filtered_orders(status_filter='', search_query=''):
    """Return orders filtered by status and search query, returning (queryset, normalized_status)."""
    orders = (
        Order.objects.select_related('user', 'shipping_address')
        .prefetch_related('payments')
        .order_by('-created_at', '-order_id')
    )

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

    return orders, status_filter


def get_order_detail_context_data(order):
    """Return line items and payment transactions associated with an order."""
    items = order.items.select_related('product', 'product__product_category').all()
    payments = order.payments.order_by('-created_at')
    return items, payments
