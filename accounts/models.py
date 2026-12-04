from django.db import models
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):

    user_id = models.AutoField(primary_key = True)
    email = models.EmailField(unique=True)
    phone_number = models.CharField(max_length=10 , unique=True,null=True,blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    def __str__(self):
        return f"{self.user_id} -{self.username} - {self.email} - {self.phone_number}"

class Address(models.Model):

    address_id = models.AutoField(primary_key=True)
    user = models.ForeignKey(User,on_delete=models.PROTECT,related_name='addresses')
    ADDRESS_TYPE = [('HOME', 'HOME'), ('WORK', 'WORK'), ('OTHERS' , 'OTHERS')]
    address_type = models.CharField(max_length = 10 ,
                                    choices =ADDRESS_TYPE,
                                    default = 'HOME') 
    door_no = models.CharField(max_length=10)
    street = models.CharField(max_length=100)
    city = models.CharField(max_length=50)
    state = models.CharField(max_length=50)
    pincode = models.CharField(max_length=6)
    created_at = models.DateTimeField(auto_now_add=True)
    is_default = models.BooleanField(default = False)

    def __str__(self):
        return f"{self.user.username} - {self.address_id} -  {self.address_type} - {self.door_no} - {self.street} - {self.city} - {self.state} - {self.pincode}"

    



