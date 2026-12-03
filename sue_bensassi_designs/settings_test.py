"""
Settings for running the test suite.

`python manage.py test` uses this automatically (see manage.py), so tests
never touch the database in DATABASE_URL (which may be production), never
call Stripe with real keys, and don't print the log messages that tests
trigger on purpose (Stripe errors, rate limits, 404s...).
"""
from .settings import *  # noqa: F401,F403

# Fast, throwaway in-memory database instead of DATABASE_URL.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

# Tests mock Stripe; fake keys make sure nothing could reach the real API.
STRIPE_PUBLIC_KEY = 'pk_test_tests'
STRIPE_SECRET_KEY = 'sk_test_tests'
STRIPE_WH_SECRET = 'whsec_tests'

# Much faster user creation in tests (never use outside tests).
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

# Silence logging. Tests that check a message is logged use assertLogs,
# which still captures it.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'null': {'class': 'logging.NullHandler'},
    },
    'root': {'handlers': ['null'], 'level': 'CRITICAL'},
    'loggers': {
        name: {'handlers': ['null'], 'level': 'CRITICAL', 'propagate': False}
        for name in ['django', *LOCAL_APPS]
    },
}
