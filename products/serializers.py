from typing import Optional

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Category, Product, ProductImage


class PublicCategorySerializer(serializers.ModelSerializer):
    active_product_count = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            'category_id',
            'category_name',
            'category_description',
            'image_url',
            'active_product_count',
            'created_at',
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.IntegerField())
    def get_active_product_count(self, obj) -> int:
        annotated = getattr(obj, 'active_product_count', None)
        if annotated is not None:
            return int(annotated)
        return obj.products.filter(is_active=True).count()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_image_url(self, obj) -> Optional[str]:
        if obj.category_image:
            try:
                return obj.category_image.url
            except ValueError:
                return None
        return None


class PublicProductImageSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = ProductImage
        fields = ['id', 'url', 'is_primary', 'created_at']
        read_only_fields = fields

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_url(self, obj) -> Optional[str]:
        if obj.image:
            try:
                return obj.image.url
            except ValueError:
                return None
        return None


class PublicProductListSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(read_only=True)
    category_id = serializers.IntegerField(source='product_category.category_id', read_only=True)
    category_name = serializers.CharField(source='product_category.category_name', read_only=True)
    primary_image_url = serializers.CharField(read_only=True)
    in_stock = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'product_id',
            'sku',
            'product_name',
            'product_brand',
            'product_price',
            'product_stock',
            'in_stock',
            'category_id',
            'category_name',
            'primary_image_url',
            'created_at',
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.BooleanField())
    def get_in_stock(self, obj) -> bool:
        return obj.product_stock > 0


class PublicProductDetailSerializer(PublicProductListSerializer):
    images = PublicProductImageSerializer(many=True, read_only=True)
    related_products = serializers.SerializerMethodField()

    class Meta(PublicProductListSerializer.Meta):
        fields = [
            *PublicProductListSerializer.Meta.fields,
            'product_description',
            'images',
            'related_products',
        ]
        read_only_fields = fields

    @extend_schema_field(PublicProductListSerializer(many=True))
    def get_related_products(self, obj):
        related = self.context.get('related_products', [])
        return PublicProductListSerializer(related, many=True, context=self.context).data


class SearchSuggestionSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    brand = serializers.CharField(read_only=True)
    category = serializers.CharField(read_only=True)
    url = serializers.CharField(read_only=True)
    price_display = serializers.CharField(read_only=True)
    image = serializers.CharField(read_only=True)
    in_stock = serializers.BooleanField(read_only=True)



class AdminCategorySerializer(serializers.ModelSerializer):
    product_count = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            'category_id',
            'category_name',
            'category_description',
            'image_url',
            'is_active',
            'product_count',
            'created_at',
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.IntegerField())
    def get_product_count(self, obj) -> int:
        annotated = getattr(obj, 'product_count', None)
        if annotated is not None:
            return int(annotated)
        return obj.products.count()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_image_url(self, obj) -> Optional[str]:
        if obj.category_image:
            try:
                return obj.category_image.url
            except ValueError:
                return None
        return None


class OptionalMultipartBooleanField(serializers.BooleanField):
    """Treat omitted boolean fields in multipart API requests as unset rather than False."""

    def get_value(self, dictionary):
        if self.field_name not in dictionary:
            return serializers.empty
        return super().get_value(dictionary)


class AdminCategoryCreateSerializer(serializers.Serializer):
    category_name = serializers.CharField(max_length=100)
    category_description = serializers.CharField(required=False, allow_blank=True, default='')
    category_image = serializers.ImageField(required=False, allow_null=True)
    is_active = OptionalMultipartBooleanField(required=False, default=True)


class AdminCategoryUpdateSerializer(serializers.Serializer):
    category_name = serializers.CharField(max_length=100, required=False)
    category_description = serializers.CharField(required=False, allow_blank=True)
    category_image = serializers.ImageField(required=False, allow_null=True)
    remove_image = OptionalMultipartBooleanField(required=False, default=False)
    is_active = OptionalMultipartBooleanField(required=False)


class AdminProductListSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(read_only=True)
    display_status = serializers.CharField(read_only=True)
    category_id = serializers.IntegerField(source='product_category.category_id', read_only=True)
    category_name = serializers.CharField(source='product_category.category_name', read_only=True)
    primary_image_url = serializers.CharField(read_only=True)
    image_count = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'product_id',
            'sku',
            'product_name',
            'product_brand',
            'product_price',
            'product_stock',
            'is_active',
            'display_status',
            'category_id',
            'category_name',
            'primary_image_url',
            'image_count',
            'created_at',
            'product_updated_at',
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.IntegerField())
    def get_image_count(self, obj) -> int:
        prefetched = getattr(obj, '_prefetched_objects_cache', None)
        if prefetched and 'images' in prefetched:
            return len(prefetched['images'])
        return obj.images.count()


class AdminProductDetailSerializer(AdminProductListSerializer):
    images = PublicProductImageSerializer(many=True, read_only=True)

    class Meta(AdminProductListSerializer.Meta):
        fields = [
            *AdminProductListSerializer.Meta.fields,
            'product_description',
            'images',
        ]
        read_only_fields = fields


class AdminProductWriteSerializer(serializers.ModelSerializer):
    is_active = OptionalMultipartBooleanField(required=False, default=True)

    class Meta:
        model = Product
        fields = [
            'product_name',
            'product_brand',
            'product_category',
            'product_price',
            'product_stock',
            'product_description',
            'is_active',
        ]


class AdminProductMultipartCreateSerializer(AdminProductWriteSerializer):
    images = serializers.ListField(
        child=serializers.ImageField(),
        write_only=True,
        required=True,
        help_text='Upload 2 to 10 product images (JPG, JPEG, PNG, WEBP).',
    )
    primary_image_choice = serializers.CharField(required=False, allow_blank=True, write_only=True)

    class Meta(AdminProductWriteSerializer.Meta):
        fields = [*AdminProductWriteSerializer.Meta.fields, 'images', 'primary_image_choice']


class AdminProductMultipartUpdateSerializer(AdminProductWriteSerializer):
    images = serializers.ListField(
        child=serializers.ImageField(),
        write_only=True,
        required=False,
    )
    delete_image_ids = serializers.ListField(
        child=serializers.IntegerField(),
        write_only=True,
        required=False,
    )
    primary_image_choice = serializers.CharField(required=False, allow_blank=True, write_only=True)

    class Meta(AdminProductWriteSerializer.Meta):
        fields = [
            *AdminProductWriteSerializer.Meta.fields,
            'images',
            'delete_image_ids',
            'primary_image_choice',
        ]


class AdminDeleteResultSerializer(serializers.Serializer):
    deleted = serializers.BooleanField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    detail = serializers.CharField(read_only=True)


class AdminInventoryItemSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(read_only=True)
    display_status = serializers.CharField(read_only=True)
    category_id = serializers.IntegerField(source='product_category.category_id', read_only=True)
    category_name = serializers.CharField(source='product_category.category_name', read_only=True)

    class Meta:
        model = Product
        fields = [
            'product_id',
            'sku',
            'product_name',
            'product_brand',
            'category_id',
            'category_name',
            'product_stock',
            'is_active',
            'display_status',
            'product_updated_at',
        ]
        read_only_fields = fields


class AdminInventoryCountsSerializer(serializers.Serializer):
    out_of_stock = serializers.IntegerField(read_only=True)
    low_stock = serializers.IntegerField(read_only=True)
    healthy = serializers.IntegerField(read_only=True)
    total_units = serializers.IntegerField(read_only=True)


class AdminInventoryResponseSerializer(serializers.Serializer):
    low_stock_threshold = serializers.IntegerField(read_only=True)
    counts = AdminInventoryCountsSerializer(read_only=True)
    products = AdminInventoryItemSerializer(many=True, read_only=True)


class AdminInventoryStockUpdateSerializer(serializers.Serializer):
    product_stock = serializers.IntegerField(min_value=0)
