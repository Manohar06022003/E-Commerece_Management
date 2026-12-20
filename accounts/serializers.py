from decimal import Decimal

from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from orders.models import Order

from .models import Address

User = get_user_model()


class CsrfTokenSerializer(serializers.Serializer):
    csrf_token = serializers.CharField(read_only=True)


class MessageSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True)


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'user_id',
            'username',
            'email',
            'first_name',
            'last_name',
            'phone_number',
            'is_staff',
            'date_joined',
        ]
        read_only_fields = fields


class UserProfileUpdateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, required=False)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone_number = serializers.CharField(
        max_length=10,
        required=False,
        allow_blank=True,
        allow_null=True,
    )


class SignupSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone_number = serializers.CharField(
        max_length=10,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({'password_confirm': ['Passwords do not match.']})
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class AddressSerializer(serializers.ModelSerializer):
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
            'is_default',
            'created_at',
        ]
        read_only_fields = ['address_id', 'created_at']


class AddressWriteSerializer(serializers.Serializer):
    address_type = serializers.ChoiceField(
        choices=[code for code, _ in Address.ADDRESS_TYPE],
        default='HOME',
        required=False,
    )
    door_no = serializers.CharField(max_length=10)
    street = serializers.CharField(max_length=100)
    city = serializers.CharField(max_length=50)
    state = serializers.CharField(max_length=50)
    pincode = serializers.CharField(max_length=6)
    is_default = serializers.BooleanField(default=False, required=False)


class AddressPartialUpdateSerializer(serializers.Serializer):
    address_type = serializers.ChoiceField(
        choices=[code for code, _ in Address.ADDRESS_TYPE],
        required=False,
    )
    door_no = serializers.CharField(max_length=10, required=False)
    street = serializers.CharField(max_length=100, required=False)
    city = serializers.CharField(max_length=50, required=False)
    state = serializers.CharField(max_length=50, required=False)
    pincode = serializers.CharField(max_length=6, required=False)
    is_default = serializers.BooleanField(required=False)


class RecentOrderPreviewSerializer(serializers.ModelSerializer):
    item_count = serializers.IntegerField(read_only=True)
    order_status_display = serializers.CharField(
        source='get_order_status_display',
        read_only=True,
    )

    class Meta:
        model = Order
        fields = [
            'order_id',
            'total_amount',
            'order_status',
            'order_status_display',
            'item_count',
            'created_at',
        ]
        read_only_fields = fields


class CustomerDashboardSummarySerializer(serializers.Serializer):
    total_orders = serializers.IntegerField(read_only=True)
    active_orders = serializers.IntegerField(read_only=True)
    cart_items = serializers.IntegerField(read_only=True)
    saved_addresses = serializers.IntegerField(read_only=True)
    recent_orders = RecentOrderPreviewSerializer(many=True, read_only=True)



class AdminCustomerSerializer(serializers.ModelSerializer):
    order_count = serializers.SerializerMethodField()
    total_spent = serializers.SerializerMethodField()
    addresses = AddressSerializer(many=True, read_only=True)

    class Meta:
        model = User
        fields = [
            'user_id',
            'username',
            'email',
            'first_name',
            'last_name',
            'phone_number',
            'is_active',
            'date_joined',
            'order_count',
            'total_spent',
            'addresses',
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.IntegerField())
    def get_order_count(self, obj) -> int:
        annotated = getattr(obj, 'order_count', None)
        if annotated is not None:
            return int(annotated)
        return obj.user_orders.count()

    @extend_schema_field(serializers.DecimalField(max_digits=20, decimal_places=2))
    def get_total_spent(self, obj):
        annotated = getattr(obj, 'total_spent', None)
        if annotated is not None:
            return annotated
        return Decimal('0.00')


class AdminCustomerToggleResponseSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True)
    customer = AdminCustomerSerializer(read_only=True)
