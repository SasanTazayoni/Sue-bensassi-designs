"""Shared form helpers."""


class LabelledFieldsMixin:
    """
    Set up a form's fields consistently:

    - a visible label for every listed field (placeholders alone aren't
      enough: they disappear as soon as you type, and many screen readers
      don't announce them as the field's name)
    - an `autocomplete` hint so browsers can fill in names and addresses
    - one CSS class on every field, and optional autofocus

    Used by the checkout (OrderForm) and profile (UserProfileForm) forms.
    """

    field_labels = {}
    field_autocomplete = {}
    field_css_class = ''
    autofocus_field = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name in self.field_labels:
                field.label = self.field_labels[name]
            if name in self.field_autocomplete:
                field.widget.attrs['autocomplete'] = self.field_autocomplete[name]
            if self.field_css_class:
                field.widget.attrs['class'] = self.field_css_class
        if self.autofocus_field:
            self.fields[self.autofocus_field].widget.attrs['autofocus'] = True
