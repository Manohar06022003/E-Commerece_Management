from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.pagination import StandardResultsSetPagination
from api.permissions import IsAdminUserOnly, IsCustomer

from .models import Payment
from .serializers import (
    AdminPaymentListResponseSerializer,
    AdminPaymentSerializer,
    AdminPaymentStatusUpdateSerializer,
    AdminPaymentSummarySerializer,
    RazorpayCreateOrderResponseSerializer,
    RazorpayFailureRequestSerializer,
    RazorpayPaymentStatusResponseSerializer,
    RazorpayVerifyRequestSerializer,
)
from .services import (
    create_razorpay_order,
    get_filtered_payments,
    get_payment_summary,
    handle_razorpay_payment_failure,
    update_payment_status,
    verify_razorpay_payment,
)


class RazorpayCreateOrderAPIView(APIView):
    permission_classes = [IsCustomer]
    throttle_scope = 'payment'

    @extend_schema(
        tags=['Payments'],
        summary='Create (or idempotently reuse) a Razorpay order for an owned PENDING order',
        request=None,
        responses={200: RazorpayCreateOrderResponseSerializer},
    )
    def post(self, request, order_id):
        checkout_payload = create_razorpay_order(user=request.user, order_id=order_id)
        return Response({'status': 'ok', **checkout_payload}, status=status.HTTP_200_OK)


class RazorpayVerifyPaymentAPIView(APIView):
    permission_classes = [IsCustomer]
    throttle_scope = 'payment'

    @extend_schema(
        tags=['Payments'],
        summary='Verify Razorpay Checkout signature and confirm Payment & Order atomically',
        request=RazorpayVerifyRequestSerializer,
        responses={200: RazorpayPaymentStatusResponseSerializer},
    )
    def post(self, request):
        serializer = RazorpayVerifyRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        payment = verify_razorpay_payment(
            user=request.user,
            razorpay_order_id=data['razorpay_order_id'],
            razorpay_payment_id=data['razorpay_payment_id'],
            razorpay_signature=data['razorpay_signature'],
        )
        return Response(
            {
                'status': 'verified',
                'payment_id': payment.payment_id,
                'order_id': payment.order_id,
                'payment_status': payment.payment_status,
                'order_status': payment.order.order_status,
            },
            status=status.HTTP_200_OK,
        )


class RazorpayPaymentFailureAPIView(APIView):
    permission_classes = [IsCustomer]
    throttle_scope = 'payment'

    @extend_schema(
        tags=['Payments'],
        summary='Record a failed or cancelled Razorpay checkout attempt',
        request=RazorpayFailureRequestSerializer,
        responses={200: RazorpayPaymentStatusResponseSerializer},
    )
    def post(self, request):
        serializer = RazorpayFailureRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        payment = handle_razorpay_payment_failure(
            user=request.user,
            razorpay_order_id=data['razorpay_order_id'],
            razorpay_payment_id=data.get('razorpay_payment_id'),
            reason=data.get('reason') or data.get('error_description') or '',
        )
        return Response(
            {
                'status': 'recorded',
                'payment_id': payment.payment_id,
                'order_id': payment.order_id,
                'payment_status': payment.payment_status,
                'order_status': payment.order.order_status,
            },
            status=status.HTTP_200_OK,
        )



class AdminPaymentListAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Payments'],
        summary='List filtered payment transactions along with aggregate summary metrics',
        parameters=[
            OpenApiParameter(name='status', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='method', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='q', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='page', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
            OpenApiParameter(name='page_size', type=OpenApiTypes.INT, location=OpenApiParameter.QUERY),
        ],
        responses={200: AdminPaymentListResponseSerializer},
    )
    def get(self, request):
        payments, _, _ = get_filtered_payments(
            status_filter=request.query_params.get('status', ''),
            method_filter=request.query_params.get('method', ''),
            search_query=request.query_params.get('q', ''),
        )
        summary = get_payment_summary()

        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(payments, request, view=self)
        serialized = AdminPaymentSerializer(page, many=True).data
        paginated = paginator.get_paginated_response(serialized).data
        return Response(
            {
                'summary': AdminPaymentSummarySerializer(summary).data,
                **paginated,
            },
            status=status.HTTP_200_OK,
        )


class AdminPaymentDetailAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Payments'],
        summary='Update payment settlement status',
        request=AdminPaymentStatusUpdateSerializer,
        responses={200: AdminPaymentSerializer},
    )
    def patch(self, request, payment_id):
        payment = get_object_or_404(
            Payment.objects.select_related('order', 'order__user'),
            payment_id=payment_id,
        )
        raw_status = str(request.data.get('payment_status', '')).strip().upper()
        serializer = AdminPaymentStatusUpdateSerializer(data={'payment_status': raw_status})
        serializer.is_valid(raise_exception=True)

        updated = update_payment_status(payment, serializer.validated_data['payment_status'])
        return Response(AdminPaymentSerializer(updated).data, status=status.HTTP_200_OK)
