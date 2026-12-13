from django import forms
from django.contrib.auth import get_user_model

from orders.models import Order
from payments.models import Payment
from products.models import Category, Product

User = get_user_model()


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['category_name', 'category_description', 'is_active']
        widgets = {
            'category_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Electronics',
            }),
            'category_description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Short description of this category',
            }),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            'product_name',
            'product_brand',
            'product_category',
            'product_price',
            'product_stock',
            'product_description',
            'is_active',
        ]
        widgets = {
            'product_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Wireless Mechanical Keyboard',
            }),
            'product_brand': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Logitech',
            }),
            'product_category': forms.Select(attrs={'class': 'form-select'}),
            'product_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': '0.00',
            }),
            'product_stock': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'placeholder': '0',
            }),
            'product_description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Product specifications and highlights',
            }),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class OrderStatusForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ['order_status']
        widgets = {
            'order_status': forms.Select(attrs={'class': 'form-select'}),
        }


class PaymentStatusForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['payment_status']
        widgets = {
            'payment_status': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        }


class AdminProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['username', 'email', 'phone_number']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'phone_number': forms.TextInput(attrs={
                'class': 'form-control',
                'maxlength': '10',
                'placeholder': '10-digit mobile number',
            }),
        }

    def clean_phone_number(self):
        phone = self.cleaned_data.get('phone_number')
        if not phone:
            return None
        phone = phone.strip()
        if not phone.isdigit() or len(phone) != 10:
            raise forms.ValidationError('Enter a valid 10-digit phone number.')
        return phone


class SystemSettingsForm(forms.Form):
    low_stock_threshold = forms.IntegerField(
        min_value=0,
        max_value=1000,
        label='Low Stock Alert Threshold',
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
        help_text='Products with stock at or below this quantity are flagged as Low Stock.',
    )
