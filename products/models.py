from django.core.validators import MinValueValidator
from django.db import models
from cloudinary.models import CloudinaryField


class Category(models.Model):

    class Meta:
        verbose_name_plural = 'Categories'

    # The categories under "Notice boards" in the menu. Listed once here so
    # the menu, home page and products page all agree.
    NOTICE_BOARDS = (
        'floral_notice_boards',
        'spots_and_checks_notice_boards',
        'linen_notice_boards',
        'childrens_notice_boards',
        'other_notice_boards',
    )

    # The name used in links (?category=photo_frames). Unique, and read-only
    # in the admin once created, because the menu links point at it.
    # display_name is the label shoppers see and can be changed freely.
    name = models.SlugField(
        max_length=200,
        unique=True,
        help_text=(
            'Used in links, e.g. photo_frames. Lower case letters, numbers '
            "and underscores. It can't be changed later, because the menu "
            'links use it.'
        ),
    )
    display_name = models.CharField(max_length=200, default='')

    def __str__(self):
        return self.name

    @property
    def is_notice_board(self):
        return self.name in self.NOTICE_BOARDS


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
