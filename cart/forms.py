from django import forms

MAX_QTY_PER_LINE = 10


class CartAddForm(forms.Form):
    quantity = forms.IntegerField(
        min_value=1,
        max_value=MAX_QTY_PER_LINE,
        initial=1,
        error_messages={
            'min_value': 'Quantity must be at least 1.',
            'max_value': f'You can add at most {MAX_QTY_PER_LINE} units at a time.',
            'invalid': 'Enter a valid whole number for quantity.',
        },
    )


class CartUpdateForm(forms.Form):
    quantity = forms.IntegerField(
        min_value=0,
        max_value=MAX_QTY_PER_LINE,
        error_messages={
            'min_value': 'Quantity cannot be negative.',
            'max_value': f'You can hold at most {MAX_QTY_PER_LINE} units per item.',
            'invalid': 'Enter a valid whole number for quantity.',
        },
    )
