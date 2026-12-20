from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsAdminUserOnly
from orders.models import Order

from .serializers import (
    AdminDashboardResponseSerializer,
    AdminRecentOrderSerializer,
    AdminReportsResponseSerializer,
    AdminSettingsResponseSerializer,
    AdminSettingsUpdateSerializer,
)
from .services import (
    build_order_analytics_data,
    build_orders_csv_response,
    build_revenue_chart_data,
    get_business_reports_data,
    get_dashboard_metrics,
    get_low_stock_threshold,
    get_top_selling_products,
)

User = get_user_model()


class AdminDashboardAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Dashboard'],
        summary='Get admin dashboard KPIs, charts, recent orders, and top products',
        responses={200: AdminDashboardResponseSerializer},
    )
    def get(self, request):
        low_stock_threshold = get_low_stock_threshold(request)
        recent_orders = (
            Order.objects.select_related('user', 'shipping_address')
            .order_by('-created_at', '-order_id')[:6]
        )
        payload = {
            'low_stock_threshold': low_stock_threshold,
            'metrics': get_dashboard_metrics(low_stock_threshold=low_stock_threshold),
            'revenue_chart_data': build_revenue_chart_data(),
            'order_analytics_data': build_order_analytics_data(),
            'recent_orders': AdminRecentOrderSerializer(recent_orders, many=True).data,
            'top_products': get_top_selling_products(limit=5),
        }
        return Response(
            AdminDashboardResponseSerializer(payload).data,
            status=status.HTTP_200_OK,
        )


class AdminSettingsAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    def _build_response(self, request):
        return {
            'profile': {
                'user_id': request.user.user_id,
                'username': request.user.username,
                'email': request.user.email,
                'phone_number': request.user.phone_number,
            },
            'low_stock_threshold': get_low_stock_threshold(request),
        }

    @extend_schema(
        tags=['Admin Dashboard'],
        summary='Get admin account settings and low-stock threshold preference',
        responses={200: AdminSettingsResponseSerializer},
    )
    def get(self, request):
        return Response(self._build_response(request), status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Admin Dashboard'],
        summary='Update admin profile details and/or low-stock threshold preference',
        request=AdminSettingsUpdateSerializer,
        responses={200: AdminSettingsResponseSerializer},
    )
    def patch(self, request):
        serializer = AdminSettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = request.user
        update_fields = []
        errors = {}

        if 'username' in data:
            cleaned_username = data['username'].strip()
            if not cleaned_username:
                errors['username'] = ['Username cannot be blank.']
            elif User.objects.filter(username=cleaned_username).exclude(pk=user.pk).exists():
                errors['username'] = ['A user with that username already exists.']
            else:
                user.username = cleaned_username
                update_fields.append('username')

        if 'email' in data:
            cleaned_email = data['email'].strip().lower()
            if User.objects.filter(email__iexact=cleaned_email).exclude(pk=user.pk).exists():
                errors['email'] = ['An account with this email already exists.']
            else:
                user.email = cleaned_email
                update_fields.append('email')

        if 'phone_number' in data:
            raw_phone = data['phone_number']
            if raw_phone is None or str(raw_phone).strip() == '':
                user.phone_number = None
                update_fields.append('phone_number')
            else:
                phone = str(raw_phone).strip()
                if not phone.isdigit() or len(phone) != 10:
                    errors['phone_number'] = ['Enter a valid 10-digit phone number.']
                elif User.objects.filter(phone_number=phone).exclude(pk=user.pk).exists():
                    errors['phone_number'] = ['This phone number is already registered.']
                else:
                    user.phone_number = phone
                    update_fields.append('phone_number')

        if errors:
            raise ValidationError(errors)

        if update_fields:
            user.save(update_fields=update_fields)

        if 'low_stock_threshold' in data:
            request.session['low_stock_threshold'] = data['low_stock_threshold']

        return Response(self._build_response(request), status=status.HTTP_200_OK)


class AdminReportsAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Reports'],
        summary='Get business reports (revenue, category sales, payment breakdown, top products)',
        responses={200: AdminReportsResponseSerializer},
    )
    def get(self, request):
        report_data = get_business_reports_data()
        return Response(
            AdminReportsResponseSerializer(report_data).data,
            status=status.HTTP_200_OK,
        )


class AdminReportsExportCSVAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Reports'],
        summary='Download orders report as CSV',
        responses={
            (200, 'text/csv'): OpenApiResponse(
                response=OpenApiTypes.BINARY,
                description='CSV file download of all orders.',
            )
        },
    )
    def get(self, request):
        return build_orders_csv_response()
