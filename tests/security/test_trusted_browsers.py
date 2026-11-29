from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from django.contrib.auth import get_user
from django.test import Client
from django.utils import timezone
from social_django.models import UserSocialAuth

from login import security
from login.models import TrustedBrowser
from tests.security.test_identity_two_factor import BASE, account, authenticated, enable, otp, web  # noqa: F401

pytestmark = pytest.mark.django_db
CHALLENGE = BASE + '2fa/confirmar/'
REVOKE = BASE + 'navegadores/revogar/'
COOKIE = security.TRUSTED_BROWSER_COOKIE


def password_login(client, user, password='LocalPassword!123'):
    return client.post('/login/', {'username': user.username, 'password': password})


def remember(client, user, code):
    assert password_login(client, user).url == CHALLENGE
    return client.post(CHALLENGE, {'code': code, 'trust_browser': 'on'}, HTTP_USER_AGENT='Test Browser')


def logged_out(client):
    # Django's test helper clears all cookies; the real logout only clears the session.
    cookies = client.cookies.copy()
    client.logout()
    client.cookies = cookies


def test_trusted_browser_skips_login_otp_but_not_sensitive_action_verification():
    user = account()
    secret = enable(user)
    client = Client()
    response = remember(client, user, otp(secret))
    cookie = response.cookies[COOKIE]
    browser = TrustedBrowser.objects.get(user=user)
    assert cookie['secure'] and cookie['httponly'] and cookie['samesite'] == 'Lax'
    assert cookie['path'] == '/' and not cookie['domain']
    assert int(cookie['max-age']) == 30 * 86400
    assert browser.token_digest == security.browser_digest(cookie.value)
    assert cookie.value not in str(browser.__dict__)
    expiry = browser.expires_at
    logged_out(client)
    assert password_login(client, user).url == '/'
    assert get_user(client).pk == user.pk
    assert client.session['mfa_version'] == user.security_version
    assert client.session['mfa_verified_at'] == 0
    assert client.post(BASE + '2fa/gerenciar/', {'action': 'disable'}).url == BASE + 'confirmar-identidade/'
    assert client.post(REVOKE, {'browser': 'all'}).url == BASE + 'confirmar-identidade/'
    browser.refresh_from_db()
    assert browser.expires_at == expiry
    assert browser.last_used_at >= browser.created_at
    overview = client.get(BASE)
    assert 'Este navegador' in overview.content.decode()
    assert 'Test Browser' in overview.content.decode()
    logged_out(client)
    assert password_login(client, user, password='incorrect').status_code == 200
    assert get_user(client).is_anonymous


def test_opt_in_only_after_successful_factor_and_no_trust_from_new_browser():
    user = account()
    enable(user)
    client = Client()
    password_login(client, user)
    assert client.post(CHALLENGE, {'code': 'invalid', 'trust_browser': 'on'}).status_code == 200
    assert not TrustedBrowser.objects.exists() and COOKIE not in client.cookies
    # A recovery code is also an acceptable second factor, including after a failed attempt.
    from login.models import TwoFactorDevice
    TwoFactorDevice.objects.filter(user=user).update(locked_until=None)
    code = security.generate_recovery_codes(user)[0]
    client.post(CHALLENGE, {'code': code})
    assert not TrustedBrowser.objects.exists()
    logged_out(client)
    assert password_login(client, user).url == CHALLENGE
    code = security.generate_recovery_codes(user)[0]
    client.post(CHALLENGE, {'code': code, 'trust_browser': 'on'})
    assert TrustedBrowser.objects.count() == 1
    assert password_login(Client(), user).url == CHALLENGE


@pytest.mark.parametrize('invalid', ['expired', 'revoked', 'password', 'security', 'tampered', 'other-account'])
def test_invalid_trust_requires_second_factor(invalid):
    user = account()
    secret = enable(user)
    client = Client()
    remember(client, user, otp(secret))
    password = 'LocalPassword!123'
    if invalid == 'expired':
        TrustedBrowser.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    elif invalid == 'revoked':
        TrustedBrowser.objects.all().delete()
    elif invalid == 'password':
        password = 'NewPassword!123'
        user.set_password(password)
        user.save()
    elif invalid == 'security':
        security.security_changed(user)
        assert not TrustedBrowser.objects.exists()
    elif invalid == 'tampered':
        client.cookies[COOKIE] = 'a' * 43
    else:
        user = account(username='other', email='other@example.com')
        enable(user)
    logged_out(client)
    assert password_login(client, user, password).url == CHALLENGE
    assert get_user(client).is_anonymous


def test_revocation_is_scoped_post_only_and_csrf_protected():
    user = account()
    secret = enable(user)
    client = Client()
    remember(client, user, otp(secret))
    browser = TrustedBrowser.objects.get()
    other = account(username='other', email='other@example.com')
    assert authenticated(other).post(REVOKE, {'browser': browser.pk}).status_code == 302
    assert TrustedBrowser.objects.filter(pk=browser.pk).exists()
    assert client.get(REVOKE).status_code == 405
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.cookies = client.cookies.copy()
    assert csrf_client.post(REVOKE, {'browser': 'all'}).status_code == 403
    assert client.post(REVOKE, {'browser': browser.pk}).status_code == 302
    assert not TrustedBrowser.objects.exists()
    assert client.cookies[COOKIE].value == ''


def test_revoke_all_and_no_cross_account_disclosure():
    user = account()
    enable(user)
    codes = security.generate_recovery_codes(user)
    first, second = Client(), Client()
    remember(first, user, codes[0])
    remember(second, user, codes[1])
    other = account(username='other', email='other@example.com')
    assert not authenticated(other).get(BASE).context['trusted_browsers']
    assert first.post(REVOKE, {'browser': 'all'}).status_code == 302
    assert not TrustedBrowser.objects.exists()
    logged_out(second)
    assert password_login(second, user).url == CHALLENGE


def test_google_login_uses_trust_but_preserves_step_up():
    user = account()
    user.set_unusable_password()
    user.save()
    secret = enable(user)
    UserSocialAuth.objects.create(user=user, provider='google-oauth2', uid='stable', id_key='sub')
    client = Client()

    def google_login():
        response = client.post('/auth/login/google-oauth2/')
        state = parse_qs(urlsplit(response.url).query)['state'][0]
        with patch(
            'social_core.backends.google.GoogleOAuth2.request_access_token', return_value={'access_token': 'fake'}
        ), patch(
            'social_core.backends.google.GoogleOAuth2.user_data',
            return_value={'sub': 'stable', 'email': 'google@example.com', 'email_verified': True},
        ):
            return client.get('/auth/complete/google-oauth2/', {'state': state, 'code': 'fake'})

    assert google_login().url == CHALLENGE
    response = client.post(CHALLENGE, {'code': otp(secret), 'trust_browser': 'on'})
    assert COOKIE in response.cookies
    logged_out(client)
    assert google_login().url != CHALLENGE
    assert get_user(client).pk == user.pk
    assert client.session['mfa_verified_at'] == 0
    assert client.post(BASE + '2fa/gerenciar/', {'action': 'disable'}).url == BASE + 'confirmar-identidade/'
    assert client.post('/auth/login/google-oauth2/').url == BASE + 'confirmar-identidade/'


def test_trusted_cookie_does_not_replace_otp_for_jwt():
    user = account()
    secret = enable(user)
    client = Client()
    remember(client, user, otp(secret))
    assert client.post('/api/token/', {'username': user.username, 'password': 'LocalPassword!123'}).status_code in (401, 403)


def test_incomplete_session_does_not_use_trust_without_new_primary_login():
    user = account()
    secret = enable(user)
    client = Client()
    remember(client, user, otp(secret))
    session = client.session
    session.pop('mfa_version')
    session.save()
    assert client.get('/private/').url == CHALLENGE
    assert 'pending_mfa' in client.session and get_user(client).is_anonymous
