from django.db.models import Count
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsAdminUserOnly
from ECM_app.utils import get_low_stock_threshold

from .models import Category
from .serializers import (
    AdminCategoryCreateSerializer,
    AdminCategorySerializer,
    AdminCategoryUpdateSerializer,
    AdminDeleteResultSerializer,
    AdminInventoryItemSerializer,
    AdminInventoryResponseSerializer,
    AdminInventoryStockUpdateSerializer,
    AdminProductDetailSerializer,
    AdminProductListSerializer,
    AdminProductMultipartCreateSerializer,
    AdminProductMultipartUpdateSerializer,
    AdminProductWriteSerializer,
    PublicCategorySerializer,
    PublicProductDetailSerializer,
    PublicProductListSerializer,
    SearchSuggestionSerializer,
)
from .services import (
    _UNSET,
    create_category,
    create_product_with_images,
    delete_or_deactivate_category,
    delete_or_deactivate_product,
    delete_product_image,
    filter_inventory_products,
    get_bestseller_products,
    get_categories_with_counts,
    get_category_products,
    get_filtered_products,
    get_inventory_counts,
    get_inventory_queryset,
    get_latest_products,
    get_product_detail,
    get_public_categories,
    get_public_category_or_404,
    get_public_product_or_404,
    get_related_products,
    get_search_suggestions,
    search_public_products,
    set_primary_product_image,
    update_category,
    update_product_stock,
    update_product_with_images,
)


def _parse_limit(raw_limit, default=8, max_limit=24):
    try:
        val = int(raw_limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(val, max_limit))


class PublicCategoryListAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Catalog'],
        summary='List active product categories with active product counts',
        responses={200: PublicCategorySerializer(many=True)},
    )
    def get(self, request):
        categories = get_public_categories()
        return Response(
            PublicCategorySerializer(categories, many=True).data,
            status=status.HTTP_200_OK,
        )


@extend_schema(
    tags=['Catalog'],
    summary='List active products in a specific active category',
    parameters=[
        OpenApiParameter(
            name='sort',
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            description='Sort order: newest, price_asc, price_desc, name',
        ),
        OpenApiParameter(
            name='stock',
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            description='Filter stock: in (in-stock only)',
        ),
    ],
)
class PublicCategoryProductsAPIView(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicProductListSerializer

    def get_queryset(self):
        category = get_public_category_or_404(self.kwargs['category_id'])
        qs, _, _ = get_category_products(
            category,
            sort=self.request.query_params.get('sort', 'newest'),
            stock_filter=self.request.query_params.get('stock', ''),
        )
        return qs


@extend_schema(
    tags=['Catalog'],
    summary='List and search active public products',
    parameters=[
        OpenApiParameter(name='q', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
        OpenApiParameter(name='category', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        OpenApiParameter(
            name='sort',
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            description='Sort order: newest, price_asc, price_desc, name',
        ),
        OpenApiParameter(
            name='stock',
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            description='Filter stock: in (in-stock only)',
        ),
    ],
)
class PublicProductListAPIView(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicProductListSerializer

    def get_queryset(self):
        qs, _, _, _, _ = search_public_products(
            query=self.request.query_params.get('q', ''),
            category_id=self.request.query_params.get('category', ''),
            sort=self.request.query_params.get('sort', 'newest'),
            stock_filter=self.request.query_params.get('stock', ''),
        )
        return qs


class PublicProductDetailAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Catalog'],
        summary='Get public product details, gallery images, and related products',
        responses={200: PublicProductDetailSerializer},
    )
    def get(self, request, product_id):
        product = get_public_product_or_404(product_id)
        related = list(get_related_products(product, limit=4))
        serializer = PublicProductDetailSerializer(
            product,
            context={'request': request, 'related_products': related},
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


class PublicLatestProductsAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Catalog'],
        summary='List newest public products',
        parameters=[
            OpenApiParameter(name='limit', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        ],
        responses={200: PublicProductListSerializer(many=True)},
    )
    def get(self, request):
        limit = _parse_limit(request.query_params.get('limit'), default=8)
        products = get_latest_products(limit=limit)
        return Response(
            PublicProductListSerializer(products, many=True).data,
            status=status.HTTP_200_OK,
        )


class PublicBestsellerProductsAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Catalog'],
        summary='List best-selling public products',
        parameters=[
            OpenApiParameter(name='limit', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        ],
        responses={200: PublicProductListSerializer(many=True)},
    )
    def get(self, request):
        limit = _parse_limit(request.query_params.get('limit'), default=8)
        products = get_bestseller_products(limit=limit)
        return Response(
            PublicProductListSerializer(products, many=True).data,
            status=status.HTTP_200_OK,
        )


class PublicSearchSuggestAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Catalog'],
        summary='Live search autocomplete suggestions for public products',
        parameters=[
            OpenApiParameter(name='q', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='limit', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        ],
        responses={200: SearchSuggestionSerializer(many=True)},
    )
    def get(self, request):
        limit = _parse_limit(request.query_params.get('limit'), default=8, max_limit=15)
        suggestions = get_search_suggestions(
            query=request.query_params.get('q', ''),
            limit=limit,
        )
        return Response(suggestions, status=status.HTTP_200_OK)



def _extract_delete_image_ids(request):
    """Extract delete_image_ids from either multipart QueryDict or JSON list."""
    if hasattr(request.data, 'getlist'):
        return request.data.getlist('delete_image_ids')
    raw = request.data.get('delete_image_ids', [])
    if isinstance(raw, (list, tuple)):
        return list(raw)
    if raw is None or raw == '':
        return []
    return [raw]


class AdminProductListCreateAPIView(ListAPIView):
    permission_classes = [IsAdminUserOnly]
    serializer_class = AdminProductListSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        return get_filtered_products(
            search_query=self.request.query_params.get('q', ''),
            category_id=self.request.query_params.get('category', ''),
            stock_filter=self.request.query_params.get('stock', ''),
            low_stock_threshold=get_low_stock_threshold(self.request),
        )

    @extend_schema(
        tags=['Admin Products'],
        summary='List all products for admin management (active & inactive)',
        parameters=[
            OpenApiParameter(name='q', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='category', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name='stock',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter stock: in, low, out',
            ),
        ],
        responses={200: AdminProductListSerializer(many=True)},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=['Admin Products'],
        summary='Create a product with 2-10 uploaded images atomically (multipart)',
        request={'multipart/form-data': AdminProductMultipartCreateSerializer},
        responses={201: AdminProductDetailSerializer},
    )
    def post(self, request):
        serializer = AdminProductWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        uploaded_files = request.FILES.getlist('images')
        primary_choice = request.data.get('primary_image_choice', '')
        product = create_product_with_images(
            serializer,
            uploaded_files,
            primary_choice=primary_choice,
        )
        fresh = get_product_detail(product.product_id)
        return Response(
            AdminProductDetailSerializer(fresh).data,
            status=status.HTTP_201_CREATED,
        )


class AdminProductDetailAPIView(APIView):
    permission_classes = [IsAdminUserOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        tags=['Admin Products'],
        summary='Retrieve admin product details including all images',
        responses={200: AdminProductDetailSerializer},
    )
    def get(self, request, product_id):
        product = get_product_detail(product_id)
        return Response(AdminProductDetailSerializer(product).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Admin Products'],
        summary='Update product fields and/or add/remove images atomically',
        request={
            'multipart/form-data': AdminProductMultipartUpdateSerializer,
            'application/json': AdminProductMultipartUpdateSerializer,
        },
        responses={200: AdminProductDetailSerializer},
    )
    def patch(self, request, product_id):
        product = get_product_detail(product_id)
        serializer = AdminProductWriteSerializer(product, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        new_files = request.FILES.getlist('images')
        delete_ids = _extract_delete_image_ids(request)
        primary_choice = request.data.get('primary_image_choice', '')

        updated = update_product_with_images(
            product,
            serializer,
            new_uploaded_files=new_files,
            delete_image_ids=delete_ids,
            primary_choice=primary_choice,
        )
        fresh = get_product_detail(updated.product_id)
        return Response(AdminProductDetailSerializer(fresh).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Admin Products'],
        summary='Delete a product, or deactivate it if protected by existing orders',
        responses={200: AdminDeleteResultSerializer},
    )
    def delete(self, request, product_id):
        product = get_product_detail(product_id)
        deleted = delete_or_deactivate_product(product)
        detail = (
            'Product deleted successfully.'
            if deleted
            else 'Product is referenced by existing records and has been deactivated.'
        )
        return Response(
            {
                'deleted': deleted,
                'is_active': False if deleted else product.is_active,
                'detail': detail,
            },
            status=status.HTTP_200_OK,
        )


class AdminProductImageSetPrimaryAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Products'],
        summary='Set a product image as the primary image atomically',
        request=None,
        responses={200: AdminProductDetailSerializer},
    )
    def post(self, request, product_id, image_id):
        product = get_product_detail(product_id)
        set_primary_product_image(product, image_id)
        fresh = get_product_detail(product_id)
        return Response(AdminProductDetailSerializer(fresh).data, status=status.HTTP_200_OK)


class AdminProductImageDeleteAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Products'],
        summary='Delete a product image (enforces minimum 2 remaining images)',
        responses={200: AdminProductDetailSerializer},
    )
    def delete(self, request, product_id, image_id):
        product = get_product_detail(product_id)
        delete_product_image(product, image_id)
        fresh = get_product_detail(product_id)
        return Response(AdminProductDetailSerializer(fresh).data, status=status.HTTP_200_OK)


class AdminCategoryListCreateAPIView(APIView):
    permission_classes = [IsAdminUserOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        tags=['Admin Categories'],
        summary='List all categories with product counts',
        responses={200: AdminCategorySerializer(many=True)},
    )
    def get(self, request):
        categories = get_categories_with_counts()
        return Response(
            AdminCategorySerializer(categories, many=True).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=['Admin Categories'],
        summary='Create a new category with optional image',
        request={
            'multipart/form-data': AdminCategoryCreateSerializer,
            'application/json': AdminCategoryCreateSerializer,
        },
        responses={201: AdminCategorySerializer},
    )
    def post(self, request):
        serializer = AdminCategoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        category = create_category(
            category_name=data['category_name'],
            category_description=data.get('category_description', ''),
            category_image=data.get('category_image'),
            is_active=data.get('is_active', True),
        )
        return Response(AdminCategorySerializer(category).data, status=status.HTTP_201_CREATED)


class AdminCategoryDetailAPIView(APIView):
    permission_classes = [IsAdminUserOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_category(self, category_id):
        return get_object_or_404(
            Category.objects.annotate(product_count=Count('products')),
            category_id=category_id,
        )

    @extend_schema(
        tags=['Admin Categories'],
        summary='Retrieve a single category with product count',
        responses={200: AdminCategorySerializer},
    )
    def get(self, request, category_id):
        category = self._get_category(category_id)
        return Response(AdminCategorySerializer(category).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Admin Categories'],
        summary='Update a category (supports replacing or removing image)',
        request={
            'multipart/form-data': AdminCategoryUpdateSerializer,
            'application/json': AdminCategoryUpdateSerializer,
        },
        responses={200: AdminCategorySerializer},
    )
    def patch(self, request, category_id):
        category = self._get_category(category_id)
        serializer = AdminCategoryUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        updated = update_category(
            category,
            category_name=data.get('category_name', _UNSET),
            category_description=data.get('category_description', _UNSET),
            category_image=data.get('category_image', _UNSET),
            remove_image=data.get('remove_image', False),
            is_active=data.get('is_active', _UNSET),
        )
        return Response(AdminCategorySerializer(updated).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Admin Categories'],
        summary='Delete a category, or deactivate it if protected by existing products',
        responses={200: AdminDeleteResultSerializer},
    )
    def delete(self, request, category_id):
        category = self._get_category(category_id)
        deleted = delete_or_deactivate_category(category)
        detail = (
            'Category deleted successfully.'
            if deleted
            else 'Category contains existing products and has been deactivated.'
        )
        return Response(
            {
                'deleted': deleted,
                'is_active': False if deleted else category.is_active,
                'detail': detail,
            },
            status=status.HTTP_200_OK,
        )


class AdminInventoryListAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Inventory'],
        summary='Get inventory stock health counts and filtered product stock levels',
        parameters=[
            OpenApiParameter(
                name='stock',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter stock health: out, low, healthy',
            ),
        ],
        responses={200: AdminInventoryResponseSerializer},
    )
    def get(self, request):
        threshold = get_low_stock_threshold(request)
        stock_filter = request.query_params.get('stock', '').strip().lower()
        base_qs = get_inventory_queryset()
        counts = get_inventory_counts(base_qs, threshold)
        filtered = filter_inventory_products(base_qs, stock_filter, threshold)

        payload = {
            'low_stock_threshold': threshold,
            'counts': counts,
            'products': AdminInventoryItemSerializer(filtered, many=True).data,
        }
        return Response(payload, status=status.HTTP_200_OK)


class AdminInventoryUpdateStockAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Inventory'],
        summary='Update product stock quantity',
        request=AdminInventoryStockUpdateSerializer,
        responses={200: AdminInventoryItemSerializer},
    )
    def patch(self, request, product_id):
        serializer = AdminInventoryStockUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product = update_product_stock(
            product_id,
            serializer.validated_data['product_stock'],
        )
        return Response(
            AdminInventoryItemSerializer(product).data,
            status=status.HTTP_200_OK,
        )
