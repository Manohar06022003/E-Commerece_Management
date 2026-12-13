from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from ECM_app.utils import admin_required

from .forms import PaymentStatusForm
from .models import Payment
from .services import (
    get_filtered_payments,
    get_payment_summary,
    update_payment_status,
)


@admin_required
def admin_payments_view(request):
    if request.method == 'POST':
        raw_payment_id = request.POST.get('payment_id', '').strip()
        normalized_status = request.POST.get('payment_status', '').strip().upper()

        if raw_payment_id.isdigit():
            payment = get_object_or_404(Payment, payment_id=int(raw_payment_id))
            form = PaymentStatusForm(
                data={'payment_status': normalized_status},
                instance=payment,
            )
            if form.is_valid():
                updated_payment = update_payment_status(
                    payment,
                    form.cleaned_data['payment_status'],
                )
                messages.success(
                    request,
                    f'Payment #{updated_payment.payment_id} updated to {updated_payment.get_payment_status_display()}.',
                )
                return redirect('admin_payments')

    status_filter = request.GET.get('status', '').strip().upper()
    method_filter = request.GET.get('method', '').strip().upper()
    search_query = request.GET.get('q', '').strip()

    payments, status_filter, method_filter = get_filtered_payments(
        status_filter=status_filter,
        method_filter=method_filter,
        search_query=search_query,
    )
    summary = get_payment_summary()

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
