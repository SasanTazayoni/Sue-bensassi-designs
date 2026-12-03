from django import forms

from core.forms import LabelledFieldsMixin
from .models import UserProfile


class UserProfileForm(LabelledFieldsMixin, forms.ModelForm):
    class Meta:
        model = UserProfile
        exclude = ('user',)

    field_labels = {
        'default_phone_number': 'Phone Number',
        'default_street_address1': 'Street Address 1',
        'default_street_address2': 'Street Address 2',
        'default_town_or_city': 'Town or City',
        'default_postcode': 'Postal Code',
        'default_county': 'County, State or Locality',
    }
    field_autocomplete = {
        'default_phone_number': 'tel',
        'default_street_address1': 'address-line1',
        'default_street_address2': 'address-line2',
        'default_town_or_city': 'address-level2',
        'default_postcode': 'postal-code',
        'default_county': 'address-level1',
    }
    field_css_class = 'profile-form-input'
    autofocus_field = 'default_phone_number'
