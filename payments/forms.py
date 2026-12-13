from django import forms

from .models import Payment


class PaymentStatusForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['payment_status']
        widgets = {
            'payment_status': forms.Select(attrs={'class': 'form-select form-select-sm'}),
        }
