from django.utils.functional import SimpleLazyObject

from .services import get_nav_categories


def storefront_nav(request):
    """Lazily expose active public categories for the customer navigation strip."""
    return {
        'nav_categories': SimpleLazyObject(get_nav_categories),
    }
