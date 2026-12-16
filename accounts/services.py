from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum

from cart.models import Cart_item
from orders.models import Order

from .models import Address

User = get_user_model()

ACTIVE_ORDER_STATUSES = ('PENDING', 'CONFIRMED', 'PROCESSING', 'SHIPPED')


def get_filtered_customers(search_query=''):
    """Return non-staff customers annotated with order metrics and filtered by search query."""
    customers = (
        User.objects.filter(is_staff=False, is_superuser=False)
        .annotate(
            order_count=Count('user_orders', distinct=True),
            total_spent=Sum('user_orders__total_amount'),
        )
        .prefetch_related('addresses')
        .order_by('-date_joined')
    )

    cleaned_query = search_query.strip()
    if cleaned_query:
        customers = customers.filter(
            Q(username__icontains=cleaned_query)
            | Q(email__icontains=cleaned_query)
            | Q(phone_number__icontains=cleaned_query)
        )

    return customers


def toggle_customer_active_status(customer):
    """Toggle a customer's active state, persist it, and return (customer, state_label)."""
    customer.is_active = not customer.is_active
    customer.save(update_fields=['is_active'])
    state = 'activated' if customer.is_active else 'deactivated'
    return customer, state


# ===========================
# Customer / Storefront Services
# ===========================

def get_customer_dashboard_summary(user):
    """Return customer dashboard summary KPIs and recent orders preview."""
    order_stats = Order.objects.filter(user=user).aggregate(
        total_orders=Count('order_id'),
        active_orders=Count(
            'order_id',
            filter=Q(order_status__in=ACTIVE_ORDER_STATUSES),
        ),
    )
    cart_items = (
        Cart_item.objects.filter(cart__user_id=user).aggregate(
            total=Sum('quantity')
        )['total']
        or 0
    )
    saved_addresses = Address.objects.filter(user=user).count()
    recent_orders = list(
        Order.objects.filter(user=user)
        .annotate(item_count=Count('items'))
        .order_by('-created_at', '-order_id')[:3]
    )

    return {
        'total_orders': order_stats['total_orders'] or 0,
        'active_orders': order_stats['active_orders'] or 0,
        'cart_items': cart_items,
        'saved_addresses': saved_addresses,
        'recent_orders': recent_orders,
    }
