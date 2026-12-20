from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from payments.services import (
    PaymentConfigurationError,
    PaymentGatewayError,
    PaymentVerificationError,
)


def custom_exception_handler(exc, context):
    """Translate Django/domain service exceptions into structured DRF JSON responses."""
    if isinstance(exc, PaymentVerificationError):
        return Response(
            {'detail': ' '.join(exc.messages), 'errors': list(exc.messages)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if isinstance(exc, PaymentConfigurationError):
        return Response(
            {'detail': 'Payment gateway is currently unavailable.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if isinstance(exc, PaymentGatewayError):
        return Response(
            {'detail': 'Unable to communicate with the payment gateway. Please try again.'},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    if isinstance(exc, DjangoValidationError):
        if hasattr(exc, 'message_dict'):
            return Response(exc.message_dict, status=status.HTTP_400_BAD_REQUEST)
        messages_list = list(exc.messages)
        detail = messages_list[0] if len(messages_list) == 1 else ' '.join(messages_list)
        return Response(
            {'detail': detail, 'errors': messages_list},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return exception_handler(exc, context)
