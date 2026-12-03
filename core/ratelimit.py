"""
Simple per-IP rate limiting for forms that send email (newsletter, contact).

Counters live in the Django cache (the database cache, see settings), so
they are shared by every gunicorn worker.
"""
from django.conf import settings
from django.core.cache import cache


def client_ip(request):
    """
    The visitor's IP address. Behind Heroku's router the real address is
    the last X-Forwarded-For entry (earlier entries can be forged by the
    client), matching ALLAUTH_TRUSTED_PROXY_COUNT.
    """
    trusted_proxies = getattr(settings, 'ALLAUTH_TRUSTED_PROXY_COUNT', 0)
    forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if trusted_proxies and forwarded_for:
        addresses = [a.strip() for a in forwarded_for.split(',') if a.strip()]
        if len(addresses) >= trusted_proxies:
            return addresses[-trusted_proxies]
    return request.META.get('REMOTE_ADDR', '')


def rate_limited(request, scope, limit, period_seconds):
    """
    Count one attempt for this visitor and return True if they are now over
    `limit` attempts in the current `period_seconds` window.
    """
    key = f'ratelimit:{scope}:{client_ip(request)}'
    # add() only sets the key (with its expiry) if it doesn't exist yet.
    cache.add(key, 0, timeout=period_seconds)
    try:
        attempts = cache.incr(key)
    except ValueError:  # expired between add() and incr()
        cache.set(key, 1, timeout=period_seconds)
        attempts = 1
    return attempts > limit
