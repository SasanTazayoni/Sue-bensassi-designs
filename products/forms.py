from django import forms
from .widgets import CustomClearableFileInput
from .models import Product, Category


class ProductForm(forms.ModelForm):

    class Meta:
        model = Product
        # is_active is managed by delete (soft delete) and the Django admin.
        exclude = ('is_active',)

    image = forms.ImageField(
                label='Image',
                required=False,
                widget=CustomClearableFileInput
            )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        categories = Category.objects.all()
        display_names = [(c.id, c.get_display_name()) for c in categories]

        self.fields['category'].choices = display_names
        # No extra CSS classes: crispy-forms adds Bootstrap's own field
        # classes. (The old 'rounded-5' did nothing in Bootstrap 4 but makes
        # pill-shaped fields in Bootstrap 5.)
