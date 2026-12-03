from django.shortcuts import render
from products.models import FakeItem


def handler404(request, exception):
    """
    Custom view to handle 404 errors. Must return status 404: a 200 here
    tells search engines and monitoring that missing pages exist.
    """

    random_fake_item = FakeItem.objects.order_by('?').first()
    context = {
        'random_fake_item': random_fake_item,
    }
    return render(request, 'errors/404.html', context=context, status=404)


def handler500(request):  # pragma: no cover
    """ Error Handler 500 - Internal server error. """

    return render(request, "errors/500.html", status=500)
