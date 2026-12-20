from rest_framework import serializers

from accounts.models import Address
from payments.models import Payment

from .models import Order, Order_item


class OrderShippingAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = [
            'address_id',
            'address_type',
            'door_no',
            'street',
            'city',
            'state',
            'pincode',
        ]
        read_only_fields = fields


class OrderItemSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField(source='product.product_id', read_only=True)
    sku = serializers.CharField(source='product.sku', read_only=True)
    product_name = serializers.CharField(source='product.product_name', read_only=True)
    product_brand = serializers.CharField(source='product.product_brand', read_only=True)
    primary_image_url = serializers.CharField(source='product.primary_image_url', read_only=True)

    class Meta:
        model = Order_item
        fields = [
            'order_item_id',
            'product_id',
            'sku',
            'product_name',
            'product_brand',
            'primary_image_url',
            'quantity',
            'price',
            'subtotal',
        ]
        read_only_fields = fields


class OrderPaymentSummarySerializer(serializers.ModelSerializer):
    payment_method_display = serializers.CharField(
        source='get_payment_method_display',
        read_only=True,
    )
    payment_status_display = serializers.CharField(
        source='get_payment_status_display',
        read_only=True,
    )

    class Meta:
        model = Payment
        fields = [
            'payment_id',
            'payment_method',
            'payment_method_display',
            'amount',
            'payment_status',
            'payment_status_display',
            'transaction_id',
            'razorpay_order_id',
            'failure_reason',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class OrderListSerializer(serializers.ModelSerializer):
    order_status_display = serializers.CharField(
        source='get_order_status_display',
        read_only=True,
    )
    item_count = serializers.IntegerField(read_only=True)
    shipping_address = OrderShippingAddressSerializer(read_only=True)

    class Meta:
        model = Order
        fields = [
            'order_id',
            'total_amount',
            'order_status',
            'order_status_display',
            'item_count',
            'shipping_address',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class OrderDetailSerializer(serializers.ModelSerializer):
    order_status_display = serializers.CharField(
        source='get_order_status_display',
        read_only=True,
    )
    shipping_address = OrderShippingAddressSerializer(read_only=True)
    items = OrderItemSerializer(many=True, read_only=True)
    payments = OrderPaymentSummarySerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            'order_id',
            'total_amount',
            'order_status',
            'order_status_display',
            'shipping_address',
            'items',
            'payments',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class CheckoutOrderCreateSerializer(serializers.Serializer):
    address_id = serializers.IntegerField(min_value=1)
    payment_method = serializers.ChoiceField(
        choices=['COD', 'RAZORPAY'],
        default='RAZORPAY',
        required=False,
    )



class AdminOrderCustomerSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True)
    phone_number = serializers.CharField(read_only=True, allow_null=True)


class AdminOrderListSerializer(serializers.ModelSerializer):
    order_status_display = serializers.CharField(
        source='get_order_status_display',
        read_only=True,
    )
    customer = AdminOrderCustomerSerializer(source='user', read_only=True)
    shipping_city = serializers.CharField(source='shipping_address.city', read_only=True)
    payments = OrderPaymentSummarySerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            'order_id',
            'customer',
            'shipping_city',
            'total_amount',
            'order_status',
            'order_status_display',
            'payments',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class AdminOrderDetailSerializer(OrderDetailSerializer):
    customer = AdminOrderCustomerSerializer(source='user', read_only=True)

    class Meta(OrderDetailSerializer.Meta):
        fields = [
            'order_id',
            'customer',
            'total_amount',
            'order_status',
            'order_status_display',
            'shipping_address',
            'items',
            'payments',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class AdminOrderStatusUpdateSerializer(serializers.Serializer):
    order_status = serializers.ChoiceField(choices=Order.ORDER_STATUS)
