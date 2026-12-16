from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from ECM_app.utils import admin_required
from products.services import (
    get_bestseller_products,
    get_latest_products,
    get_public_categories,
)

from .forms import LoginForm, SignUpForm
from .services import (
    get_customer_dashboard_summary,
    get_filtered_customers,
    toggle_customer_active_status,
)

User = get_user_model()


def _get_safe_next_url(request):
    """Return a validated same-host redirect URL from POST/GET `next`, or empty string."""
    raw_next = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if raw_next and url_has_allowed_host_and_scheme(
        url=raw_next,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return raw_next
    return ''


def signup_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Account created successfully.')
            return redirect('dashboard')
    else:
        form = SignUpForm()

    return render(request, 'sign_up.html', {'form': form})


def login_view(request):
    safe_next = _get_safe_next_url(request)

    if request.user.is_authenticated:
        return redirect(safe_next or 'dashboard')

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect(safe_next or 'dashboard')
    else:
        form = LoginForm(request)

    return render(request, 'login.html', {'form': form, 'next': safe_next})


@require_POST
def logout_view(request):
    logout(request)
    return redirect('login_views')


@login_required(login_url='login_views')
def dashboard_view(request):
    if request.user.is_staff or request.user.is_superuser:
        return redirect('admin_dashboard')

    summary = get_customer_dashboard_summary(request.user)
    categories = get_public_categories()
    latest_products = list(get_latest_products(limit=8))
    bestseller_products = list(get_bestseller_products(limit=8))

    context = {
        'page_title': 'My Dashboard',
        'active_nav': 'dashboard',
        'summary': summary,
        'recent_orders': summary['recent_orders'],
        'categories': categories,
        'latest_products': latest_products,
        'bestseller_products': bestseller_products,
    }
    return render(request, 'customer_dashboard.html', context)


@admin_required
def admin_customers_view(request):
    search_query = request.GET.get('q', '').strip()
    customers = get_filtered_customers(search_query=search_query)

    context = {
        'active_menu': 'customers',
        'page_title': 'Customers',
        'page_subtitle': 'Manage registered customers, contact details, and order history.',
        'customers': customers,
        'search_query': search_query,
    }
    return render(request, 'admin/customers.html', context)


@admin_required
@require_POST
def admin_customer_toggle_active_view(request, user_id):
    customer = get_object_or_404(User, user_id=user_id, is_staff=False, is_superuser=False)
    customer, state = toggle_customer_active_status(customer)
    messages.success(request, f'Customer "{customer.username}" has been {state}.')
    return redirect('admin_customers')
