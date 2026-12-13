from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ECM_app.utils import admin_required

from .forms import LoginForm, SignUpForm
from .services import get_filtered_customers, toggle_customer_active_status

User = get_user_model()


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
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect('dashboard')
    else:
        form = LoginForm(request)

    return render(request, 'login.html', {'form': form})


@require_POST
def logout_view(request):
    logout(request)
    return redirect('login_views')


@login_required(login_url='login_views')
def dashboard_view(request):
    if request.user.is_staff or request.user.is_superuser:
        return redirect('admin_dashboard')

    return render(request, 'customer_dashboard.html')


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
