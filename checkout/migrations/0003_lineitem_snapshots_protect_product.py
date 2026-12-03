"""
Order history integrity:

- OrderLineItem gets product_name and unit_price, snapshotted at purchase,
  so editing a product no longer changes past receipts. Existing rows are
  backfilled from what was actually paid (lineitem_total / quantity).
- OrderLineItem.product becomes PROTECT, so deleting a product can no
  longer delete order history.
- lineitem_total can hold larger values (max_digits 6 -> 10).
- Orders are listed newest first by default.

Written by hand (not makemigrations) so the new required columns are
filled in for existing rows before they are made NOT NULL.
"""
from decimal import Decimal

import django.db.models.deletion
from django.db import migrations, models


def backfill_snapshots(apps, schema_editor):
    OrderLineItem = apps.get_model('checkout', 'OrderLineItem')
    for item in OrderLineItem.objects.select_related('product').iterator():
        item.product_name = item.product.name
        if item.quantity:
            item.unit_price = (
                item.lineitem_total / item.quantity
            ).quantize(Decimal('0.01'))
        else:
            item.unit_price = item.product.price
        item.save(update_fields=['product_name', 'unit_price'])


class Migration(migrations.Migration):

    dependencies = [
        ('checkout', '0002_alter_order_order_number_alter_order_stripe_pid'),
        ('products', '0001_initial'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='order',
            options={'ordering': ['-date']},
        ),
        migrations.AlterField(
            model_name='orderlineitem',
            name='lineitem_total',
            field=models.DecimalField(
                decimal_places=2, editable=False, max_digits=10
            ),
        ),
        # Added as nullable / with a temporary default, backfilled, then
        # tightened to match the model.
        migrations.AddField(
            model_name='orderlineitem',
            name='product_name',
            field=models.CharField(default='', editable=False, max_length=200),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='orderlineitem',
            name='unit_price',
            field=models.DecimalField(
                decimal_places=2, editable=False, max_digits=6, null=True
            ),
        ),
        migrations.RunPython(backfill_snapshots, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='orderlineitem',
            name='unit_price',
            field=models.DecimalField(
                decimal_places=2, editable=False, max_digits=6
            ),
        ),
        migrations.AlterField(
            model_name='orderlineitem',
            name='product',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                to='products.product',
            ),
        ),
    ]
