from django.db import models
from django.conf import settings

class Order(models.Model):

    order_id = models.AutoField(primary_key=True)
    user= models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='user_orders')
    total_amount = models.DecimalField(max_digits=12,decimal_places=2)
    ORDER_STATUS = [
        ('PENDING', 'Pending'),
        ('CONFIRMED', 'Confirmed'),
        ('PROCESSING', 'Processing'),
        ('SHIPPED', 'Shipped'),
        ('DELIVERED', 'Delivered'),
        ('CANCELLED', 'Cancelled'),
    ]
    shipping_address=models.ForeignKey('accounts.Address',on_delete=models.PROTECT,related_name='shipping_address')
    order_status=models.CharField(max_length=20,choices=ORDER_STATUS,default='PENDING')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Order {self.order_id} - {self.user.username}"

class Order_item(models.Model):

    order_item_id = models.AutoField(primary_key=True)
    Order= models.ForeignKey( Order, on_delete=models.PROTECT,related_name='items')
    product = models.ForeignKey('products.product',on_delete=models.PROTECT, related_name='items')
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    subtotal = models.DecimalField(max_digits=12,decimal_places=2)

    def __str__(self):
        return f"{self.product.product_name} - Quantity: {self.quantity}"


    

