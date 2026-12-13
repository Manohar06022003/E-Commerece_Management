from django.db.models import Count, ProtectedError, Q, Sum
from django.shortcuts import get_object_or_404

from .models import Category, Product


def get_filtered_products(search_query='', category_id='', stock_filter='', low_stock_threshold=10):
    """Return products filtered by search query, category, and stock threshold."""
    products = Product.objects.select_related('product_category').order_by('-product_updated_at', '-product_id')

    if search_query:
        products = products.filter(
            Q(product_name__icontains=search_query)
            | Q(product_brand__icontains=search_query)
            | Q(product_category__category_name__icontains=search_query)
        )
    if category_id.isdigit():
        products = products.filter(product_category_id=int(category_id))
    if stock_filter == 'low':
        products = products.filter(product_stock__gt=0, product_stock__lte=low_stock_threshold)
    elif stock_filter == 'out':
        products = products.filter(product_stock=0)
    elif stock_filter == 'in':
        products = products.filter(product_stock__gt=low_stock_threshold)

    return products


def get_categories_with_counts():
    """Return all categories annotated with their product count."""
    return Category.objects.annotate(product_count=Count('products')).order_by('category_name')


def delete_or_deactivate_product(product):
    """Delete a product, or mark it inactive if protected by existing orders/carts."""
    try:
        product.delete()
        return True
    except ProtectedError:
        product.is_active = False
        product.save(update_fields=['is_active', 'product_updated_at'])
        return False


def delete_or_deactivate_category(category):
    """Delete a category, or mark it inactive if protected by existing products."""
    try:
        category.delete()
        return True
    except ProtectedError:
        category.is_active = False
        category.save(update_fields=['is_active'])
        return False


def get_inventory_queryset():
    """Return all products with categories ordered from lowest stock to highest."""
    return Product.objects.select_related('product_category').order_by('product_stock', 'product_name')


def get_inventory_counts(base_qs, low_stock_threshold):
    """Compute stock health counts across active products."""
    active_qs = base_qs.filter(is_active=True)
    return {
        'out_of_stock': active_qs.filter(product_stock=0).count(),
        'low_stock': active_qs.filter(product_stock__gt=0, product_stock__lte=low_stock_threshold).count(),
        'healthy': active_qs.filter(product_stock__gt=low_stock_threshold).count(),
        'total_units': active_qs.aggregate(total=Sum('product_stock'))['total'] or 0,
    }


def filter_inventory_products(base_qs, stock_filter, low_stock_threshold):
    """Filter inventory queryset by out/low/healthy status."""
    if stock_filter == 'out':
        return base_qs.filter(product_stock=0)
    if stock_filter == 'low':
        return base_qs.filter(product_stock__gt=0, product_stock__lte=low_stock_threshold)
    if stock_filter == 'healthy':
        return base_qs.filter(product_stock__gt=low_stock_threshold)
    return base_qs


def update_product_stock(product_id, new_stock_raw):
    """Validate and persist a new non-negative integer stock level for a product."""
    new_stock = int(new_stock_raw)
    if new_stock < 0:
        raise ValueError('Stock cannot be negative')
    product = get_object_or_404(Product, product_id=product_id)
    product.product_stock = new_stock
    product.save(update_fields=['product_stock', 'product_updated_at'])
    return product
