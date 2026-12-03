"""
Messages shown to shoppers by the cart views. Kept here so the views and
tests share one copy: rewording a message is a one-line change.
"""

INVALID_QUANTITY = 'Invalid quantity.'
QUANTITY_TOO_LOW = 'Quantity must be greater than zero.'
ADDED = '{quantity} {name} added to your cart.'
QUANTITY_UPDATED = '{name} quantity updated to {quantity}.'
ONLY_SOME_LEFT = 'Error: {name} has only {stock} units left.'
ONLY_SOME_LEFT_IN_CART = (
    'Error: {name} has only {stock} units left. '
    'You currently have {in_cart} in your cart.'
)
REMOVED = '{name} removed from your cart.'
NOT_IN_CART = '{name} is not in your cart.'
