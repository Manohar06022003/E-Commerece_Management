from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404
import razorpay
from razorpay.errors import SignatureVerificationError

from orders.models import Order

from .models import Payment

logger = logging.getLogger(__name__)


class PaymentConfigurationError(Exception):
    """Raised when required Razorpay settings are missing."""


class PaymentGatewayError(Exception):
    """Raised when Razorpay API calls fail or return an invalid response."""


class PaymentVerificationError(ValidationError):
    """Raised when a Razorpay payment or webhook signature fails verification."""


def _clean_str(value):
    """Return a stripped string, or empty string for None / non-string inputs."""
    if not isinstance(value, str):
        return ''
    return value.strip()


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
            | Q(razorpay_order_id__icontains=cleaned_query)
            | Q(razorpay_payment_id__icontains=cleaned_query)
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


def get_razorpay_client():
    """Return an authenticated Razorpay SDK client configured from Django settings."""
    key_id = (getattr(settings, 'RAZORPAY_KEY_ID', '') or '').strip()
    key_secret = (getattr(settings, 'RAZORPAY_KEY_SECRET', '') or '').strip()
    if not key_id or not key_secret:
        raise PaymentConfigurationError('Razorpay API credentials are not configured.')
    return razorpay.Client(auth=(key_id, key_secret))


def rupees_to_paise(amount):
    """Convert an INR Decimal amount to positive integer paise without float precision loss."""
    if amount is None:
        raise ValidationError('Payment amount is missing.')
    try:
        decimal_amount = Decimal(amount)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError('Invalid payment amount.') from exc
    if decimal_amount <= Decimal('0'):
        raise ValidationError('Payment amount must be greater than zero.')
    paise = int((decimal_amount * Decimal('100')).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    if paise <= 0:
        raise ValidationError('Payment amount must be at least 1 paisa.')
    return paise


def _build_checkout_payload(payment, order, user, amount_paise, currency, key_id):
    """Build the client-safe Razorpay Checkout payload (never exposes key secret)."""
    return {
        'payment_id': payment.payment_id,
        'order_id': order.order_id,
        'razorpay_order_id': payment.razorpay_order_id,
        'key_id': key_id,
        'amount': amount_paise,
        'currency': currency,
        'prefill': {
            'name': user.get_full_name().strip() or user.username,
            'email': user.email or '',
            'contact': getattr(user, 'phone_number', '') or '',
        },
    }


def create_razorpay_order(user, order_id):
    """Create (or idempotently reuse) a Razorpay order for an owned PENDING Order.

    The payable amount is always computed server-side from ``Order.total_amount``.
    """
    currency = (getattr(settings, 'RAZORPAY_CURRENCY', 'INR') or 'INR').strip().upper()
    key_id = (getattr(settings, 'RAZORPAY_KEY_ID', '') or '').strip()

    with transaction.atomic():
        order = (
            Order.objects.select_for_update()
            .select_related('user')
            .filter(order_id=order_id, user=user)
            .first()
        )
        if order is None:
            raise Http404('Order not found.')

        if Payment.objects.filter(order=order, payment_status='SUCCESS').exists():
            raise ValidationError('This order has already been paid.')

        if order.order_status != 'PENDING':
            raise ValidationError('Only pending orders can be paid.')

        amount_paise = rupees_to_paise(order.total_amount)

        existing_pending = (
            Payment.objects.select_for_update()
            .filter(
                order=order,
                payment_method='RAZORPAY',
                payment_status='PENDING',
                razorpay_order_id__isnull=False,
                amount=order.total_amount,
            )
            .order_by('-created_at', '-payment_id')
            .first()
        )
        if existing_pending is not None:
            if not key_id:
                raise PaymentConfigurationError('Razorpay API credentials are not configured.')
            return _build_checkout_payload(
                payment=existing_pending,
                order=order,
                user=user,
                amount_paise=amount_paise,
                currency=currency,
                key_id=key_id,
            )

        client = get_razorpay_client()
        order_data = {
            'amount': amount_paise,
            'currency': currency,
            'receipt': f'order_{order.order_id}',
            'notes': {
                'order_id': str(order.order_id),
                'user_id': str(user.pk),
            },
        }
        try:
            rzp_order = client.order.create(data=order_data)
        except Exception as exc:
            logger.exception('Razorpay order creation failed for order #%s', order.order_id)
            raise PaymentGatewayError(
                'Unable to initiate payment with Razorpay. Please try again.'
            ) from exc

        razorpay_order_id = (rzp_order or {}).get('id') if isinstance(rzp_order, dict) else None
        if not razorpay_order_id:
            raise PaymentGatewayError('Invalid response received from Razorpay.')

        payment = Payment.objects.create(
            order=order,
            payment_method='RAZORPAY',
            amount=order.total_amount,
            payment_status='PENDING',
            razorpay_order_id=razorpay_order_id,
        )

        return _build_checkout_payload(
            payment=payment,
            order=order,
            user=user,
            amount_paise=amount_paise,
            currency=currency,
            key_id=key_id,
        )


def verify_razorpay_payment(user, razorpay_order_id, razorpay_payment_id, razorpay_signature):
    """Verify a Razorpay Checkout signature and atomically confirm Payment and Order.

    On ``SignatureVerificationError``, the payment's ``FAILED`` status and failure reason
    are committed cleanly before raising ``PaymentVerificationError`` so the audit state
    is not rolled back.
    """
    razorpay_order_id = _clean_str(razorpay_order_id)
    razorpay_payment_id = _clean_str(razorpay_payment_id)
    razorpay_signature = _clean_str(razorpay_signature)

    if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
        raise ValidationError('Missing required Razorpay verification fields.')

    client = get_razorpay_client()
    signature_failed = False

    with transaction.atomic():
        payment = (
            Payment.objects.select_for_update()
            .select_related('order')
            .filter(razorpay_order_id=razorpay_order_id, order__user=user)
            .first()
        )
        if payment is None:
            raise Http404('Payment record not found.')

        order = Order.objects.select_for_update().get(pk=payment.order_id)

        if payment.payment_status == 'SUCCESS':
            if payment.razorpay_payment_id == razorpay_payment_id:
                payment.order = order
                return payment
            raise ValidationError('This payment has already been completed with a different transaction.')

        if payment.payment_status == 'REFUNDED':
            raise ValidationError('Cannot verify a refunded payment.')

        if (
            Payment.objects.filter(order=order, payment_status='SUCCESS')
            .exclude(pk=payment.pk)
            .exists()
        ):
            raise ValidationError('This order has already been paid.')

        if order.order_status == 'CANCELLED':
            raise ValidationError('Cannot verify payment for a cancelled order.')

        if (
            Payment.objects.filter(
                Q(razorpay_payment_id=razorpay_payment_id) | Q(transaction_id=razorpay_payment_id)
            )
            .exclude(pk=payment.pk)
            .exists()
        ):
            raise ValidationError('This Razorpay payment ID has already been recorded.')

        try:
            client.utility.verify_payment_signature({
                'razorpay_order_id': razorpay_order_id,
                'razorpay_payment_id': razorpay_payment_id,
                'razorpay_signature': razorpay_signature,
            })
        except SignatureVerificationError:
            if payment.payment_status == 'PENDING':
                payment.payment_status = 'FAILED'
                payment.failure_reason = 'Signature verification failed.'
                payment.save(update_fields=['payment_status', 'failure_reason', 'updated_at'])
            signature_failed = True
        else:
            payment.payment_status = 'SUCCESS'
            payment.razorpay_payment_id = razorpay_payment_id
            payment.transaction_id = razorpay_payment_id
            payment.razorpay_signature = razorpay_signature
            payment.failure_reason = None
            payment.save(
                update_fields=[
                    'payment_status',
                    'razorpay_payment_id',
                    'transaction_id',
                    'razorpay_signature',
                    'failure_reason',
                    'updated_at',
                ]
            )

            if order.order_status == 'PENDING':
                order.order_status = 'CONFIRMED'
                order.save(update_fields=['order_status', 'updated_at'])

            payment.order = order

    if signature_failed:
        raise PaymentVerificationError('Payment signature verification failed.')

    return payment


def handle_razorpay_payment_failure(user, razorpay_order_id, razorpay_payment_id=None, reason=''):
    """Record a failed or cancelled Razorpay attempt without downgrading a succeeded payment."""
    razorpay_order_id = _clean_str(razorpay_order_id)
    razorpay_payment_id = _clean_str(razorpay_payment_id) or None
    cleaned_reason = _clean_str(reason)[:255] or 'Payment failed or cancelled by user.'

    if not razorpay_order_id:
        raise ValidationError('Missing Razorpay order ID.')

    with transaction.atomic():
        payment = (
            Payment.objects.select_for_update()
            .select_related('order')
            .filter(razorpay_order_id=razorpay_order_id, order__user=user)
            .first()
        )
        if payment is None:
            raise Http404('Payment record not found.')

        if payment.payment_status in ('SUCCESS', 'REFUNDED'):
            return payment

        update_fields = ['payment_status', 'failure_reason', 'updated_at']
        payment.payment_status = 'FAILED'
        payment.failure_reason = cleaned_reason

        if razorpay_payment_id and not (
            Payment.objects.filter(
                Q(razorpay_payment_id=razorpay_payment_id) | Q(transaction_id=razorpay_payment_id)
            )
            .exclude(pk=payment.pk)
            .exists()
        ):
            payment.razorpay_payment_id = razorpay_payment_id
            update_fields.append('razorpay_payment_id')
            if not payment.transaction_id:
                payment.transaction_id = razorpay_payment_id
                update_fields.append('transaction_id')

        payment.save(update_fields=update_fields)
        return payment


def handle_razorpay_webhook(raw_body, signature):
    """Verify Razorpay webhook signature and reconcile payment/order state idempotently."""
    webhook_secret = (getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '') or '').strip()
    if not webhook_secret:
        raise PaymentConfigurationError('Razorpay webhook secret is not configured.')

    signature = _clean_str(signature)
    if not signature:
        raise PaymentVerificationError('Missing Razorpay webhook signature.')

    if isinstance(raw_body, bytes):
        try:
            body_text = raw_body.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValidationError('Invalid webhook payload encoding.') from exc
    elif isinstance(raw_body, str):
        body_text = raw_body
    else:
        raise ValidationError('Invalid webhook payload.')

    try:
        razorpay.Utility(None).verify_webhook_signature(body_text, signature, webhook_secret)
    except SignatureVerificationError as exc:
        raise PaymentVerificationError('Invalid Razorpay webhook signature.') from exc

    try:
        payload = json.loads(body_text)
    except json.JSONDecodeError as exc:
        raise ValidationError('Invalid JSON payload.') from exc

    if not isinstance(payload, dict):
        raise ValidationError('Invalid webhook payload structure.')

    event = _clean_str(payload.get('event'))
    event_payload = payload.get('payload') if isinstance(payload.get('payload'), dict) else {}

    payment_wrapper = event_payload.get('payment') if isinstance(event_payload.get('payment'), dict) else {}
    payment_entity = payment_wrapper.get('entity') if isinstance(payment_wrapper.get('entity'), dict) else {}

    order_wrapper = event_payload.get('order') if isinstance(event_payload.get('order'), dict) else {}
    order_entity = order_wrapper.get('entity') if isinstance(order_wrapper.get('entity'), dict) else {}

    refund_wrapper = event_payload.get('refund') if isinstance(event_payload.get('refund'), dict) else {}
    refund_entity = refund_wrapper.get('entity') if isinstance(refund_wrapper.get('entity'), dict) else {}

    expected_currency = (getattr(settings, 'RAZORPAY_CURRENCY', 'INR') or 'INR').strip().upper()

    if event in ('payment.captured', 'order.paid'):
        razorpay_order_id = _clean_str(payment_entity.get('order_id')) or _clean_str(order_entity.get('id'))
        razorpay_payment_id = _clean_str(payment_entity.get('id')) or None
        if not razorpay_order_id:
            return {'event': event, 'status': 'ignored', 'reason': 'missing_order_id'}

        with transaction.atomic():
            payment = (
                Payment.objects.select_for_update()
                .select_related('order')
                .filter(razorpay_order_id=razorpay_order_id)
                .first()
            )
            if payment is None:
                return {'event': event, 'status': 'ignored', 'reason': 'payment_not_found'}

            order = Order.objects.select_for_update().get(pk=payment.order_id)
            expected_paise = rupees_to_paise(payment.amount)

            captured_amount = payment_entity.get('amount')
            if captured_amount is None:
                captured_amount = order_entity.get('amount_paid', order_entity.get('amount'))
            if captured_amount is not None:
                try:
                    captured_amount_int = int(captured_amount)
                except (TypeError, ValueError) as exc:
                    raise ValidationError('Invalid webhook payment amount.') from exc
                if captured_amount_int != expected_paise:
                    raise ValidationError('Webhook payment amount mismatch.')

            captured_currency = (
                _clean_str(payment_entity.get('currency')) or _clean_str(order_entity.get('currency'))
            ).upper()
            if captured_currency and captured_currency != expected_currency:
                raise ValidationError('Webhook payment currency mismatch.')

            if payment.payment_status == 'REFUNDED':
                return {'event': event, 'status': 'ignored', 'reason': 'already_refunded'}

            if payment.payment_status == 'SUCCESS':
                if order.order_status == 'PENDING':
                    order.order_status = 'CONFIRMED'
                    order.save(update_fields=['order_status', 'updated_at'])
                return {
                    'event': event,
                    'status': 'already_processed',
                    'payment_id': payment.payment_id,
                }

            if order.order_status == 'CANCELLED':
                logger.warning(
                    'Received %s webhook for cancelled order #%s (payment #%s)',
                    event,
                    order.order_id,
                    payment.payment_id,
                )
                return {'event': event, 'status': 'ignored', 'reason': 'order_cancelled'}

            update_fields = ['payment_status', 'failure_reason', 'updated_at']
            payment.payment_status = 'SUCCESS'
            payment.failure_reason = None

            if razorpay_payment_id and not (
                Payment.objects.filter(
                    Q(razorpay_payment_id=razorpay_payment_id) | Q(transaction_id=razorpay_payment_id)
                )
                .exclude(pk=payment.pk)
                .exists()
            ):
                payment.razorpay_payment_id = razorpay_payment_id
                payment.transaction_id = razorpay_payment_id
                update_fields.extend(['razorpay_payment_id', 'transaction_id'])

            payment.save(update_fields=update_fields)

            if order.order_status == 'PENDING':
                order.order_status = 'CONFIRMED'
                order.save(update_fields=['order_status', 'updated_at'])

            return {
                'event': event,
                'status': 'processed',
                'payment_id': payment.payment_id,
            }

    if event == 'payment.failed':
        razorpay_order_id = _clean_str(payment_entity.get('order_id'))
        razorpay_payment_id = _clean_str(payment_entity.get('id')) or None
        reason = (
            _clean_str(payment_entity.get('error_description'))
            or _clean_str(payment_entity.get('error_reason'))
            or 'Payment failed at gateway.'
        )[:255]

        if not razorpay_order_id:
            return {'event': event, 'status': 'ignored', 'reason': 'missing_order_id'}

        with transaction.atomic():
            payment = (
                Payment.objects.select_for_update()
                .filter(razorpay_order_id=razorpay_order_id)
                .first()
            )
            if payment is None:
                return {'event': event, 'status': 'ignored', 'reason': 'payment_not_found'}

            if payment.payment_status in ('SUCCESS', 'REFUNDED'):
                return {'event': event, 'status': 'ignored', 'reason': 'already_finalized'}

            update_fields = ['payment_status', 'failure_reason', 'updated_at']
            payment.payment_status = 'FAILED'
            payment.failure_reason = reason

            if razorpay_payment_id and not (
                Payment.objects.filter(
                    Q(razorpay_payment_id=razorpay_payment_id) | Q(transaction_id=razorpay_payment_id)
                )
                .exclude(pk=payment.pk)
                .exists()
            ):
                payment.razorpay_payment_id = razorpay_payment_id
                update_fields.append('razorpay_payment_id')
                if not payment.transaction_id:
                    payment.transaction_id = razorpay_payment_id
                    update_fields.append('transaction_id')

            payment.save(update_fields=update_fields)
            return {
                'event': event,
                'status': 'processed',
                'payment_id': payment.payment_id,
            }

    if event == 'refund.processed':
        razorpay_payment_id = (
            _clean_str(refund_entity.get('payment_id')) or _clean_str(payment_entity.get('id'))
        )
        if not razorpay_payment_id:
            return {'event': event, 'status': 'ignored', 'reason': 'missing_payment_id'}

        with transaction.atomic():
            payment = (
                Payment.objects.select_for_update()
                .filter(
                    Q(razorpay_payment_id=razorpay_payment_id)
                    | Q(transaction_id=razorpay_payment_id)
                )
                .first()
            )
            if payment is None:
                return {'event': event, 'status': 'ignored', 'reason': 'payment_not_found'}

            if payment.payment_status == 'REFUNDED':
                return {
                    'event': event,
                    'status': 'already_processed',
                    'payment_id': payment.payment_id,
                }

            if payment.payment_status != 'SUCCESS':
                return {'event': event, 'status': 'ignored', 'reason': 'payment_not_successful'}

            payment.payment_status = 'REFUNDED'
            payment.save(update_fields=['payment_status', 'updated_at'])
            return {
                'event': event,
                'status': 'processed',
                'payment_id': payment.payment_id,
            }

    return {'event': event, 'status': 'ignored'}
