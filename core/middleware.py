"""
Delete expired rows from the database cache.

The rate limits (contact form, newsletter, and allauth's login, sign-up and
password reset limits) keep visitors' IP addresses in the cache for up to an
hour. Django's database cache only removes expired rows once the table holds
more than 300 entries, which on a small site could mean never. The privacy
policy promises IP addresses are deleted after about an hour, so this
removes expired rows every few minutes while the site is in use.
"""
import logging
import time

from django.conf import settings
from django.db import DatabaseError, connection
from django.utils import timezone

logger = logging.getLogger(__name__)

DATABASE_CACHE = 'django.core.cache.backends.db.DatabaseCache'
CLEANUP_EVERY_SECONDS = 10 * 60

# Per worker process; each one tidies up at most every CLEANUP_EVERY_SECONDS.
_last_cleanup = None


def delete_expired_cache_entries():
    """ Remove expired rows from the database cache. Returns how many. """
    config = settings.CACHES['default']
    if config['BACKEND'] != DATABASE_CACHE:
        return 0
    table = connection.ops.quote_name(config['LOCATION'])
    expires = connection.ops.quote_name('expires')
    now = connection.ops.adapt_datetimefield_value(
        timezone.now().replace(microsecond=0))
    with connection.cursor() as cursor:
        cursor.execute(f'DELETE FROM {table} WHERE {expires} < %s', [now])
        return cursor.rowcount


class ExpiredCacheCleanupMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        global _last_cleanup  # pylint: disable=global-statement
        now = time.monotonic()
        if _last_cleanup is None or now - _last_cleanup >= CLEANUP_EVERY_SECONDS:
            _last_cleanup = now
            try:
                delete_expired_cache_entries()
            except DatabaseError:
                # Never break a page over housekeeping.
                logger.exception('Could not delete expired cache entries')
        return response
