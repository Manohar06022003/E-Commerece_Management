import os

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, UnidentifiedImageError

from .models import Category, Product

MIN_PRODUCT_IMAGES = 2
MAX_PRODUCT_IMAGES = 10
MAX_IMAGE_FILE_SIZE = 10 * 1024 * 1024  # 10 MB per image
ALLOWED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_PILLOW_FORMATS = {'JPEG', 'PNG', 'WEBP'}


class MultipleImageInput(forms.ClearableFileInput):
    """File input widget allowing selection of multiple product images."""

    allow_multiple_selected = True


def validate_product_image_file(uploaded_file):
    """Validate that an uploaded file is a real JPG/JPEG/PNG/WEBP image via Pillow."""
    safe_name = os.path.basename(getattr(uploaded_file, 'name', '') or 'image')
    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(
            f'"{safe_name}" has an unsupported format. Allowed types: JPG, JPEG, PNG, WEBP.'
        )

    file_size = getattr(uploaded_file, 'size', None)
    if file_size is not None and file_size <= 0:
        raise ValidationError(f'"{safe_name}" is an empty file.')
    if file_size is not None and file_size > MAX_IMAGE_FILE_SIZE:
        raise ValidationError(f'"{safe_name}" exceeds the 10 MB file size limit.')

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as img:
            detected_format = (img.format or '').upper()
            if detected_format not in ALLOWED_PILLOW_FORMATS:
                raise ValidationError(
                    f'"{safe_name}" is not a valid JPG, PNG, or WEBP image.'
                )
            img.verify()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ValidationError(
            f'"{safe_name}" is not a valid image file or appears to be corrupted.'
        )
    finally:
        try:
            uploaded_file.seek(0)
        except (AttributeError, OSError, ValueError):
            pass


def validate_uploaded_image_list(uploaded_files):
    """Validate every uploaded file in a list and return collected error messages."""
    errors = []
    for uploaded_file in uploaded_files:
        try:
            validate_product_image_file(uploaded_file)
        except ValidationError as exc:
            errors.extend(exc.messages)
    return errors


def parse_delete_image_ids(raw_values):
    """Parse a list of submitted image ID strings into a deduplicated set of ints."""
    ids = set()
    for val in raw_values:
        val_str = str(val).strip()
        if val_str.isdigit():
            ids.add(int(val_str))
    return ids


class CategoryForm(forms.ModelForm):
    remove_image = forms.BooleanField(
        required=False,
        label='Remove current image',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    class Meta:
        model = Category
        fields = ['category_name', 'category_description', 'category_image', 'is_active']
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
            'category_image': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp',
            }),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_category_image(self):
        image = self.cleaned_data.get('category_image')
        if image and isinstance(image, UploadedFile):
            validate_product_image_file(image)
        return image

    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.cleaned_data.get('remove_image') and not self.files.get('category_image'):
            instance.category_image = None
        if commit:
            instance.save()
        return instance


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


class ProductSearchForm(forms.Form):
    SORT_CHOICES = [
        ('newest', 'Newest'),
        ('price_asc', 'Price: Low to High'),
        ('price_desc', 'Price: High to Low'),
        ('name', 'Name: A to Z'),
    ]
    STOCK_CHOICES = [
        ('', 'All Availability'),
        ('in', 'In Stock Only'),
    ]

    q = forms.CharField(
        required=False,
        max_length=100,
        strip=True,
    )
    sort = forms.ChoiceField(
        required=False,
        choices=SORT_CHOICES,
        initial='newest',
    )
    stock = forms.ChoiceField(
        required=False,
        choices=STOCK_CHOICES,
        initial='',
    )
