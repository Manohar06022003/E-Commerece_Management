from django.utils.functional import SimpleLazyObject

from .services import get_cart_item_count


def cart_summary(request):
    """Lazily expose the customer's cart item count (runs 0 queries when unread)."""
    return {
        'cart_item_count': SimpleLazyObject(lambda: get_cart_item_count(request.user)),
    }
