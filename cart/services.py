from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404

from products.models import Product

from .forms import MAX_QTY_PER_LINE
from .models import Cart, Cart_item


def get_or_create_cart(user):
    """Return the Cart owned by `user`, creating one if needed."""
    cart, _ = Cart.objects.get_or_create(user_id=user)
    return cart


def get_cart_item_count(user):
    """Return total item quantity in a customer's cart (0 for anonymous or staff)."""
    if not user or not user.is_authenticated or user.is_staff or user.is_superuser:
        return 0
    return (
        Cart_item.objects.filter(cart__user_id=user).aggregate(total=Sum('quantity'))[
            'total'
        ]
        or 0
    )


def add_to_cart(user, product_id, quantity=1):
    """Add `quantity` of a publicly available, in-stock product to `user`'s cart atomically."""
    try:
        qty = int(quantity)
    except (TypeError, ValueError) as exc:
        raise ValidationError('Enter a valid quantity.') from exc

    if qty < 1:
        raise ValidationError('Quantity must be at least 1.')
    if qty > MAX_QTY_PER_LINE:
        raise ValidationError(
            f'You can hold at most {MAX_QTY_PER_LINE} units per item in your cart.'
        )

    with transaction.atomic():
        product = (
            Product.objects.select_for_update()
            .select_related('product_category')
            .filter(
                product_id=product_id,
                is_active=True,
                product_category__is_active=True,
            )
            .first()
        )
        if product is None:
            raise ValidationError('This product is no longer available.')

        if product.product_stock <= 0:
            raise ValidationError(f'"{product.product_name}" is currently out of stock.')

        cart = get_or_create_cart(user)
        existing_item = (
            Cart_item.objects.select_for_update()
            .filter(cart=cart, cart_product=product)
            .first()
        )
        new_qty = (existing_item.quantity if existing_item else 0) + qty

        if new_qty > product.product_stock:
            raise ValidationError(
                f'Only {product.product_stock} unit(s) of "{product.product_name}" available in stock.'
            )
        if new_qty > MAX_QTY_PER_LINE:
            raise ValidationError(
                f'You can hold at most {MAX_QTY_PER_LINE} units of "{product.product_name}" in your cart.'
            )

        if existing_item:
            existing_item.quantity = new_qty
            existing_item.save(update_fields=['quantity', 'updated_at'])
            return existing_item, product, False

        item = Cart_item.objects.create(
            cart=cart,
            cart_product=product,
            quantity=new_qty,
        )
        return item, product, True


def update_cart_item(user, item_id, quantity):
    """Update quantity of an owned cart item (0 removes it), validating stock atomically."""
    try:
        qty = int(quantity)
    except (TypeError, ValueError) as exc:
        raise ValidationError('Enter a valid quantity.') from exc

    if qty < 0:
        raise ValidationError('Quantity cannot be negative.')
    if qty > MAX_QTY_PER_LINE:
        raise ValidationError(
            f'You can hold at most {MAX_QTY_PER_LINE} units per item in your cart.'
        )

    with transaction.atomic():
        item = get_object_or_404(
            Cart_item.objects.select_for_update().select_related(
                'cart_product',
                'cart_product__product_category',
            ),
            cart_item_id=item_id,
            cart__user_id=user,
        )
        product = Product.objects.select_for_update().select_related(
            'product_category'
        ).get(pk=item.cart_product_id)

        if qty == 0:
            item.delete()
            return None, product, True

        if not (product.is_active and product.product_category.is_active):
            raise ValidationError(
                f'"{product.product_name}" is no longer available. Please remove it from your cart.'
            )
        if product.product_stock <= 0:
            raise ValidationError(
                f'"{product.product_name}" is out of stock. Please remove it from your cart.'
            )
        if qty > product.product_stock:
            raise ValidationError(
                f'Only {product.product_stock} unit(s) of "{product.product_name}" available in stock.'
            )

        item.quantity = qty
        item.save(update_fields=['quantity', 'updated_at'])
        return item, product, False


def remove_cart_item(user, item_id):
    """Delete an owned cart item (404 if not owned by `user`) and return the product name."""
    item = get_object_or_404(
        Cart_item.objects.select_related('cart_product'),
        cart_item_id=item_id,
        cart__user_id=user,
    )
    product_name = item.cart_product.product_name
    item.delete()
    return product_name


def build_cart_view(user):
    """Build server-calculated cart lines, availability flags, and totals for `user`."""
    cart = Cart.objects.filter(user_id=user).first()
    if cart is None:
        return {
            'cart': None,
            'lines': [],
            'line_count': 0,
            'total_items': 0,
            'grand_total': Decimal('0.00'),
            'has_blocking_issues': False,
            'can_checkout': False,
        }

    items = list(
        Cart_item.objects.filter(cart=cart)
        .select_related('cart_product', 'cart_product__product_category')
        .prefetch_related('cart_product__images')
    )

    lines = []
    total_items = 0
    grand_total = Decimal('0.00')
    has_blocking_issues = False

    for item in items:
        product = item.cart_product
        is_public = bool(product.is_active and product.product_category.is_active)
        is_unavailable = not is_public
        is_out_of_stock = is_public and product.product_stock <= 0
        is_insufficient_stock = (
            is_public and product.product_stock > 0 and item.quantity > product.product_stock
        )
        has_issue = is_unavailable or is_out_of_stock or is_insufficient_stock

        unit_price = product.product_price
        subtotal = unit_price * item.quantity
        max_qty = min(product.product_stock, MAX_QTY_PER_LINE) if is_public and product.product_stock > 0 else 0

        if has_issue:
            has_blocking_issues = True
        else:
            grand_total += subtotal

        total_items += item.quantity

        lines.append({
            'item': item,
            'product': product,
            'quantity': item.quantity,
            'unit_price': unit_price,
            'subtotal': subtotal,
            'max_qty': max_qty,
            'is_public': is_public,
            'is_unavailable': is_unavailable,
            'is_out_of_stock': is_out_of_stock,
            'is_insufficient_stock': is_insufficient_stock,
            'has_issue': has_issue,
        })

    return {
        'cart': cart,
        'lines': lines,
        'line_count': len(lines),
        'total_items': total_items,
        'grand_total': grand_total,
        'has_blocking_issues': has_blocking_issues,
        'can_checkout': len(lines) > 0 and not has_blocking_issues,
    }


def clear_cart(cart):
    """Remove all line items from a Cart."""
    if cart is not None:
        cart.items.all().delete()
