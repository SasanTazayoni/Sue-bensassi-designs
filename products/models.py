from django.core.validators import MinValueValidator
from django.db import models
from cloudinary.models import CloudinaryField


class Category(models.Model):

    class Meta:
        verbose_name_plural = 'Categories'

    name = models.CharField(max_length=200)
    display_name = models.CharField(max_length=200, default='')

    def __str__(self):
        return self.name

    def get_display_name(self):
        return self.display_name


class ActiveProductManager(models.Manager):
    """ Products that are on sale (not soft-deleted). """

    def get_queryset(self):
        return super().get_queryset().filter(is_active=True)


class Product(models.Model):

    class Meta:
        # A fixed order keeps pagination stable (no repeated/skipped items).
        ordering = ['name', 'pk']

    category = models.ForeignKey(
        'Category', null=True, blank=True, on_delete=models.SET_NULL
    )
    name = models.CharField(max_length=200)
    description = models.TextField()
    price = models.DecimalField(max_digits=6, decimal_places=2)
    image = CloudinaryField('image', null=True, blank=True)
    stock = models.IntegerField(default=5, validators=[MinValueValidator(0)])
    # "Deleting" a product sets this to False instead of removing the row,
    # so past orders keep their line items. Reactivate it in the admin.
    is_active = models.BooleanField(default=True, db_index=True)

    # objects comes first so the admin and related lookups see every
    # product; use Product.active for anything shown in the shop.
    objects = models.Manager()
    active = ActiveProductManager()

    def __str__(self):
        return self.name


class FakeItem(models.Model):
    name = models.CharField(max_length=200)

    def __str__(self):
        return self.name
