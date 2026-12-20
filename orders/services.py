from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404

from accounts.models import Address
from cart.models import Cart, Cart_item
from cart.services import clear_cart
from payments.models import Payment
from products.models import Product

from .models import Order, Order_item

CHECKOUT_PAYMENT_METHODS = {'COD', 'RAZORPAY'}


def get_filtered_orders(status_filter='', search_query=''):
    """Return orders filtered by status and search query, returning (queryset, normalized_status)."""
    orders = (
        Order.objects.select_related('user', 'shipping_address')
        .prefetch_related('payments')
        .order_by('-created_at', '-order_id')
    )

    valid_statuses = {code for code, _ in Order.ORDER_STATUS}
    if status_filter in valid_statuses:
        orders = orders.filter(order_status=status_filter)
    else:
        status_filter = ''

    if search_query:
        clean_id = search_query.lstrip('#')
        query_filter = (
            Q(user__username__icontains=search_query)
            | Q(user__email__icontains=search_query)
            | Q(shipping_address__city__icontains=search_query)
        )
        if clean_id.isdigit():
            query_filter |= Q(order_id=int(clean_id))
        orders = orders.filter(query_filter)

    return orders, status_filter


def get_order_detail_context_data(order):
    """Return line items and payment transactions associated with an order."""
    items = order.items.select_related('product', 'product__product_category').all()
    payments = order.payments.order_by('-created_at')
    return items, payments


def get_admin_order_or_404(order_id):
    """Return any Order with user, address, items, and payments prefetched for admin views."""
    return get_object_or_404(
        Order.objects.select_related('user', 'shipping_address').prefetch_related(
            'items__product',
            'items__product__product_category',
            'items__product__images',
            'payments',
        ),
        order_id=order_id,
    )


def update_order_status(order, new_status):
    """Validate and persist an updated fulfillment status on an Order."""
    valid_statuses = {code for code, _ in Order.ORDER_STATUS}
    normalized = str(new_status or '').strip().upper()
    if normalized not in valid_statuses:
        raise ValidationError({
            'order_status': [
                f'Invalid order status. Choose one of: {", ".join(sorted(valid_statuses))}.'
            ]
        })
    order.order_status = normalized
    order.save(update_fields=['order_status', 'updated_at'])
    return order


# ===========================
# Customer Order & Checkout Services
# ===========================

def get_customer_orders(user, status_filter=''):
    """Return orders owned by `user`, optionally filtered by status."""
    orders = (
        Order.objects.filter(user=user)
        .select_related('shipping_address')
        .annotate(item_count=Count('items'))
        .order_by('-created_at', '-order_id')
    )

    valid_statuses = {code for code, _ in Order.ORDER_STATUS}
    normalized_status = (status_filter or '').strip().upper()
    if normalized_status in valid_statuses:
        orders = orders.filter(order_status=normalized_status)
    else:
        normalized_status = ''

    return orders, normalized_status


def get_customer_order_detail(user, order_id):
    """Return an owned Order with items, products, address, and payments prefetched, or 404."""
    return get_object_or_404(
        Order.objects.select_related('shipping_address').prefetch_related(
            'items__product',
            'items__product__product_category',
            'items__product__images',
            'payments',
        ),
        order_id=order_id,
        user=user,
    )


def create_order_from_cart(user, address_id, payment_method='RAZORPAY'):
    """Convert `user`'s cart into an Order atomically with row locks and stock deduction.

    - Validates address ownership, non-empty cart, active product/category, and stock.
    - Computes all prices and totals strictly server-side from locked Product rows.
    - Creates Order + Order_item rows, deducts stock, creates PENDING COD Payment if COD,
      and clears the customer's cart.
    """
    normalized_method = str(payment_method or '').strip().upper()
    if normalized_method not in CHECKOUT_PAYMENT_METHODS:
        raise ValidationError({
            'payment_method': [
                f'Unsupported checkout payment method. Choose one of: {", ".join(sorted(CHECKOUT_PAYMENT_METHODS))}.'
            ]
        })

    try:
        parsed_address_id = int(address_id)
    except (TypeError, ValueError) as exc:
        raise ValidationError({'address_id': ['Select a valid shipping address.']}) from exc

    with transaction.atomic():
        address = (
            Address.objects.select_for_update()
            .filter(address_id=parsed_address_id, user=user)
            .first()
        )
        if address is None:
            raise ValidationError({'address_id': ['Selected shipping address was not found.']})

        cart = Cart.objects.select_for_update().filter(user_id=user).first()
        if cart is None:
            raise ValidationError('Your cart is empty.')

        cart_items = list(
            Cart_item.objects.select_for_update()
            .filter(cart=cart)
            .order_by('cart_product_id', 'cart_item_id')
        )
        if not cart_items:
            raise ValidationError('Your cart is empty.')

        product_ids = sorted({item.cart_product_id for item in cart_items})
        locked_products = {
            product.product_id: product
            for product in (
                Product.objects.select_for_update()
                .select_related('product_category')
                .filter(product_id__in=product_ids)
                .order_by('product_id')
            )
        }

        line_specs = []
        total_amount = Decimal('0.00')

        for cart_item in cart_items:
            product = locked_products.get(cart_item.cart_product_id)
            if product is None or not (product.is_active and product.product_category.is_active):
                name = product.product_name if product is not None else f'Product #{cart_item.cart_product_id}'
                raise ValidationError(
                    f'"{name}" is no longer available. Please remove it from your cart.'
                )

            if cart_item.quantity < 1:
                raise ValidationError(f'Invalid quantity for "{product.product_name}".')

            if product.product_stock <= 0:
                raise ValidationError(
                    f'"{product.product_name}" is currently out of stock.'
                )

            if cart_item.quantity > product.product_stock:
                raise ValidationError(
                    f'Only {product.product_stock} unit(s) of "{product.product_name}" available in stock.'
                )

            unit_price = product.product_price
            subtotal = unit_price * cart_item.quantity
            total_amount += subtotal
            line_specs.append((product, cart_item.quantity, unit_price, subtotal))

        if normalized_method == 'RAZORPAY' and total_amount <= Decimal('0.00'):
            raise ValidationError('Order total must be greater than zero for online payment.')

        order = Order.objects.create(
            user=user,
            total_amount=total_amount,
            shipping_address=address,
            order_status='PENDING',
        )

        for product, qty, unit_price, subtotal in line_specs:
            Order_item.objects.create(
                Order=order,
                product=product,
                quantity=qty,
                price=unit_price,
                subtotal=subtotal,
            )
            product.product_stock -= qty
            product.save(update_fields=['product_stock', 'product_updated_at'])

        if normalized_method == 'COD':
            Payment.objects.create(
                order=order,
                payment_method='COD',
                amount=total_amount,
                payment_status='PENDING',
            )

        clear_cart(cart)

    return get_customer_order_detail(user, order.order_id)


def cancel_customer_order(user, order_id):
    """Cancel an owned PENDING order with no SUCCESS payment and restore product stock atomically."""
    with transaction.atomic():
        order = get_object_or_404(
            Order.objects.select_for_update().select_related('shipping_address'),
            order_id=order_id,
            user=user,
        )

        if order.order_status != 'PENDING':
            raise ValidationError('Only pending orders can be cancelled.')

        if (
            Payment.objects.select_for_update()
            .filter(order=order, payment_status='SUCCESS')
            .exists()
        ):
            raise ValidationError('Paid orders cannot be cancelled.')

        order_items = list(
            order.items.select_for_update().order_by('product_id', 'order_item_id')
        )
        product_ids = sorted({item.product_id for item in order_items})
        locked_products = {
            product.product_id: product
            for product in (
                Product.objects.select_for_update()
                .filter(product_id__in=product_ids)
                .order_by('product_id')
            )
        }

        for item in order_items:
            product = locked_products[item.product_id]
            product.product_stock += item.quantity
            product.save(update_fields=['product_stock', 'product_updated_at'])

        Payment.objects.select_for_update().filter(
            order=order,
            payment_status='PENDING',
        ).update(
            payment_status='FAILED',
            failure_reason='Order cancelled by customer.',
        )

        order.order_status = 'CANCELLED'
        order.save(update_fields=['order_status', 'updated_at'])

    return get_customer_order_detail(user, order.order_id)
