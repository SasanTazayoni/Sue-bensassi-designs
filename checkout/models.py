import uuid
from django.db import models
from django.db.models import Sum
from products.models import Product
from profiles.models import UserProfile


class Order(models.Model):

    class Meta:
        ordering = ['-date']
        constraints = [
            # One order per Stripe payment: the checkout POST and the webhook
            # can both try to create it, but only one row can exist. Blank
            # (e.g. orders added by hand in the admin) is allowed to repeat.
            models.UniqueConstraint(
                fields=['stripe_pid'],
                condition=~models.Q(stripe_pid=''),
                name='unique_order_stripe_pid',
            ),
        ]

    order_number = models.CharField(max_length=32, null=False, editable=False, db_index=True)
    user_profile = models.ForeignKey(
        UserProfile, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='orders'
    )
    full_name = models.CharField(max_length=50, null=False, blank=False)
    email = models.EmailField(max_length=100, null=False, blank=False)
    phone_number = models.CharField(max_length=20, null=False, blank=False)
    postcode = models.CharField(max_length=20, null=False, blank=False)
    town_or_city = models.CharField(max_length=40, null=False, blank=False)
    street_address1 = models.CharField(max_length=80, null=False, blank=False)
    street_address2 = models.CharField(max_length=80, null=True, blank=True)
    county = models.CharField(max_length=80, null=True, blank=True)
    date = models.DateTimeField(auto_now_add=True)
    grand_total = models.DecimalField(
        max_digits=10, decimal_places=2, null=False, default=0
    )
    original_cart = models.TextField(null=False, blank=False, default='')
    stripe_pid = models.CharField(
        max_length=254, null=False, blank=False, default='', db_index=True
    )

    def _generate_order_number(self):
        """ Generate a random, unique order number using UUID. """

        return uuid.uuid4().hex.upper()

    def update_total(self):
        """ Update grand total each time a line item is added. """

        self.grand_total = (
            self.lineitems.aggregate(Sum('lineitem_total'))[
                'lineitem_total__sum'] or 0
        )
        self.save()

    def save(self, *args, **kwargs):
        """
        Override the original save method to set the order number
        if it hasn't been set already.
        """

        if not self.order_number:
            self.order_number = self._generate_order_number()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.order_number


class OrderLineItem(models.Model):
    order = models.ForeignKey(
        Order, null=False, blank=False,
        on_delete=models.CASCADE, related_name='lineitems'
    )
    # PROTECT: a product that has been ordered can't be deleted, so order
    # history can't be wiped. The shop soft-deletes via Product.is_active.
    product = models.ForeignKey(
        Product, null=False, blank=False, on_delete=models.PROTECT
    )
    quantity = models.IntegerField(null=False, blank=False, default=0)
    # Snapshots taken when the line item is first saved, so editing the
    # product later doesn't change past receipts.
    product_name = models.CharField(max_length=200, editable=False)
    unit_price = models.DecimalField(
        max_digits=6, decimal_places=2, editable=False
    )
    lineitem_total = models.DecimalField(
        max_digits=10, decimal_places=2, null=False, blank=False, editable=False
    )

    def save(self, *args, **kwargs):
        """
        Snapshot the product's name and price on first save, then set the
        line total from the snapshot (the order total is updated by the
        post_save signal).
        """

        if not self.product_name:
            self.product_name = self.product.name
        if self.unit_price is None:
            self.unit_price = self.product.price
        self.lineitem_total = self.unit_price * self.quantity
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.product_name} on order {self.order.order_number}'
