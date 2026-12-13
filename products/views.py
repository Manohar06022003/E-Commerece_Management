from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ECM_app.utils import admin_required, get_low_stock_threshold

from .forms import CategoryForm, ProductForm
from .models import Category, Product
from .services import (
    delete_or_deactivate_category,
    delete_or_deactivate_product,
    filter_inventory_products,
    get_categories_with_counts,
    get_filtered_products,
    get_inventory_counts,
    get_inventory_queryset,
    update_product_stock,
)


@admin_required
def admin_products_view(request):
    low_stock_threshold = get_low_stock_threshold(request)
    if request.method == 'POST':
        form = ProductForm(request.POST)
        if form.is_valid():
            product = form.save()
            messages.success(request, f'Product "{product.product_name}" added successfully.')
            return redirect('admin_products')
        messages.error(request, 'Please correct the errors below to add the product.')
    else:
        form = ProductForm()

    search_query = request.GET.get('q', '').strip()
    category_id = request.GET.get('category', '').strip()
    stock_filter = request.GET.get('stock', '').strip()

    products = get_filtered_products(
        search_query=search_query,
        category_id=category_id,
        stock_filter=stock_filter,
        low_stock_threshold=low_stock_threshold,
    )

    context = {
        'active_menu': 'products',
        'page_title': 'Products',
        'page_subtitle': 'Add, edit, filter, and remove catalog products.',
        'products': products,
        'categories': Category.objects.order_by('category_name'),
        'form': form,
        'search_query': search_query,
        'selected_category': category_id,
        'stock_filter': stock_filter,
        'low_stock_threshold': low_stock_threshold,
    }
    return render(request, 'products/products.html', context)


@admin_required
def admin_product_edit_view(request, product_id):
    product = get_object_or_404(Product, product_id=product_id)
    if request.method == 'POST':
        form = ProductForm(request.POST, instance=product)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f'Product "{updated.product_name}" updated successfully.')
            return redirect('admin_products')
    else:
        form = ProductForm(instance=product)

    context = {
        'active_menu': 'products',
        'page_title': f'Edit Product: {product.product_name}',
        'page_subtitle': 'Update pricing, stock quantity, category, and product status.',
        'product': product,
        'form': form,
    }
    return render(request, 'products/product_edit.html', context)


@admin_required
@require_POST
def admin_product_delete_view(request, product_id):
    product = get_object_or_404(Product, product_id=product_id)
    name = product.product_name
    if delete_or_deactivate_product(product):
        messages.success(request, f'Product "{name}" was deleted.')
    else:
        messages.warning(
            request,
            f'"{name}" is linked to existing orders or carts, so it was marked inactive instead of deleted.',
        )
    return redirect('admin_products')


@admin_required
def admin_categories_view(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            messages.success(request, f'Category "{category.category_name}" created successfully.')
            return redirect('admin_categories')
        messages.error(request, 'Please correct the errors below to create the category.')
    else:
        form = CategoryForm()

    categories = get_categories_with_counts()

    context = {
        'active_menu': 'categories',
        'page_title': 'Categories',
        'page_subtitle': 'Organize products into active storefront categories.',
        'categories': categories,
        'form': form,
    }
    return render(request, 'products/categories.html', context)


@admin_required
def admin_category_edit_view(request, category_id):
    category = get_object_or_404(Category, category_id=category_id)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            updated = form.save()
            messages.success(request, f'Category "{updated.category_name}" updated successfully.')
            return redirect('admin_categories')
    else:
        form = CategoryForm(instance=category)

    context = {
        'active_menu': 'categories',
        'page_title': f'Edit Category: {category.category_name}',
        'page_subtitle': 'Update category name, description, and active visibility.',
        'category': category,
        'form': form,
    }
    return render(request, 'products/category_edit.html', context)


@admin_required
@require_POST
def admin_category_delete_view(request, category_id):
    category = get_object_or_404(Category, category_id=category_id)
    name = category.category_name
    if delete_or_deactivate_category(category):
        messages.success(request, f'Category "{name}" deleted.')
    else:
        messages.warning(
            request,
            f'"{name}" contains products, so it was marked inactive instead of deleted.',
        )
    return redirect('admin_categories')


@admin_required
def admin_inventory_view(request):
    low_stock_threshold = get_low_stock_threshold(request)

    if request.method == 'POST':
        product_id = request.POST.get('product_id')
        new_stock_raw = request.POST.get('product_stock')
        try:
            product = update_product_stock(product_id, new_stock_raw)
            messages.success(
                request,
                f'Updated stock for "{product.product_name}" to {product.product_stock} units.',
            )
            return redirect('admin_inventory')
        except (TypeError, ValueError):
            messages.error(request, 'Enter a valid non-negative whole number for stock.')

    base_qs = get_inventory_queryset()
    counts = get_inventory_counts(base_qs, low_stock_threshold)
    stock_filter = request.GET.get('status', '').strip()
    products = filter_inventory_products(base_qs, stock_filter, low_stock_threshold)

    context = {
        'active_menu': 'inventory',
        'page_title': 'Inventory',
        'page_subtitle': f'Monitor stock availability and restock items at or below {low_stock_threshold} units.',
        'products': products,
        'counts': counts,
        'stock_filter': stock_filter,
        'low_stock_threshold': low_stock_threshold,
    }
    return render(request, 'products/inventory.html', context)
