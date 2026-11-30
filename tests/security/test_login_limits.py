import pytest
from django.core.cache import cache
from django.test import Client, RequestFactory, override_settings

from login.login_limits import check_login_attempt, login_succeeded, LoginThrottled, LoginUnavailable
from tests.security.test_identity_two_factor import web, account

pytestmark = pytest.mark.django_db


@override_settings(LOGIN_ACCOUNT_LIMIT=2, LOGIN_IP_LIMIT=10)
def test_web_and_jwt_share_account_budget(web):
    user = account()
    client = Client()
    assert client.post('/login/', {'username': user.username, 'password': 'wrong'}).status_code == 200
    assert client.post('/api/token/', {'username': user.username, 'password': 'wrong'}).status_code in (401, 403)
    response = client.post('/login/', {'username': user.username, 'password': 'LocalPassword!123'})
    assert response.status_code == 429
    assert response['Retry-After'] == '300'
    assert '_auth_user_id' not in client.session


@override_settings(LOGIN_ACCOUNT_LIMIT=2, LOGIN_IP_LIMIT=10)
def test_success_resets_account_counter_but_not_source_budget(web):
    request = RequestFactory().post('/login/')
    check_login_attempt(request, 'owner')
    check_login_attempt(request, 'owner')
    login_succeeded('owner')
    check_login_attempt(request, 'owner')


@override_settings(LOGIN_ACCOUNT_LIMIT=10, LOGIN_IP_LIMIT=2)
def test_source_limit_cannot_be_bypassed_by_forwarded_headers(web):
    request = RequestFactory().post('/login/', HTTP_X_FORWARDED_FOR='198.51.100.1')
    check_login_attempt(request, 'first')
    check_login_attempt(request, 'second')
    request.META['HTTP_X_FORWARDED_FOR'] = '198.51.100.2'
    with pytest.raises(LoginThrottled):
        check_login_attempt(request, 'third')


def test_cache_outage_does_not_reach_password_validation(web, mocker):
    mocker.patch('login.login_limits.cache.add', side_effect=ConnectionError('synthetic'))
    auth = mocker.patch('django.contrib.auth.forms.authenticate')
    client = Client()
    assert client.post('/login/', {'username': 'owner', 'password': 'wrong'}).status_code == 503
    assert client.post('/api/token/', {'username': 'owner', 'password': 'wrong'}).status_code == 503
    auth.assert_not_called()


@override_settings(LOGIN_ACCOUNT_LIMIT=1, LOGIN_IP_LIMIT=10)
def test_expiring_counter_allows_login_again(web):
    request = RequestFactory().post('/login/')
    check_login_attempt(request, 'owner')
    with pytest.raises(LoginThrottled):
        check_login_attempt(request, 'owner')
    # Emulate expiry without sleeping or issuing large numbers of requests.
    cache.clear()
    check_login_attempt(request, 'owner')
