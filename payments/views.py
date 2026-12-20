import json

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ECM_app.utils import admin_required, customer_required

from .forms import PaymentStatusForm
from .models import Payment
from .services import (
    PaymentConfigurationError,
    PaymentGatewayError,
    PaymentVerificationError,
    create_razorpay_order,
    get_filtered_payments,
    get_payment_summary,
    handle_razorpay_payment_failure,
    handle_razorpay_webhook,
    update_payment_status,
    verify_razorpay_payment,
)


def _parse_request_data(request):
    """Parse JSON body when Content-Type is application/json, else return request.POST."""
    content_type = (request.content_type or '').lower()
    if content_type.startswith('application/json'):
        if not request.body:
            return {}
        try:
            data = json.loads(request.body.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError('Invalid JSON payload.') from exc
        if not isinstance(data, dict):
            raise ValueError('JSON payload must be an object.')
        return data
    return request.POST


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


@customer_required
@require_POST
def razorpay_create_order_view(request, order_id):
    """Create (or reuse) a Razorpay order for the authenticated customer's pending Order."""
    try:
        checkout_payload = create_razorpay_order(user=request.user, order_id=order_id)
    except Http404:
        return JsonResponse({'error': 'Order not found.'}, status=404)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
    except PaymentConfigurationError:
        return JsonResponse({'error': 'Payment gateway is currently unavailable.'}, status=503)
    except PaymentGatewayError:
        return JsonResponse({'error': 'Unable to initiate payment. Please try again.'}, status=502)

    return JsonResponse({'status': 'ok', **checkout_payload}, status=200)


@customer_required
@require_POST
def razorpay_verify_payment_view(request):
    """Verify Razorpay Checkout signature and confirm the customer's payment & order."""
    try:
        data = _parse_request_data(request)
    except ValueError:
        return JsonResponse({'error': 'Invalid request payload.'}, status=400)

    try:
        payment = verify_razorpay_payment(
            user=request.user,
            razorpay_order_id=data.get('razorpay_order_id'),
            razorpay_payment_id=data.get('razorpay_payment_id'),
            razorpay_signature=data.get('razorpay_signature'),
        )
    except Http404:
        return JsonResponse({'error': 'Payment record not found.'}, status=404)
    except PaymentVerificationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
    except PaymentConfigurationError:
        return JsonResponse({'error': 'Payment gateway is currently unavailable.'}, status=503)

    return JsonResponse(
        {
            'status': 'verified',
            'payment_id': payment.payment_id,
            'order_id': payment.order_id,
            'payment_status': payment.payment_status,
            'order_status': payment.order.order_status,
        },
        status=200,
    )


@customer_required
@require_POST
def razorpay_payment_failure_view(request):
    """Record a failed or cancelled Razorpay checkout attempt for the customer's order."""
    try:
        data = _parse_request_data(request)
    except ValueError:
        return JsonResponse({'error': 'Invalid request payload.'}, status=400)

    try:
        payment = handle_razorpay_payment_failure(
            user=request.user,
            razorpay_order_id=data.get('razorpay_order_id'),
            razorpay_payment_id=data.get('razorpay_payment_id'),
            reason=data.get('reason') or data.get('error_description') or '',
        )
    except Http404:
        return JsonResponse({'error': 'Payment record not found.'}, status=404)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)

    return JsonResponse(
        {
            'status': 'recorded',
            'payment_id': payment.payment_id,
            'order_id': payment.order_id,
            'payment_status': payment.payment_status,
            'order_status': payment.order.order_status,
        },
        status=200,
    )


@csrf_exempt
@require_POST
def razorpay_webhook_view(request):
    """Receive and verify server-to-server Razorpay webhook events."""
    signature = request.headers.get('X-Razorpay-Signature', '')
    try:
        result = handle_razorpay_webhook(raw_body=request.body, signature=signature)
    except PaymentVerificationError:
        return JsonResponse({'error': 'Invalid webhook signature.'}, status=400)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
    except PaymentConfigurationError:
        return JsonResponse({'error': 'Webhook handler is not configured.'}, status=503)

    return JsonResponse(result, status=200)
