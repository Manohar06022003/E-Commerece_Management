from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsCustomer

from .serializers import (
    CartAddItemSerializer,
    CartMutationResponseSerializer,
    CartSummarySerializer,
    CartUpdateItemSerializer,
)
from .services import (
    add_to_cart,
    build_cart_view,
    remove_cart_item,
    update_cart_item,
)


class CartDetailAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Cart'],
        summary='Get authenticated customer cart with server-calculated totals & stock flags',
        responses={200: CartSummarySerializer},
    )
    def get(self, request):
        cart_data = build_cart_view(request.user)
        return Response(CartSummarySerializer(cart_data).data, status=status.HTTP_200_OK)


class CartItemAddAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Cart'],
        summary='Add a product to the authenticated customer cart',
        request=CartAddItemSerializer,
        responses={
            200: CartMutationResponseSerializer,
            201: CartMutationResponseSerializer,
        },
    )
    def post(self, request):
        serializer = CartAddItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        item, product, created = add_to_cart(
            user=request.user,
            product_id=data['product_id'],
            quantity=data.get('quantity', 1),
        )
        detail = (
            f'Added "{product.product_name}" to your cart.'
            if created
            else f'Updated "{product.product_name}" quantity to {item.quantity} in your cart.'
        )
        cart_data = build_cart_view(request.user)
        return Response(
            {'detail': detail, 'cart': CartSummarySerializer(cart_data).data},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class CartItemDetailAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Cart'],
        summary='Update quantity of an owned cart item (0 removes it)',
        request=CartUpdateItemSerializer,
        responses={200: CartMutationResponseSerializer},
    )
    def patch(self, request, item_id):
        serializer = CartUpdateItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        item, product, removed = update_cart_item(
            user=request.user,
            item_id=item_id,
            quantity=serializer.validated_data['quantity'],
        )
        detail = (
            f'Removed "{product.product_name}" from your cart.'
            if removed
            else f'Updated "{product.product_name}" quantity to {item.quantity}.'
        )
        cart_data = build_cart_view(request.user)
        return Response(
            {'detail': detail, 'cart': CartSummarySerializer(cart_data).data},
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=['Cart'],
        summary='Remove an owned cart item',
        responses={200: CartMutationResponseSerializer},
    )
    def delete(self, request, item_id):
        product_name = remove_cart_item(user=request.user, item_id=item_id)
        cart_data = build_cart_view(request.user)
        return Response(
            {
                'detail': f'Removed "{product_name}" from your cart.',
                'cart': CartSummarySerializer(cart_data).data,
            },
            status=status.HTTP_200_OK,
        )
