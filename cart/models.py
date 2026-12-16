from django.conf import settings
from django.db import models
from django.db.models import Q


class Cart(models.Model):

    cart_id = models.AutoField(primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True)
    user_id = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='carts',
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cart {self.cart_id} - {self.user_id.username}"


class Cart_item(models.Model):

    cart_item_id = models.AutoField(primary_key=True)
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    cart_product = models.ForeignKey(
        'products.Product',
        on_delete=models.PROTECT,
        related_name='cart_items',
    )
    quantity = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-added_at', '-cart_item_id']
        constraints = [
            models.UniqueConstraint(
                fields=['cart', 'cart_product'],
                name='unique_product_per_cart',
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name='cart_item_quantity_gte_1',
            ),
        ]

    def __str__(self):
        return f"{self.cart_product.product_name} - Quantity : {self.quantity}"







