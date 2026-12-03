from django.shortcuts import (
    render,
    redirect,
    reverse,
    get_object_or_404,
    HttpResponse
)
from django.contrib import messages
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from products.models import Product
from . import user_messages as msg


def _safe_redirect_url(request, url):
    """
    Return url if it points back to this site, otherwise the products page.
    Stops redirect_url being used to send shoppers to another website.
    """

    if url and url_has_allowed_host_and_scheme(
        url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return url
    return reverse('products')


def view_cart(request):
    """ A view that renders the contents of the cart. """

    return render(request, 'cart/cart.html')


def add_to_cart(request, item_id):
    """ Add a quantity of the specified product to the shopping cart. """

    product = get_object_or_404(Product.active, pk=item_id)
    redirect_url = _safe_redirect_url(
        request, request.POST.get('redirect_url')
    )
    try:
        quantity = int(request.POST.get('quantity'))
    except (TypeError, ValueError):
        messages.error(request, msg.INVALID_QUANTITY)
        return redirect(redirect_url)

    # Without this, a negative quantity lowers the cart total and
    # increases stock at checkout.
    if quantity < 1:
        messages.error(request, msg.QUANTITY_TOO_LOW)
        return redirect(redirect_url)

    cart = request.session.get('cart', {})

    if item_id in cart:
        if product.stock >= cart[item_id] + quantity:
            cart[item_id] += quantity
            messages.info(request, msg.ADDED.format(
                quantity=quantity, name=product.name))
        else:
            messages.error(request, msg.ONLY_SOME_LEFT_IN_CART.format(
                name=product.name, stock=product.stock,
                in_cart=cart[item_id]))
    else:
        if quantity <= product.stock:
            cart[item_id] = quantity
            messages.info(request, msg.ADDED.format(
                quantity=quantity, name=product.name))
        else:
            messages.error(request, msg.ONLY_SOME_LEFT.format(
                name=product.name, stock=product.stock))

    request.session['cart'] = cart
    # redirect_url is the page's full path, so it already keeps the
    # search, category, sort and page.
    return redirect(redirect_url)


def adjust_cart(request, item_id):
    """
    Adjust the quantity of the specified product to the specified amount.
    """

    product = get_object_or_404(Product.active, pk=item_id)
    try:
        quantity = int(request.POST.get('quantity'))
    except (TypeError, ValueError):
        messages.error(request, msg.INVALID_QUANTITY)
        return redirect(reverse('view_cart'))
    cart = request.session.get('cart', {})

    if quantity > 0:
        if quantity <= product.stock:
            cart[item_id] = quantity
            messages.info(request, msg.QUANTITY_UPDATED.format(
                name=product.name, quantity=quantity))
        else:
            cart[item_id] = product.stock
            messages.error(request, msg.ONLY_SOME_LEFT.format(
                name=product.name, stock=product.stock))
    else:
        messages.error(request, msg.QUANTITY_TOO_LOW)

    request.session['cart'] = cart
    return redirect(reverse('view_cart'))


@require_POST
def remove_from_cart(request, item_id):
    """
    Remove the specified product from the cart. Works even if the product
    no longer exists, so a stale cart entry can always be cleared.
    """

    product = Product.objects.filter(pk=item_id).first() \
        if str(item_id).isdigit() else None
    name = product.name if product else 'That item'
    cart = request.session.get('cart', {})

    if item_id in cart:
        del cart[item_id]
        messages.info(request, msg.REMOVED.format(name=name))
    else:
        messages.error(request, msg.NOT_IN_CART.format(name=name))

    request.session['cart'] = cart
    return HttpResponse(status=200)
