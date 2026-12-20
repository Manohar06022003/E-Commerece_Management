from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from ECM_app.utils import admin_required, customer_required
from products.services import (
    get_bestseller_products,
    get_latest_products,
    get_public_categories,
)

from .forms import LoginForm, SignUpForm
from .models import Address
from .services import (
    create_user_address,
    delete_user_address,
    get_customer_dashboard_summary,
    get_filtered_customers,
    get_user_addresses,
    set_default_address,
    toggle_customer_active_status,
    update_customer_profile,
    update_user_address,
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



def _flash_validation_error(request, exc):
    """Push structured or flat ValidationError messages into Django messages."""
    if hasattr(exc, 'message_dict'):
        for field_errors in exc.message_dict.values():
            for msg in field_errors:
                messages.error(request, msg)
    else:
        for msg in exc.messages:
            messages.error(request, msg)


@customer_required
def customer_addresses_view(request):
    """List saved shipping addresses and handle adding a new address."""
    form_data = {}
    form_errors = {}

    if request.method == 'POST':
        form_data = {
            'address_type': request.POST.get('address_type', 'HOME'),
            'door_no': request.POST.get('door_no', ''),
            'street': request.POST.get('street', ''),
            'city': request.POST.get('city', ''),
            'state': request.POST.get('state', ''),
            'pincode': request.POST.get('pincode', ''),
            'is_default': request.POST.get('is_default') in ('on', 'true', '1', 'True'),
        }
        try:
            create_user_address(request.user, **form_data)
            messages.success(request, 'Shipping address added successfully.')
            return redirect('customer_addresses')
        except ValidationError as exc:
            if hasattr(exc, 'message_dict'):
                form_errors = exc.message_dict
            _flash_validation_error(request, exc)

    addresses = list(get_user_addresses(request.user))
    context = {
        'page_title': 'Saved Addresses',
        'active_nav': 'addresses',
        'addresses': addresses,
        'address_types': Address.ADDRESS_TYPE,
        'form_data': form_data,
        'form_errors': form_errors,
    }
    return render(request, 'customer/account/addresses.html', context)


@customer_required
@require_POST
def customer_address_edit_view(request, address_id):
    """Update an owned shipping address via accounts.services.update_user_address."""
    try:
        update_user_address(
            request.user,
            address_id,
            address_type=request.POST.get('address_type', 'HOME'),
            door_no=request.POST.get('door_no', ''),
            street=request.POST.get('street', ''),
            city=request.POST.get('city', ''),
            state=request.POST.get('state', ''),
            pincode=request.POST.get('pincode', ''),
            is_default=request.POST.get('is_default') in ('on', 'true', '1', 'True'),
        )
        messages.success(request, 'Shipping address updated successfully.')
    except ValidationError as exc:
        _flash_validation_error(request, exc)
    return redirect('customer_addresses')


@customer_required
@require_POST
def customer_address_delete_view(request, address_id):
    """Delete an owned shipping address, showing a flash error if referenced by an order."""
    try:
        delete_user_address(request.user, address_id)
        messages.success(request, 'Shipping address deleted.')
    except ValidationError as exc:
        _flash_validation_error(request, exc)
    return redirect('customer_addresses')


@customer_required
@require_POST
def customer_address_set_default_view(request, address_id):
    """Mark an owned shipping address as default."""
    set_default_address(request.user, address_id)
    messages.success(request, 'Default shipping address updated.')
    return redirect('customer_addresses')


@customer_required
def customer_profile_view(request):
    """Allow authenticated customers to update profile details and change their password."""
    profile_data = {
        'username': request.user.username,
        'email': request.user.email,
        'first_name': request.user.first_name,
        'last_name': request.user.last_name,
        'phone_number': request.user.phone_number or '',
    }
    profile_errors = {}
    password_form = PasswordChangeForm(user=request.user)

    for field in password_form.fields.values():
        field.widget.attrs['class'] = 'form-control'

    if request.method == 'POST':
        action = request.POST.get('action', '').strip()
        if action == 'profile':
            profile_data = {
                'username': request.POST.get('username', ''),
                'email': request.POST.get('email', ''),
                'first_name': request.POST.get('first_name', ''),
                'last_name': request.POST.get('last_name', ''),
                'phone_number': request.POST.get('phone_number', ''),
            }
            try:
                update_customer_profile(
                    request.user,
                    username=profile_data['username'],
                    email=profile_data['email'],
                    first_name=profile_data['first_name'],
                    last_name=profile_data['last_name'],
                    phone_number=profile_data['phone_number'],
                )
                messages.success(request, 'Your profile has been updated.')
                return redirect('customer_profile')
            except ValidationError as exc:
                if hasattr(exc, 'message_dict'):
                    profile_errors = exc.message_dict
                _flash_validation_error(request, exc)
        elif action == 'password':
            password_form = PasswordChangeForm(user=request.user, data=request.POST)
            for field in password_form.fields.values():
                field.widget.attrs['class'] = 'form-control'
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, 'Your password has been changed successfully.')
                return redirect('customer_profile')

    context = {
        'page_title': 'My Profile',
        'active_nav': 'profile',
        'profile_data': profile_data,
        'profile_errors': profile_errors,
        'password_form': password_form,
    }
    return render(request, 'customer/account/profile.html', context)
