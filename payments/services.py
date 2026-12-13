from django.db.models import Count, Q, Sum

from .models import Payment


def get_filtered_payments(status_filter='', method_filter='', search_query=''):
    """Return payments filtered by status, method, and search query, plus normalized filter values."""
    payments = (
        Payment.objects.select_related('order', 'order__user')
        .order_by('-created_at', '-payment_id')
    )

    valid_statuses = {code for code, _ in Payment.PAYMENT_STATUS}
    normalized_status = status_filter.strip().upper()
    if normalized_status in valid_statuses:
        payments = payments.filter(payment_status=normalized_status)
    else:
        normalized_status = ''

    valid_methods = {code for code, _ in Payment.PAYMENT_METHODS}
    normalized_method = method_filter.strip().upper()
    if normalized_method in valid_methods:
        payments = payments.filter(payment_method=normalized_method)
    else:
        normalized_method = ''

    cleaned_query = search_query.strip()
    if cleaned_query:
        clean_id = cleaned_query.lstrip('#')
        query_filter = (
            Q(transaction_id__icontains=cleaned_query)
            | Q(order__user__username__icontains=cleaned_query)
            | Q(order__user__email__icontains=cleaned_query)
        )
        if clean_id.isdigit():
            query_filter |= Q(order__order_id=int(clean_id)) | Q(payment_id=int(clean_id))
        payments = payments.filter(query_filter)

    return payments, normalized_status, normalized_method


def get_payment_summary():
    """Return aggregate payment summary metrics across all payment transactions."""
    return Payment.objects.aggregate(
        total_success=Sum('amount', filter=Q(payment_status='SUCCESS')),
        total_pending=Sum('amount', filter=Q(payment_status='PENDING')),
        success_count=Count('payment_id', filter=Q(payment_status='SUCCESS')),
        failed_count=Count('payment_id', filter=Q(payment_status='FAILED')),
    )


def update_payment_status(payment, new_status):
    """Persist an updated status on a payment record."""
    payment.payment_status = new_status
    payment.save(update_fields=['payment_status', 'updated_at'])
    return payment
