from django import forms

from core.forms import LabelledFieldsMixin
from .models import Order


class OrderForm(LabelledFieldsMixin, forms.ModelForm):
    class Meta:
        model = Order
        fields = ('full_name', 'email', 'phone_number',
                  'street_address1', 'street_address2',
                  'town_or_city', 'postcode', 'county',)

    field_labels = {
        'full_name': 'Full Name',
        'email': 'Email Address',
        'phone_number': 'Phone Number',
        'street_address1': 'Street Address 1',
        'street_address2': 'Street Address 2',
        'town_or_city': 'Town or City',
        'postcode': 'Postal Code',
        'county': 'County, State or Locality',
    }
    field_autocomplete = {
        'full_name': 'name',
        'email': 'email',
        'phone_number': 'tel',
        'street_address1': 'address-line1',
        'street_address2': 'address-line2',
        'town_or_city': 'address-level2',
        'postcode': 'postal-code',
        'county': 'address-level1',
    }
    field_css_class = 'stripe-style-input'
    autofocus_field = 'full_name'
