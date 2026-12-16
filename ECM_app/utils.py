from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

DEFAULT_LOW_STOCK_THRESHOLD = 10


def get_low_stock_threshold(request):
    """Return the configured low-stock threshold from session or default."""
    raw_value = request.session.get('low_stock_threshold', DEFAULT_LOW_STOCK_THRESHOLD)
    try:
        threshold = int(raw_value)
        return max(0, min(threshold, 1000))
    except (TypeError, ValueError):
        return DEFAULT_LOW_STOCK_THRESHOLD


def admin_required(view_func):
    """Restrict access to authenticated staff or superuser accounts."""

    @wraps(view_func)
    @login_required(login_url='login_views')
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, 'Administrator access is required to view that page.')
            return redirect('dashboard')
        return view_func(request, *args, **kwargs)

    return _wrapped


def customer_required(view_func):
    """Restrict access to authenticated non-staff customer accounts."""

    @wraps(view_func)
    @login_required(login_url='login_views')
    def _wrapped(request, *args, **kwargs):
        if request.user.is_staff or request.user.is_superuser:
            messages.info(request, 'Staff accounts use the Admin Console.')
            return redirect('admin_dashboard')
        return view_func(request, *args, **kwargs)

    return _wrapped
