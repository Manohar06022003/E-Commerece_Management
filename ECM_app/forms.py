from django import forms
from django.contrib.auth import get_user_model

from payments.models import Payment

User = get_user_model()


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
