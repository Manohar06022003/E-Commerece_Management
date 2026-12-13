from django import forms

from .models import Category, Product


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
