from django.db import models

class Payment(models.Model):

    PAYMENT_METHODS = [
        ('UPI', 'UPI'),
        ('CARD', 'Card'),
        ('NET_BANKING', 'Net Banking'),
        ('COD', 'Cash on Delivery'),
        ('RAZORPAY', 'Razorpay'),
    ]

    PAYMENT_STATUS = [
        ('PENDING', 'Pending'),
        ('SUCCESS', 'Success'),
        ('FAILED', 'Failed'),
        ('REFUNDED', 'Refunded'),
    ]

    payment_id = models.AutoField(primary_key=True)
    order = models.ForeignKey('orders.Order',on_delete=models.PROTECT,related_name='payments')
    payment_method = models.CharField(max_length=20,choices=PAYMENT_METHODS)
    amount = models.DecimalField(max_digits=12,decimal_places=2)
    payment_status = models.CharField(max_length=20,choices=PAYMENT_STATUS,default='PENDING')
    transaction_id = models.CharField(max_length=100,unique=True,null=True,blank=True)
    razorpay_order_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    razorpay_payment_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    razorpay_signature = models.CharField(max_length=255, null=True, blank=True)
    failure_reason = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Payment {self.payment_id} - {self.payment_status}"
