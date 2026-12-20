from rest_framework import serializers

from orders.models import Order


class AdminDashboardMetricsSerializer(serializers.Serializer):
    total_revenue = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    total_orders = serializers.IntegerField(read_only=True)
    total_customers = serializers.IntegerField(read_only=True)
    total_products = serializers.IntegerField(read_only=True)
    pending_orders = serializers.IntegerField(read_only=True)
    low_stock_products = serializers.IntegerField(read_only=True)


class RevenueSeriesSerializer(serializers.Serializer):
    labels = serializers.ListField(child=serializers.CharField(), read_only=True)
    values = serializers.ListField(child=serializers.FloatField(), read_only=True)


class RevenueChartDataSerializer(serializers.Serializer):
    daily = RevenueSeriesSerializer(read_only=True)
    weekly = RevenueSeriesSerializer(read_only=True)
    monthly = RevenueSeriesSerializer(read_only=True)
    yearly = RevenueSeriesSerializer(read_only=True)


class OrderAnalyticsBreakdownItemSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    count = serializers.IntegerField(read_only=True)
    color = serializers.CharField(read_only=True)


class OrderAnalyticsDataSerializer(serializers.Serializer):
    labels = serializers.ListField(child=serializers.CharField(), read_only=True)
    values = serializers.ListField(child=serializers.IntegerField(), read_only=True)
    colors = serializers.ListField(child=serializers.CharField(), read_only=True)
    breakdown = OrderAnalyticsBreakdownItemSerializer(many=True, read_only=True)
    total = serializers.IntegerField(read_only=True)


class TopSellingProductSerializer(serializers.Serializer):
    product_id = serializers.IntegerField(source='product__product_id', read_only=True)
    product_name = serializers.CharField(source='product__product_name', read_only=True)
    product_brand = serializers.CharField(source='product__product_brand', read_only=True)
    product_stock = serializers.IntegerField(source='product__product_stock', read_only=True)
    category_name = serializers.CharField(
        source='product__product_category__category_name',
        read_only=True,
    )
    units_sold = serializers.IntegerField(read_only=True)
    revenue = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)


class AdminRecentOrderSerializer(serializers.ModelSerializer):
    customer_username = serializers.CharField(source='user.username', read_only=True)
    customer_email = serializers.EmailField(source='user.email', read_only=True)
    shipping_city = serializers.CharField(source='shipping_address.city', read_only=True)
    order_status_display = serializers.CharField(
        source='get_order_status_display',
        read_only=True,
    )

    class Meta:
        model = Order
        fields = [
            'order_id',
            'customer_username',
            'customer_email',
            'shipping_city',
            'total_amount',
            'order_status',
            'order_status_display',
            'created_at',
        ]
        read_only_fields = fields


class AdminDashboardResponseSerializer(serializers.Serializer):
    low_stock_threshold = serializers.IntegerField(read_only=True)
    metrics = AdminDashboardMetricsSerializer(read_only=True)
    revenue_chart_data = RevenueChartDataSerializer(read_only=True)
    order_analytics_data = OrderAnalyticsDataSerializer(read_only=True)
    recent_orders = AdminRecentOrderSerializer(many=True, read_only=True)
    top_products = TopSellingProductSerializer(many=True, read_only=True)


class CategorySalesReportSerializer(serializers.Serializer):
    category_name = serializers.CharField(
        source='product__product_category__category_name',
        read_only=True,
    )
    units_sold = serializers.IntegerField(read_only=True)
    revenue = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    order_count = serializers.IntegerField(read_only=True)


class PaymentBreakdownReportSerializer(serializers.Serializer):
    payment_method = serializers.CharField(read_only=True)
    tx_count = serializers.IntegerField(read_only=True)
    total_amount = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)


class AdminReportsResponseSerializer(serializers.Serializer):
    total_revenue = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    total_orders = serializers.IntegerField(read_only=True)
    avg_order_value = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    category_sales = CategorySalesReportSerializer(many=True, read_only=True)
    payment_breakdown = PaymentBreakdownReportSerializer(many=True, read_only=True)
    order_analytics = OrderAnalyticsDataSerializer(read_only=True)
    top_products = TopSellingProductSerializer(many=True, read_only=True)


class AdminSettingsProfileSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True)
    phone_number = serializers.CharField(read_only=True, allow_null=True)


class AdminSettingsResponseSerializer(serializers.Serializer):
    profile = AdminSettingsProfileSerializer(read_only=True)
    low_stock_threshold = serializers.IntegerField(read_only=True)


class AdminSettingsUpdateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, required=False)
    email = serializers.EmailField(required=False)
    phone_number = serializers.CharField(
        max_length=10,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    low_stock_threshold = serializers.IntegerField(min_value=0, max_value=1000, required=False)
