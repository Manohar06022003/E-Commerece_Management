from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from ECM_app.utils import customer_required

from .forms import CartAddForm, CartUpdateForm
from .services import (
    add_to_cart,
    build_cart_view,
    remove_cart_item,
    update_cart_item,
)


def _get_safe_redirect(request, fallback='cart_detail'):
    """Return a validated same-host redirect URL from POST `next`, or fallback URL name."""
    raw_next = (request.POST.get('next') or '').strip()
    if raw_next and url_has_allowed_host_and_scheme(
        url=raw_next,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(raw_next)
    return redirect(fallback)


@customer_required
@require_GET
def cart_detail_view(request):
    """Display the authenticated customer's shopping cart with live prices & stock flags."""
    cart_data = build_cart_view(request.user)
    context = {
        'page_title': 'My Cart',
        'active_nav': 'cart',
        **cart_data,
    }
    return render(request, 'customer/cart/cart.html', context)


@customer_required
@require_POST
def cart_add_view(request, product_id):
    """Add a product to the authenticated customer's cart."""
    form = CartAddForm(request.POST)
    if not form.is_valid():
        for error_list in form.errors.values():
            for error in error_list:
                messages.error(request, error)
        return _get_safe_redirect(request, fallback='cart_detail')

    try:
        item, product, created = add_to_cart(
            user=request.user,
            product_id=product_id,
            quantity=form.cleaned_data['quantity'],
        )
        if created:
            messages.success(request, f'Added "{product.product_name}" to your cart.')
        else:
            messages.success(
                request,
                f'Updated "{product.product_name}" quantity to {item.quantity} in your cart.',
            )
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))

    return _get_safe_redirect(request, fallback='cart_detail')


@customer_required
@require_POST
def cart_update_view(request, item_id):
    """Update the quantity of a cart item owned by the customer (0 removes it)."""
    form = CartUpdateForm(request.POST)
    if not form.is_valid():
        for error_list in form.errors.values():
            for error in error_list:
                messages.error(request, error)
        return redirect('cart_detail')

    try:
        item, product, removed = update_cart_item(
            user=request.user,
            item_id=item_id,
            quantity=form.cleaned_data['quantity'],
        )
        if removed:
            messages.info(request, f'Removed "{product.product_name}" from your cart.')
        else:
            messages.success(
                request,
                f'Updated "{product.product_name}" quantity to {item.quantity}.',
            )
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))

    return redirect('cart_detail')


@customer_required
@require_POST
def cart_remove_view(request, item_id):
    """Remove a cart item owned by the authenticated customer."""
    product_name = remove_cart_item(user=request.user, item_id=item_id)
    messages.info(request, f'Removed "{product_name}" from your cart.')
    return redirect('cart_detail')
