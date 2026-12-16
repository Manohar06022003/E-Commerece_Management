from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.shortcuts import get_object_or_404

from .forms import (
    MAX_PRODUCT_IMAGES,
    MIN_PRODUCT_IMAGES,
    parse_delete_image_ids,
    validate_uploaded_image_list,
)
from .models import Category, Product, ProductImage


def _cleanup_saved_files(saved_files):
    """Remove any files written during a failed transaction attempt."""
    for storage, name in saved_files:
        try:
            if name and storage.exists(name):
                storage.delete(name)
        except OSError:
            pass


def _parse_primary_choice(primary_choice):
    """Parse primary selector value like 'existing:5', 'new:0', or integer index."""
    raw = str(primary_choice or '').strip()
    if not raw:
        return (None, None)
    if ':' in raw:
        kind, value = raw.split(':', 1)
        if kind in ('existing', 'new') and value.isdigit():
            return (kind, int(value))
        return (None, None)
    if raw.isdigit():
        return ('new', int(raw))
    return (None, None)


def _enforce_single_primary_locked(product, target_primary_id=None):
    """Enforce exactly one primary image for a locked Product inside transaction.atomic()."""
    images = list(
        ProductImage.objects.select_for_update()
        .filter(product=product)
        .order_by('created_at', 'id')
    )
    if not images:
        return None

    chosen = None
    if target_primary_id is not None:
        for img in images:
            if img.id == target_primary_id:
                chosen = img
                break

    if chosen is None:
        for img in images:
            if img.is_primary:
                chosen = img
                break

    if chosen is None:
        chosen = images[0]

    ProductImage.objects.filter(product=product, is_primary=True).exclude(
        id=chosen.id
    ).update(is_primary=False)

    if not chosen.is_primary:
        chosen.is_primary = True
        chosen.save(update_fields=['is_primary'])

    return chosen


def create_product_with_images(form, uploaded_files, primary_choice=''):
    """Validate 2-10 images and create Product + ProductImage rows atomically."""
    files = list(uploaded_files or [])
    if len(files) < MIN_PRODUCT_IMAGES:
        raise ValidationError(
            f'Please upload at least {MIN_PRODUCT_IMAGES} product images.'
        )
    if len(files) > MAX_PRODUCT_IMAGES:
        raise ValidationError(
            f'You can upload at most {MAX_PRODUCT_IMAGES} product images.'
        )

    file_errors = validate_uploaded_image_list(files)
    if file_errors:
        raise ValidationError(file_errors)

    choice_kind, choice_val = _parse_primary_choice(primary_choice)
    primary_index = 0
    if choice_kind == 'new' and choice_val is not None and 0 <= choice_val < len(files):
        primary_index = choice_val

    saved_files = []
    try:
        with transaction.atomic():
            product = form.save()
            Product.objects.select_for_update().get(pk=product.pk)

            created_images = []
            for idx, uploaded_file in enumerate(files):
                product_image = ProductImage(
                    product=product,
                    image=uploaded_file,
                    is_primary=False,
                )
                product_image.save()
                saved_files.append((product_image.image.storage, product_image.image.name))
                created_images.append(product_image)

            target_primary = created_images[primary_index]
            _enforce_single_primary_locked(product, target_primary_id=target_primary.id)
            return product
    except Exception:
        _cleanup_saved_files(saved_files)
        raise


def update_product_with_images(
    product,
    form,
    new_uploaded_files=None,
    delete_image_ids=None,
    primary_choice='',
):
    """Update product fields and images atomically while preserving 2-10 images & 1 primary."""
    new_files = list(new_uploaded_files or [])
    requested_delete_ids = parse_delete_image_ids(delete_image_ids or [])

    if new_files:
        file_errors = validate_uploaded_image_list(new_files)
        if file_errors:
            raise ValidationError(file_errors)

    saved_files = []
    try:
        with transaction.atomic():
            locked_product = Product.objects.select_for_update().get(pk=product.pk)
            existing_images = list(
                ProductImage.objects.select_for_update()
                .filter(product=locked_product)
                .order_by('created_at', 'id')
            )
            existing_by_id = {img.id: img for img in existing_images}
            valid_delete_ids = {
                img_id for img_id in requested_delete_ids if img_id in existing_by_id
            }
            remaining_existing = [
                img for img in existing_images if img.id not in valid_delete_ids
            ]

            final_total = len(remaining_existing) + len(new_files)
            if final_total < MIN_PRODUCT_IMAGES:
                raise ValidationError(
                    f'A product must have between {MIN_PRODUCT_IMAGES} and {MAX_PRODUCT_IMAGES} images '
                    f'(resulting count would be {final_total}).'
                )
            if final_total > MAX_PRODUCT_IMAGES:
                raise ValidationError(
                    f'A product can have at most {MAX_PRODUCT_IMAGES} images '
                    f'(resulting count would be {final_total}).'
                )

            choice_kind, choice_val = _parse_primary_choice(primary_choice)
            if choice_kind == 'existing' and choice_val in valid_delete_ids:
                choice_kind, choice_val = (None, None)

            updated_product = form.save()

            # Delete only explicitly removed images; editing other fields never deletes images.
            if valid_delete_ids:
                for img_id in valid_delete_ids:
                    existing_by_id[img_id].delete()

            created_images = []
            for uploaded_file in new_files:
                product_image = ProductImage(
                    product=updated_product,
                    image=uploaded_file,
                    is_primary=False,
                )
                product_image.save()
                saved_files.append((product_image.image.storage, product_image.image.name))
                created_images.append(product_image)

            target_primary_id = None
            if choice_kind == 'existing' and choice_val in existing_by_id and choice_val not in valid_delete_ids:
                target_primary_id = choice_val
            elif choice_kind == 'new' and choice_val is not None and 0 <= choice_val < len(created_images):
                target_primary_id = created_images[choice_val].id

            _enforce_single_primary_locked(
                updated_product,
                target_primary_id=target_primary_id,
            )
            return updated_product
    except Exception:
        _cleanup_saved_files(saved_files)
        raise


def set_primary_product_image(product, image_id):
    """Switch a product's primary image atomically, demoting the previous primary."""
    with transaction.atomic():
        locked_product = Product.objects.select_for_update().get(pk=product.pk)
        image = get_object_or_404(
            ProductImage.objects.select_for_update(),
            id=image_id,
            product=locked_product,
        )
        return _enforce_single_primary_locked(locked_product, target_primary_id=image.id)


def delete_product_image(product, image_id):
    """Delete a product image if >= MIN_PRODUCT_IMAGES remain, promoting another if primary."""
    with transaction.atomic():
        locked_product = Product.objects.select_for_update().get(pk=product.pk)
        images = list(
            ProductImage.objects.select_for_update()
            .filter(product=locked_product)
            .order_by('created_at', 'id')
        )
        target = next((img for img in images if img.id == int(image_id)), None)
        if target is None:
            raise ValidationError('Image not found for this product.')
        if len(images) - 1 < MIN_PRODUCT_IMAGES:
            raise ValidationError(
                f'Cannot delete image: a product must keep at least {MIN_PRODUCT_IMAGES} images.'
            )
        was_primary = target.is_primary
        target.delete()
        if was_primary:
            _enforce_single_primary_locked(locked_product)
        return True


def get_product_detail(product_id):
    """Return a single Product with category and ordered images prefetched."""
    return get_object_or_404(
        Product.objects.select_related('product_category').prefetch_related('images'),
        product_id=product_id,
    )


def get_filtered_products(search_query='', category_id='', stock_filter='', low_stock_threshold=10):
    """Return products filtered by search query, category, and stock threshold."""
    products = (
        Product.objects.select_related('product_category')
        .prefetch_related('images')
        .order_by('-product_updated_at', '-product_id')
    )

    if search_query:
        query_filter = (
            Q(product_name__icontains=search_query)
            | Q(product_brand__icontains=search_query)
            | Q(product_category__category_name__icontains=search_query)
        )
        normalized = search_query.upper()
        if normalized.startswith('SKU-') and normalized[4:].isdigit():
            query_filter |= Q(product_id=int(normalized[4:]))
        products = products.filter(query_filter)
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
    """Delete a product (and its images from DB/disk), or deactivate if protected."""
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
