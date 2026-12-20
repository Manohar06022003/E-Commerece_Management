from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsAdminUserOnly, IsCustomer

from .serializers import (
    AdminOrderDetailSerializer,
    AdminOrderListSerializer,
    AdminOrderStatusUpdateSerializer,
    CheckoutOrderCreateSerializer,
    OrderDetailSerializer,
    OrderListSerializer,
)
from .services import (
    cancel_customer_order,
    create_order_from_cart,
    get_admin_order_or_404,
    get_customer_order_detail,
    get_customer_orders,
    get_filtered_orders,
    update_order_status,
)


class CustomerOrderListCreateAPIView(ListAPIView):
    permission_classes = [IsCustomer]
    serializer_class = OrderListSerializer

    def get_queryset(self):
        orders, _ = get_customer_orders(
            self.request.user,
            status_filter=self.request.query_params.get('status', ''),
        )
        return orders

    @extend_schema(
        tags=['Orders'],
        summary='List orders owned by the authenticated customer',
        parameters=[
            OpenApiParameter(
                name='status',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Optional order status filter (PENDING, CONFIRMED, PROCESSING, SHIPPED, DELIVERED, CANCELLED)',
            ),
        ],
        responses={200: OrderListSerializer(many=True)},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=['Orders'],
        summary='Checkout cart and create a new order atomically',
        request=CheckoutOrderCreateSerializer,
        responses={201: OrderDetailSerializer},
    )
    def post(self, request):
        serializer = CheckoutOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        order = create_order_from_cart(
            user=request.user,
            address_id=data['address_id'],
            payment_method=data.get('payment_method', 'RAZORPAY'),
        )
        return Response(
            OrderDetailSerializer(order).data,
            status=status.HTTP_201_CREATED,
        )


class CustomerOrderDetailAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Orders'],
        summary='Get details, line items, and payments for an owned order',
        responses={200: OrderDetailSerializer},
    )
    def get(self, request, order_id):
        order = get_customer_order_detail(request.user, order_id)
        return Response(OrderDetailSerializer(order).data, status=status.HTTP_200_OK)


class CustomerOrderCancelAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Orders'],
        summary='Cancel an unpaid PENDING order and restore product stock',
        request=None,
        responses={200: OrderDetailSerializer},
    )
    def post(self, request, order_id):
        order = cancel_customer_order(request.user, order_id)
        return Response(OrderDetailSerializer(order).data, status=status.HTTP_200_OK)



@extend_schema(
    tags=['Admin Orders'],
    summary='List and filter all customer orders for admin management',
    parameters=[
        OpenApiParameter(name='status', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
        OpenApiParameter(name='q', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
    ],
)
class AdminOrderListAPIView(ListAPIView):
    permission_classes = [IsAdminUserOnly]
    serializer_class = AdminOrderListSerializer

    def get_queryset(self):
        orders, _ = get_filtered_orders(
            status_filter=self.request.query_params.get('status', '').strip().upper(),
            search_query=self.request.query_params.get('q', '').strip(),
        )
        return orders


class AdminOrderDetailAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Orders'],
        summary='Get full admin order details, customer info, items, and payments',
        responses={200: AdminOrderDetailSerializer},
    )
    def get(self, request, order_id):
        order = get_admin_order_or_404(order_id)
        return Response(AdminOrderDetailSerializer(order).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Admin Orders'],
        summary='Update order fulfillment status',
        request=AdminOrderStatusUpdateSerializer,
        responses={200: AdminOrderDetailSerializer},
    )
    def patch(self, request, order_id):
        order = get_admin_order_or_404(order_id)
        serializer = AdminOrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        update_order_status(order, serializer.validated_data['order_status'])
        fresh = get_admin_order_or_404(order_id)
        return Response(AdminOrderDetailSerializer(fresh).data, status=status.HTTP_200_OK)
