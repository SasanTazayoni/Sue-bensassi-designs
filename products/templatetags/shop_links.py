"""Links to the products page, built in one place."""
from urllib.parse import urlencode

from django import template
from django.urls import reverse

from products.models import Category

register = template.Library()


@register.simple_tag
def notice_boards_url():
    """ The products page showing every notice board category. """
    query = urlencode({'category': ','.join(Category.NOTICE_BOARDS)},
                      safe=',')
    return f"{reverse('products')}?{query}"


@register.simple_tag(takes_context=True)
def page_url(context, number):
    """
    The current products URL (search, categories, sort) on another page.
    Every value is URL-encoded, so a search like "pens & pencils" or "#1"
    survives the trip.
    """
    query = context['request'].GET.copy()
    query['page'] = number
    return f'?{query.urlencode()}'
