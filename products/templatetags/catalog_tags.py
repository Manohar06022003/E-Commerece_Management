from django import template

from ECM_app.utils import DEFAULT_LOW_STOCK_THRESHOLD

register = template.Library()

MAX_QTY_PER_LINE = 10


@register.filter(name='stock_state')
def stock_state(stock):
    """Return 'out', 'low', or 'in' for customer stock badge styling."""
    try:
        qty = int(stock)
    except (TypeError, ValueError):
        return 'out'
    if qty <= 0:
        return 'out'
    if qty <= DEFAULT_LOW_STOCK_THRESHOLD:
        return 'low'
    return 'in'


@register.filter(name='stock_label')
def stock_label(stock):
    """Return customer-facing stock availability label."""
    try:
        qty = int(stock)
    except (TypeError, ValueError):
        return 'Out of Stock'
    if qty <= 0:
        return 'Out of Stock'
    if qty <= DEFAULT_LOW_STOCK_THRESHOLD:
        return f'Only {qty} left'
    return 'In Stock'


@register.filter(name='max_cart_qty')
def max_cart_qty(stock):
    """Return max purchasable quantity per line capped by stock and MAX_QTY_PER_LINE."""
    try:
        qty = int(stock)
    except (TypeError, ValueError):
        return 0
    if qty <= 0:
        return 0
    return min(qty, MAX_QTY_PER_LINE)
