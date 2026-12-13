from decimal import Decimal, InvalidOperation
from django import template

register = template.Library()


def format_inr(value):
    """Format a numeric amount using Indian numbering (e.g., ₹12,50,000)."""
    if value is None or value == '':
        return '₹0'

    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return f'₹{value}'

    is_negative = amount < 0
    amount = abs(amount).quantize(Decimal('0.01'))
    int_part, frac_part = f'{amount:.2f}'.split('.')

    if len(int_part) > 3:
        last_three = int_part[-3:]
        remaining = int_part[:-3]
        groups = []
        while len(remaining) > 2:
            groups.append(remaining[-2:])
            remaining = remaining[:-2]
        if remaining:
            groups.append(remaining)
        grouped_int = ','.join(reversed(groups)) + ',' + last_three
    else:
        grouped_int = int_part

    formatted = f'₹{grouped_int}'
    if frac_part != '00':
        formatted = f'{formatted}.{frac_part}'

    return f'-{formatted}' if is_negative else formatted


@register.filter(name='inr')
def inr_filter(value):
    return format_inr(value)
