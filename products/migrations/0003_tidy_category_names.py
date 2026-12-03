"""
Make every Category.name a valid, unique slug, ready for 0004 to add the
unique constraint. Existing names (floral_notice_boards, photo_frames, ...)
are already valid and unique, so normally this changes nothing.

Kept separate from 0004: on PostgreSQL, updating rows and then altering the
same table in one transaction can fail with "pending trigger events".
"""
from django.db import migrations
from django.utils.text import slugify


def tidy_category_names(apps, schema_editor):
    Category = apps.get_model('products', 'Category')
    taken = set()
    for category in Category.objects.order_by('pk'):
        base = slugify(category.name).replace('-', '_')[:190]
        base = base or f'category_{category.pk}'
        name, number = base, 2
        while name in taken:
            name = f'{base}_{number}'
            number += 1
        taken.add(name)
        if name != category.name:
            category.name = name
            category.save(update_fields=['name'])


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0002_alter_product_options_product_is_active'),
    ]

    operations = [
        migrations.RunPython(tidy_category_names, migrations.RunPython.noop),
    ]
