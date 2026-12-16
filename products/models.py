from decimal import Decimal
import os
import uuid

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.templatetags.static import static


def product_image_upload_to(instance, filename):
    """Store product images under products/<product_id>/images/<uuid>.<ext>."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in {'.jpg', '.jpeg', '.png', '.webp'}:
        ext = '.jpg'
    return f'products/{instance.product_id}/images/{uuid.uuid4().hex}{ext}'


def _delete_file_safely(storage, name, cleanup_dirs=0):
    """Safely remove a file from storage and optionally prune empty parent directories."""
    if not name:
        return
    file_path = None
    try:
        file_path = storage.path(name)
    except (NotImplementedError, ValueError, OSError):
        file_path = None
    try:
        if storage.exists(name):
            storage.delete(name)
    except OSError:
        pass
    if file_path and cleanup_dirs > 0:
        current_dir = os.path.dirname(file_path)
        for _ in range(cleanup_dirs):
            try:
                if os.path.isdir(current_dir) and not os.listdir(current_dir):
                    os.rmdir(current_dir)
                else:
                    break
            except OSError:
                break
            current_dir = os.path.dirname(current_dir)


class Category(models.Model):

    category_id = models.AutoField(primary_key= True )
    category_name = models.CharField(max_length=100,unique=True)
    category_description=models.TextField(blank=True , null= True)
    category_image = models.ImageField(upload_to='categories/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add = True)
    is_active = models.BooleanField(default = True)

    def save(self, *args, **kwargs):
        old_file = None
        update_fields = kwargs.get('update_fields')
        check_image = update_fields is None or 'category_image' in update_fields
        if check_image and self.pk:
            old_cat = Category.objects.filter(pk=self.pk).only('category_image').first()
            if old_cat and old_cat.category_image and old_cat.category_image.name:
                old_file = (old_cat.category_image.storage, old_cat.category_image.name)

        super().save(*args, **kwargs)

        if old_file:
            new_name = self.category_image.name if self.category_image else ''
            old_storage, old_name = old_file
            if old_name != new_name:
                _delete_file_safely(old_storage, old_name, cleanup_dirs=1)

    def __str__(self):

        return f"{self.category_id} - {self.category_name} - {self.category_description} - {self.created_at} - {self.is_active}"


class Product(models.Model):

    product_id = models.AutoField(primary_key = True)
    product_name = models.CharField(max_length = 100 , unique =True)
    product_brand = models.CharField(max_length = 150)
    product_description = models.TextField(blank = True , null = True)
    product_price = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
    )
    product_stock = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at= models.DateTimeField(auto_now_add = True)
    product_updated_at = models.DateTimeField(auto_now=True)
    product_category = models.ForeignKey(Category,on_delete=models.PROTECT,related_name='products')

    @property
    def sku(self):
        """Read-only derived SKU identifier without adding a DB column."""
        if self.product_id is None:
            return 'SKU-NEW'
        return f'SKU-{self.product_id:06d}'

    @property
    def primary_image(self):
        """Return the primary ProductImage, falling back to the earliest image or None."""
        prefetched = getattr(self, '_prefetched_objects_cache', None)
        if prefetched and 'images' in prefetched:
            images = prefetched['images']
            for img in images:
                if img.is_primary:
                    return img
            return images[0] if images else None
        return (
            self.images.filter(is_primary=True).first()
            or self.images.order_by('created_at', 'id').first()
        )

    @property
    def primary_image_url(self):
        """Return primary image URL or a static fallback placeholder URL."""
        primary = self.primary_image
        if primary and primary.image:
            try:
                return primary.image.url
            except ValueError:
                pass
        return static('products/images/placeholder.svg')

    @property
    def display_status(self):
        """Return Active, Out of Stock, or Inactive for admin display."""
        if not self.is_active:
            return 'Inactive'
        if self.product_stock == 0:
            return 'Out of Stock'
        return 'Active'

    def __str__(self):
        return f"{self.product_name} - {self.product_stock} - {self.product_updated_at}"


class ProductImage(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='images',
    )
    image = models.ImageField(upload_to=product_image_upload_to)
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_primary', 'created_at', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['product'],
                condition=Q(is_primary=True),
                name='unique_primary_image_per_product',
            ),
        ]

    def __str__(self):
        role = 'Primary' if self.is_primary else 'Gallery'
        return f"{self.product.product_name} ({role} #{self.pk})"


@receiver(post_delete, sender=Category)
def delete_category_image_file(sender, instance, **kwargs):
    """Remove the category image file (and empty categories dir) from disk on Category deletion."""
    if not instance.category_image or not instance.category_image.name:
        return
    _delete_file_safely(
        instance.category_image.storage,
        instance.category_image.name,
        cleanup_dirs=1,
    )


@receiver(post_delete, sender=ProductImage)
def delete_product_image_file(sender, instance, **kwargs):
    """Remove the image file (and empty parent dirs) from disk on ProductImage deletion."""
    if not instance.image or not instance.image.name:
        return
    _delete_file_safely(instance.image.storage, instance.image.name, cleanup_dirs=2)
