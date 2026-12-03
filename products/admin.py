from django.contrib import admin
from .models import Product, Category, FakeItem


class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'category',
        'price',
        'stock',
        'is_active',
        'image',
    )
    # Untick is_active to hide a product; tick it to bring a removed one back.
    list_editable = ('is_active',)
    list_filter = ('is_active', 'category')

    ordering = ('name',)


class CategoryAdmin(admin.ModelAdmin):
    list_display = (
        'display_name',
        'name',
    )

    def get_readonly_fields(self, request, obj=None):
        # The name is in the menu links, so changing it would break them.
        # Change display_name to rename a category for shoppers.
        return ('name',) if obj else ()


class FakeItemAdmin(admin.ModelAdmin):
    list_display = ('name',)


admin.site.register(Product, ProductAdmin)
admin.site.register(Category, CategoryAdmin)
admin.site.register(FakeItem, FakeItemAdmin)
