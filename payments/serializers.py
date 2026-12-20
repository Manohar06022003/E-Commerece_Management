from rest_framework import serializers

from .models import Payment


class RazorpayPrefillSerializer(serializers.Serializer):
    name = serializers.CharField(read_only=True)
    email = serializers.CharField(read_only=True, allow_blank=True)
    contact = serializers.CharField(read_only=True, allow_blank=True)


class RazorpayCreateOrderResponseSerializer(serializers.Serializer):
    status = serializers.CharField(read_only=True)
    payment_id = serializers.IntegerField(read_only=True)
    order_id = serializers.IntegerField(read_only=True)
    razorpay_order_id = serializers.CharField(read_only=True)
    key_id = serializers.CharField(read_only=True)
    amount = serializers.IntegerField(read_only=True)
    currency = serializers.CharField(read_only=True)
    prefill = RazorpayPrefillSerializer(read_only=True)


class RazorpayVerifyRequestSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(max_length=100)
    razorpay_signature = serializers.CharField(max_length=255)


class RazorpayFailureRequestSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    reason = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    error_description = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        allow_null=True,
    )


class RazorpayPaymentStatusResponseSerializer(serializers.Serializer):
    status = serializers.CharField(read_only=True)
    payment_id = serializers.IntegerField(read_only=True)
    order_id = serializers.IntegerField(read_only=True)
    payment_status = serializers.CharField(read_only=True)
    order_status = serializers.CharField(read_only=True)



class AdminPaymentSerializer(serializers.Serializer):
    payment_id = serializers.IntegerField(read_only=True)
    order_id = serializers.IntegerField(read_only=True)
    customer_username = serializers.CharField(source='order.user.username', read_only=True)
    customer_email = serializers.EmailField(source='order.user.email', read_only=True)
    payment_method = serializers.CharField(read_only=True)
    payment_method_display = serializers.CharField(
        source='get_payment_method_display',
        read_only=True,
    )
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    payment_status = serializers.CharField(read_only=True)
    payment_status_display = serializers.CharField(
        source='get_payment_status_display',
        read_only=True,
    )
    transaction_id = serializers.CharField(read_only=True, allow_null=True)
    razorpay_order_id = serializers.CharField(read_only=True, allow_null=True)
    razorpay_payment_id = serializers.CharField(read_only=True, allow_null=True)
    failure_reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class AdminPaymentSummarySerializer(serializers.Serializer):
    total_success = serializers.DecimalField(
        max_digits=20,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )
    total_pending = serializers.DecimalField(
        max_digits=20,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )
    success_count = serializers.IntegerField(read_only=True)
    failed_count = serializers.IntegerField(read_only=True)


class AdminPaymentListResponseSerializer(serializers.Serializer):
    summary = AdminPaymentSummarySerializer(read_only=True)
    count = serializers.IntegerField(read_only=True)
    next = serializers.CharField(read_only=True, allow_null=True)
    previous = serializers.CharField(read_only=True, allow_null=True)
    results = AdminPaymentSerializer(many=True, read_only=True)


class AdminPaymentStatusUpdateSerializer(serializers.Serializer):
    payment_status = serializers.ChoiceField(choices=Payment.PAYMENT_STATUS)
