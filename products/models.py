from django.db import models

class Category(models.Model):

    category_id = models.AutoField(primary_key= True )
    category_name = models.CharField(max_length=100,unique=True)
    category_description=models.TextField(blank=True , null= True)
    created_at = models.DateTimeField(auto_now_add = True)
    is_active = models.BooleanField(default = True)

    def __str__(self):

        return f"{self.category_id} - {self.category_name} - {self.category_description} - {self.created_at} - {self.is_active}"

class Product(models.Model):

    product_id = models.AutoField(primary_key = True)
    product_name = models.CharField(max_length = 100 , unique =True)
    product_brand = models.CharField(max_length = 150)
    product_description = models.TextField(blank = True , null = True)
    product_price = models.DecimalField(max_digits = 20 , decimal_places = 2)
    product_stock = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at= models.DateTimeField(auto_now_add = True)
    product_updated_at = models.DateTimeField(auto_now=True)
    product_category = models.ForeignKey(Category,on_delete=models.PROTECT,related_name='products')

    def __str__(self):
        return f"{self.product_name} - {self.product_stock} - {self.product_updated_at}"

    

