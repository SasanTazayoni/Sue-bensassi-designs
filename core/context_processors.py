from django.conf import settings


def contact_details(request):
    """
    The shop's phone number and postal address, set once in settings
    (CONTACT_PHONE, CONTACT_ADDRESS).
    """
    return {
        'contact_phone': settings.CONTACT_PHONE,
        'contact_address': settings.CONTACT_ADDRESS,
    }
