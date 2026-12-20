from typing import Optional

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .forms import MAX_QTY_PER_LINE


class CartLineSerializer(serializers.Serializer):
    cart_item_id = serializers.IntegerField(source='item.cart_item_id', read_only=True)
    product_id = serializers.IntegerField(source='product.product_id', read_only=True)
    sku = serializers.CharField(source='product.sku', read_only=True)
    product_name = serializers.CharField(source='product.product_name', read_only=True)
    product_brand = serializers.CharField(source='product.product_brand', read_only=True)
    category_name = serializers.CharField(
        source='product.product_category.category_name',
        read_only=True,
    )
    primary_image_url = serializers.CharField(source='product.primary_image_url', read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    unit_price = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    subtotal = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    max_qty = serializers.IntegerField(read_only=True)
    is_public = serializers.BooleanField(read_only=True)
    is_unavailable = serializers.BooleanField(read_only=True)
    is_out_of_stock = serializers.BooleanField(read_only=True)
    is_insufficient_stock = serializers.BooleanField(read_only=True)
    has_issue = serializers.BooleanField(read_only=True)


class CartSummarySerializer(serializers.Serializer):
    cart_id = serializers.SerializerMethodField()
    lines = CartLineSerializer(many=True, read_only=True)
    line_count = serializers.IntegerField(read_only=True)
    total_items = serializers.IntegerField(read_only=True)
    grand_total = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    has_blocking_issues = serializers.BooleanField(read_only=True)
    can_checkout = serializers.BooleanField(read_only=True)

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_cart_id(self, obj) -> Optional[int]:
        cart = obj.get('cart')
        return cart.cart_id if cart is not None else None


class CartAddItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(
        min_value=1,
        max_value=MAX_QTY_PER_LINE,
        default=1,
        required=False,
    )


class CartUpdateItemSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(
        min_value=0,
        max_value=MAX_QTY_PER_LINE,
    )


class CartMutationResponseSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True)
    cart = CartSummarySerializer(read_only=True)
