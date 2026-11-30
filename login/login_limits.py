"""Fixed-window password-login limits shared across web and JWT workers."""

import unicodedata

from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import salted_hmac


class LoginThrottled(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class LoginUnavailable(Exception):
    pass


def _account_key(username):
    identity = unicodedata.normalize('NFKC', str(username or '')[:300]).strip().casefold()
    return 'login:account:' + salted_hmac('password-login-account', identity, algorithm='sha256').hexdigest()


def check_login_attempt(request, username):
    window = int(getattr(settings, 'LOGIN_RATE_WINDOW', 300))
    limits = (int(getattr(settings, 'LOGIN_ACCOUNT_LIMIT', 10)), int(getattr(settings, 'LOGIN_IP_LIMIT', 60)))
    if window <= 0 or min(limits) <= 0:
        raise LoginUnavailable()
    # Forwarded headers are not trusted here; the edge limiter uses the client IP.
    ip = request.META.get('REMOTE_ADDR', '') if request is not None else ''
    source_key = 'login:source:' + salted_hmac('password-login-source', ip, algorithm='sha256').hexdigest()
    try:
        for key, limit in zip((_account_key(username), source_key), limits):
            if cache.add(key, 1, timeout=window):
                count = 1
            else:
                try:
                    count = cache.incr(key)
                except ValueError:
                    # The fixed window may expire between add and incr.
                    count = 1 if cache.add(key, 1, timeout=window) else cache.incr(key)
            if count > limit:
                raise LoginThrottled(window)
    except LoginThrottled:
        raise
    except Exception:
        # No credential validation while the shared limiting backend is unavailable.
        raise LoginUnavailable() from None


def login_succeeded(username):
    try:
        cache.delete(_account_key(username))
    except Exception:
        # Do not turn successful authentication into an apparent failure.
        pass
