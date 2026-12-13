from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum

User = get_user_model()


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
