from functools import wraps
from django.shortcuts import render, redirect, reverse, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.db.models import Q
from django.db.models.functions import Lower
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from .models import Product, Category
from .forms import ProductForm


def superuser_required(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser:
            messages.error(request, 'You do not have permission to do that.')
            return redirect(reverse('home'))
        return view_func(request, *args, **kwargs)
    return wrapper


def all_products(request):
    """
    A view to show all products. This view also handles sorting and searching.
    """

    products = Product.active.all()
    query = None
    categories = None
    sort = None
    direction = None

    if request.GET:
        if 'sort' in request.GET:
            sortkey = request.GET['sort']
            if sortkey not in ('name', 'price', 'category'):
                sortkey = 'name'
            sort = sortkey
            if sortkey == 'name':
                sortkey = 'lower_name'
                products = products.annotate(lower_name=Lower('name'))

            if 'direction' in request.GET:
                direction = request.GET['direction']
                if direction == 'desc':
                    sortkey = f'-{sortkey}'
            # 'pk' breaks ties (e.g. equal prices) so pages stay stable.
            products = products.order_by(sortkey, 'pk')

        if 'category' in request.GET:
            categories = request.GET['category'].split(',')
            products = products.filter(category__name__in=categories)
            categories = Category.objects.filter(name__in=categories)

        if 'q' in request.GET:
            query = request.GET['q']
            if not query:
                messages.error(
                    request,
                    'You did not enter any search criteria.'
                )
                return redirect(reverse('products'))

            queries = (
                Q(name__icontains=query) |
                Q(description__icontains=query)
            )
            products = products.filter(queries)

    current_sorting = f'{sort}_{direction}'

    paginator = Paginator(products, 12)
    page = request.GET.get('page')

    try:
        products = paginator.page(page)
    except PageNotAnInteger:
        page = 1
        products = paginator.page(page)
    except EmptyPage:
        page = paginator.num_pages
        products = paginator.page(page)

    context = {
        'products': products,
        'search_term': query,
        'current_categories': categories,
        'current_sorting': current_sorting,
        'paginator': paginator,
    }

    return render(request, 'products/products.html', context)


def product_detail(request, product_id):
    """ A view to show the details of a product. """

    product = get_object_or_404(Product.active, pk=product_id)

    context = {
        'product': product,
    }

    return render(request, 'products/product_detail.html', context)


@login_required
@superuser_required
def add_product(request):
    """ Add a product to the store. """

    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save()
            messages.success(request, 'Successfully added the product!')
            return redirect(reverse('product_detail', args=[product.id]))
        else:
            messages.error(
                request,
                'Failed to add product. Please ensure the form is valid.'
            )
    else:
        form = ProductForm()

    template = 'products/add_product.html'
    context = {
        'form': form,
    }

    return render(request, template, context)


@login_required
@superuser_required
def edit_product(request, product_id):
    """ Edit a product in the store. """

    product = get_object_or_404(Product, pk=product_id)

    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            form.save()
            messages.success(request, 'Updated the product details!')
            return redirect(reverse('product_detail', args=[product.id]))
        else:
            messages.error(
                request,
                'Failed to update the product details. Please ensure the '
                'form is valid.'
            )
    else:
        form = ProductForm(instance=product)
        messages.warning(request, f'You are editing {product.name}')

    template = 'products/edit_product.html'
    context = {
        'form': form,
        'product': product,
    }

    return render(request, template, context)


@require_POST
@login_required
@superuser_required
def delete_product(request, product_id):
    """
    Remove a product from the store.

    POST only, so a link or image on another site can't trigger it (GET
    requests have no CSRF protection). The product is soft-deleted: it is
    hidden from the shop but kept, so past orders keep their line items.
    Reactivate it from the Django admin.
    """

    product = get_object_or_404(Product.active, pk=product_id)
    product.is_active = False
    product.save(update_fields=['is_active'])
    messages.success(request, 'Product removed!')
    return redirect(reverse('products'))
