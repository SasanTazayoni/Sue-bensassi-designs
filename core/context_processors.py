from django.conf import settings


def contact_details(request):
    """ The shop's phone number, set once in settings.CONTACT_PHONE. """
    return {'contact_phone': settings.CONTACT_PHONE}
