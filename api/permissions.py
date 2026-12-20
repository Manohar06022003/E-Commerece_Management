from rest_framework.permissions import BasePermission


class IsCustomer(BasePermission):
    """Allow access only to authenticated non-staff customer accounts."""

    message = 'Customer account access is required.'

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        return bool(
            user
            and user.is_authenticated
            and not user.is_staff
            and not user.is_superuser
        )


class IsAdminUserOnly(BasePermission):
    """Allow access only to authenticated staff or superuser accounts."""

    message = 'Administrator access is required.'

    def has_permission(self, request, view):
        user = getattr(request, 'user', None)
        return bool(
            user
            and user.is_authenticated
            and (user.is_staff or user.is_superuser)
        )
