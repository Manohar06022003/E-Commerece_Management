from django.contrib.auth import get_user_model, login, logout
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsAdminUserOnly, IsCustomer

from .serializers import (
    AddressPartialUpdateSerializer,
    AddressSerializer,
    AddressWriteSerializer,
    AdminCustomerSerializer,
    AdminCustomerToggleResponseSerializer,
    CsrfTokenSerializer,
    CustomerDashboardSummarySerializer,
    LoginSerializer,
    MessageSerializer,
    SignupSerializer,
    UserProfileSerializer,
    UserProfileUpdateSerializer,
)
from .services import (
    _UNSET,
    authenticate_user,
    create_user_address,
    delete_user_address,
    get_customer_dashboard_summary,
    get_filtered_customers,
    get_user_address_or_404,
    get_user_addresses,
    register_customer,
    set_default_address,
    toggle_customer_active_status,
    update_customer_profile,
    update_user_address,
)

User = get_user_model()


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CsrfTokenAPIView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Auth'],
        summary='Fetch CSRF cookie & token',
        responses={200: CsrfTokenSerializer},
    )
    def get(self, request):
        return Response({'csrf_token': get_token(request)}, status=status.HTTP_200_OK)


class SignupAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    @extend_schema(
        tags=['Auth'],
        summary='Register a new customer account',
        request=SignupSerializer,
        responses={201: UserProfileSerializer},
    )
    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = register_customer(
            username=data['username'],
            email=data['email'],
            password=data['password'],
            phone_number=data.get('phone_number'),
        )
        login(request, user)
        return Response(
            UserProfileSerializer(user).data,
            status=status.HTTP_201_CREATED,
        )


class LoginAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    @extend_schema(
        tags=['Auth'],
        summary='Sign in with email and password (session auth)',
        request=LoginSerializer,
        responses={200: UserProfileSerializer},
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = authenticate_user(
            request,
            email=data['email'],
            password=data['password'],
        )
        login(request, user)
        return Response(
            UserProfileSerializer(user).data,
            status=status.HTTP_200_OK,
        )


class LogoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=['Auth'],
        summary='Log out the current session',
        request=None,
        responses={200: MessageSerializer},
    )
    def post(self, request):
        logout(request)
        return Response({'detail': 'Logged out successfully.'}, status=status.HTTP_200_OK)


class CustomerProfileAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Auth'],
        summary='Get authenticated customer profile',
        responses={200: UserProfileSerializer},
    )
    def get(self, request):
        return Response(UserProfileSerializer(request.user).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Auth'],
        summary='Update authenticated customer profile',
        request=UserProfileUpdateSerializer,
        responses={200: UserProfileSerializer},
    )
    def patch(self, request):
        serializer = UserProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        updated_user = update_customer_profile(
            request.user,
            username=data.get('username', _UNSET),
            first_name=data.get('first_name', _UNSET),
            last_name=data.get('last_name', _UNSET),
            phone_number=data.get('phone_number', _UNSET),
        )
        return Response(UserProfileSerializer(updated_user).data, status=status.HTTP_200_OK)


class CustomerDashboardAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Customer'],
        summary='Get customer dashboard KPI summary and recent orders',
        responses={200: CustomerDashboardSummarySerializer},
    )
    def get(self, request):
        summary = get_customer_dashboard_summary(request.user)
        serializer = CustomerDashboardSummarySerializer(summary)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AddressListCreateAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Addresses'],
        summary='List saved addresses for the authenticated customer',
        responses={200: AddressSerializer(many=True)},
    )
    def get(self, request):
        addresses = get_user_addresses(request.user)
        return Response(AddressSerializer(addresses, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Addresses'],
        summary='Create a new saved address',
        request=AddressWriteSerializer,
        responses={201: AddressSerializer},
    )
    def post(self, request):
        serializer = AddressWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        address = create_user_address(
            request.user,
            address_type=data.get('address_type', 'HOME'),
            door_no=data['door_no'],
            street=data['street'],
            city=data['city'],
            state=data['state'],
            pincode=data['pincode'],
            is_default=data.get('is_default', False),
        )
        return Response(AddressSerializer(address).data, status=status.HTTP_201_CREATED)


class AddressDetailAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Addresses'],
        summary='Retrieve a saved address owned by the authenticated customer',
        responses={200: AddressSerializer},
    )
    def get(self, request, address_id):
        address = get_user_address_or_404(request.user, address_id)
        return Response(AddressSerializer(address).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Addresses'],
        summary='Update a saved address owned by the authenticated customer',
        request=AddressPartialUpdateSerializer,
        responses={200: AddressSerializer},
    )
    def patch(self, request, address_id):
        serializer = AddressPartialUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        address = update_user_address(
            request.user,
            address_id,
            address_type=data.get('address_type', _UNSET),
            door_no=data.get('door_no', _UNSET),
            street=data.get('street', _UNSET),
            city=data.get('city', _UNSET),
            state=data.get('state', _UNSET),
            pincode=data.get('pincode', _UNSET),
            is_default=data.get('is_default', _UNSET),
        )
        return Response(AddressSerializer(address).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=['Addresses'],
        summary='Delete a saved address owned by the authenticated customer',
        responses={204: None},
    )
    def delete(self, request, address_id):
        delete_user_address(request.user, address_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AddressSetDefaultAPIView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=['Addresses'],
        summary='Mark an owned address as the default shipping address',
        request=None,
        responses={200: AddressSerializer},
    )
    def post(self, request, address_id):
        address = set_default_address(request.user, address_id)
        return Response(AddressSerializer(address).data, status=status.HTTP_200_OK)



@extend_schema(
    tags=['Admin Customers'],
    summary='List and search non-staff customer accounts with order metrics',
    parameters=[
        OpenApiParameter(name='q', type=OpenApiTypes.STR, location=OpenApiParameter.QUERY),
    ],
)
class AdminCustomerListAPIView(ListAPIView):
    permission_classes = [IsAdminUserOnly]
    serializer_class = AdminCustomerSerializer

    def get_queryset(self):
        return get_filtered_customers(
            search_query=self.request.query_params.get('q', ''),
        )


class AdminCustomerToggleActiveAPIView(APIView):
    permission_classes = [IsAdminUserOnly]

    @extend_schema(
        tags=['Admin Customers'],
        summary='Toggle a non-staff customer account active status',
        request=None,
        responses={200: AdminCustomerToggleResponseSerializer},
    )
    def post(self, request, user_id):
        customer = get_object_or_404(
            User,
            user_id=user_id,
            is_staff=False,
            is_superuser=False,
        )
        customer, state = toggle_customer_active_status(customer)
        return Response(
            {
                'detail': f'Customer "{customer.username}" has been {state}.',
                'customer': AdminCustomerSerializer(customer).data,
            },
            status=status.HTTP_200_OK,
        )
