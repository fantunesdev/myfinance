import time
from functools import wraps
from urllib.parse import quote

import segno
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from login import security
from login.models import Profile, RecoveryCode, SecurityAuditEvent, TrustedBrowser, TwoFactorDevice, User


class CodeForm(forms.Form):
    code = forms.CharField(
        label='Código do autenticador ou de recuperação',
        max_length=64,
        widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'one-time-code'}),
    )


class ReauthenticationForm(CodeForm):
    password = forms.CharField(
        label='Senha atual',
        required=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'autocomplete': 'current-password'}),
    )


class LoginChallengeForm(CodeForm):
    trust_browser = forms.BooleanField(label='Confiar neste navegador por 30 dias', required=False)


class InvestmentPinSetupForm(forms.Form):
    pin = forms.RegexField(
        r'^[0-9]{4}$',
        label='Novo PIN de 4 dígitos',
        error_messages={'invalid': 'Informe exatamente 4 dígitos de 0 a 9.'},
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control', 'inputmode': 'numeric', 'pattern': '[0-9]{4}',
            'maxlength': '4', 'autocomplete': 'new-password',
            'data-pin-code': 'true',
        }),
    )
    confirmation = forms.RegexField(
        r'^[0-9]{4}$',
        label='Confirme o PIN',
        error_messages={'invalid': 'Informe exatamente 4 dígitos de 0 a 9.'},
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control', 'inputmode': 'numeric', 'pattern': '[0-9]{4}',
            'maxlength': '4', 'autocomplete': 'new-password',
            'data-pin-code': 'true',
        }),
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('pin') and cleaned.get('confirmation') and cleaned['pin'] != cleaned['confirmation']:
            self.add_error('confirmation', 'Os PINs não são iguais.')
        return cleaned


class InvestmentPinForm(forms.Form):
    pin = forms.RegexField(
        r'^[0-9]{4}$',
        label='PIN de investimentos',
        error_messages={'invalid': 'Informe os 4 dígitos numéricos.'},
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control', 'inputmode': 'numeric', 'pattern': '[0-9]{4}',
            'maxlength': '4', 'autocomplete': 'off', 'autofocus': True,
            'data-pin-code': 'true',
        }),
    )


def require_recent(view):
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if not security.recent(request):
            match = request.resolver_match
            request.session['security_return'] = (
                reverse('account_security')
                if match and match.url_name in ('two_factor_manage', 'trusted_browser_revoke')
                else request.get_full_path()
            )
            return redirect('security_reauthenticate')
        return view(request, *args, **kwargs)

    return wrapped


def safe_destination(request, value):
    return (
        value
        if value
        and value.startswith('/')
        and not value.startswith('//')
        and url_has_allowed_host_and_scheme(
            value,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
        else '/'
    )


@never_cache
@sensitive_post_parameters('code')
def challenge(request):
    pending = request.session.get('pending_mfa', {})
    user = User.objects.filter(pk=pending.get('user')).first() if pending.get('user') else None
    if (
        not user
        or not user.is_active
        or not user.two_factor_enabled
        or not 0 <= time.time() - pending.get('at', 0) <= 300
        or not constant_time_compare(user.get_session_auth_hash(), pending.get('stamp', ''))
    ):
        request.session.pop('pending_mfa', None)
        messages.error(request, 'A confirmação expirou. Entre novamente.')
        return redirect('login_user')
    form = LoginChallengeForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        if security.verify_factor(user, form.cleaned_data['code'], ip=request.META.get('REMOTE_ADDR', '')):
            # Recheck the identity stamp after verifying to reject concurrent security changes.
            user.refresh_from_db()
            if constant_time_compare(user.get_session_auth_hash(), pending['stamp']):
                request.session.pop('pending_mfa', None)
                security.finish_login(request, user, pending['backend'], google=pending.get('google', False))
                response = redirect(safe_destination(request, pending.get('destination')))
                if form.cleaned_data['trust_browser']:
                    security.remember_browser(request, response, user)
                return response
        form.add_error(
            'code', 'Código inválido, já utilizado ou temporariamente bloqueado. Aguarde antes de tentar novamente.'
        )
    return render(request, 'user/security/form.html', {'form': form, 'security_title': 'Confirmar segundo fator'})


@never_cache
@login_required
@sensitive_post_parameters('password', 'code')
def reauthenticate(request):
    form = ReauthenticationForm(request.POST if request.method == 'POST' else None)
    if not request.user.two_factor_enabled:
        form.fields['code'].required = False
        form.fields['code'].widget = forms.HiddenInput()
    if not request.user.has_usable_password():
        form.fields['password'].widget = forms.HiddenInput()
    if request.method == 'POST' and form.is_valid():
        from login.password_reset import allow_request

        allowed = allow_request(request, str(request.user.pk), purpose='security-reauth')
        google = request.session.get('google_reauthenticated', {})
        primary = (
            request.user.check_password(form.cleaned_data.get('password', ''))
            if request.user.has_usable_password()
            else (google.get('user') == str(request.user.pk) and 0 <= time.time() - google.get('at', 0) <= 300)
        )
        # A social-only account can refresh its OTP before starting Google reauthentication.
        if allowed and request.user.two_factor_enabled:
            factor = security.verify_factor(
                request.user, form.cleaned_data['code'], ip=request.META.get('REMOTE_ADDR', '')
            )
        else:
            factor = not request.user.two_factor_enabled
        if allowed and factor:
            request.session['mfa_version'] = request.user.security_version
            request.session['mfa_verified_at'] = time.time()
            if primary:
                request.session['reauthenticated_at'] = time.time()
                return redirect(safe_destination(request, request.session.pop('security_return', '/usuarios/perfil/')))
            if not request.user.has_usable_password():
                messages.info(request, 'Segundo fator confirmado. Confirme agora sua conta Google.')
                return redirect('account_security')
        form.add_error(
            None, 'Não foi possível confirmar sua identidade. Verifique os dados ou aguarde para tentar novamente.'
        )
    return render(
        request,
        'user/security/form.html',
        {
            'form': form,
            'security_title': 'Confirmar identidade',
            'show_google': not request.user.has_usable_password(),
            'google_only': not request.user.has_usable_password() and not request.user.two_factor_enabled,
        },
    )


@never_cache
@login_required
def overview(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    return render(
        request,
        'user/security/overview.html',
        {
            'investments_pin_enabled': bool(profile.investments_pin_hash),
            'recovery_codes_remaining': RecoveryCode.objects.filter(user=request.user).count(),
            'linked_accounts': request.user.social_auth.filter(provider='google-oauth2'),
            'trusted_browsers': TrustedBrowser.objects.filter(
                user=request.user, expires_at__gt=timezone.now(),
                credential_stamp=security.browser_stamp(request.user),
            ).order_by('-last_used_at'),
            'current_browser': security.trusted_browser(request, request.user),
        },
    )


@never_cache
@require_POST
@require_recent
def revoke_browser(request):
    browsers = TrustedBrowser.objects.filter(user=request.user)
    target = request.POST.get('browser')
    if target != 'all':
        if (
            not target or not target.isascii() or not target.isdigit()
            or len(target) > 19 or int(target) > 2**63 - 1
        ):
            return HttpResponseBadRequest('Navegador inválido.')
        browsers = browsers.filter(pk=int(target))
    current = security.trusted_browser(request, request.user)
    clear_cookie = current and (target == 'all' or str(current.pk) == target)
    browsers.delete()
    messages.success(request, 'Confiança revogada. O próximo login exigirá o segundo fator.')
    response = redirect('account_security')
    if clear_cookie:
        response.delete_cookie(security.TRUSTED_BROWSER_COOKIE, path='/', samesite='Lax')
    return response


@never_cache
@require_recent
@sensitive_post_parameters('code')
def setup(request):
    if not request.user.email_verified_at:
        messages.error(request, 'Confirme seu e-mail de recuperação antes de ativar ou substituir o autenticador.')
        return redirect('account_security')
    try:
        security.cipher()
    except Exception:
        messages.error(
            request, 'O autenticador está indisponível. O administrador precisa configurar a chave de proteção.'
        )
        return redirect('account_security')
    if request.method == 'POST' and request.POST.get('action') == 'start':
        with transaction.atomic():
            current = User.objects.select_for_update().get(pk=request.user.pk)
            device, _ = TwoFactorDevice.objects.get_or_create(user=current)
            device.pending_secret = security.cipher().encrypt(security.new_secret()).decode()
            device.pending_created_at = timezone.now()
            device.save(update_fields=['pending_secret', 'pending_created_at'])
        return redirect('two_factor_setup')
    device = TwoFactorDevice.objects.filter(user=request.user).first()
    form = CodeForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            current = User.objects.select_for_update().get(pk=request.user.pk)
            if security.verify_factor(
                current, form.cleaned_data['code'], enrollment=True, ip=request.META.get('REMOTE_ADDR', '')
            ):
                device = TwoFactorDevice.objects.get(user=current)
                device.encrypted_secret = device.pending_secret
                device.pending_secret = ''
                device.pending_created_at = None
                device.confirmed = True
                device.save(update_fields=['encrypted_secret', 'pending_secret', 'pending_created_at', 'confirmed'])
                current.two_factor_enabled = True
                current.save(update_fields=['two_factor_enabled'])
                codes = security.generate_recovery_codes(current)
                security.security_changed(current, request, event='two_factor_enabled')
                return render(request, 'user/security/codes.html', {'codes': codes})
        form.add_error('code', 'Código inválido, expirado ou bloqueado. Aguarde antes de tentar novamente.')
    form.fields['code'].label = 'Código do novo autenticador'
    context = {'form': form, 'security_title': 'Configurar autenticador'}
    if (
        device
        and device.pending_secret
        and device.pending_created_at
        and timezone.now() - device.pending_created_at < timezone.timedelta(minutes=10)
    ):
        secret = security.cipher().decrypt(device.pending_secret.encode())
        text = security.key_text(secret)
        uri = f'otpauth://totp/{quote("MyFinance:"+request.user.username, safe="")}?secret={text}&issuer=MyFinance&algorithm=SHA1&digits=6&period=30'
        context.update({'secret': text, 'qr': segno.make(uri, micro=False).svg_data_uri(scale=5)})
    return render(request, 'user/security/setup.html', context)


@never_cache
@require_POST
@require_recent
@sensitive_post_parameters('code')
def manage_factor(request):
    action = request.POST.get('action')
    if action not in ('disable', 'codes'):
        return HttpResponseBadRequest('Ação inválida.')
    with transaction.atomic():
        current = User.objects.select_for_update().get(pk=request.user.pk)
        if not security.verify_factor(current, request.POST.get('code', ''), ip=request.META.get('REMOTE_ADDR', '')):
            messages.error(request, 'Confirme com um código válido do autenticador ou de recuperação.')
            return redirect('account_security')
        if action == 'disable':
            current.two_factor_enabled = False
            current.save(update_fields=['two_factor_enabled'])
            TwoFactorDevice.objects.filter(user=current).delete()
            RecoveryCode.objects.filter(user=current).delete()
            security.security_changed(current, request, event='two_factor_disabled')
            messages.success(request, 'Autenticação em duas etapas desativada.')
        else:
            codes = security.generate_recovery_codes(current)
            security.security_changed(current, request, event='recovery_codes_regenerated')
            return render(request, 'user/security/codes.html', {'codes': codes})
    return redirect('account_security')


@never_cache
@require_recent
@sensitive_post_parameters('pin', 'confirmation')
def investment_pin_settings(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    form = InvestmentPinSetupForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'disable':
            with transaction.atomic():
                current = User.objects.select_for_update().get(pk=request.user.pk)
                profile = Profile.objects.select_for_update().get(user=current)
                if profile.investments_pin_hash:
                    profile.investments_pin_hash = ''
                    profile.investments_pin_version += 1
                    profile.investments_pin_failures = 0
                    profile.investments_pin_locked_until = None
                    profile.save(update_fields=[
                        'investments_pin_hash', 'investments_pin_version',
                        'investments_pin_failures', 'investments_pin_locked_until',
                    ])
                    SecurityAuditEvent.objects.create(
                        user=current, kind='investments_pin_disabled', reason='PIN de acesso a investimentos desativado.'
                    )
                    request.session.pop('investments_pin_user', None)
                    request.session.pop('investments_pin_version', None)
                    messages.success(request, 'PIN de acesso a investimentos desativado.')
                else:
                    messages.info(request, 'O PIN de investimentos já está desativado.')
            return redirect('account_security')
        if action != 'enable':
            return HttpResponseBadRequest('Ação inválida.')
        if form.is_valid():
            with transaction.atomic():
                current = User.objects.select_for_update().get(pk=request.user.pk)
                profile = Profile.objects.select_for_update().get(user=current)
                profile.investments_pin_hash = make_password(form.cleaned_data['pin'])
                profile.investments_pin_version += 1
                profile.investments_pin_failures = 0
                profile.investments_pin_locked_until = None
                profile.save(update_fields=[
                    'investments_pin_hash', 'investments_pin_version',
                    'investments_pin_failures', 'investments_pin_locked_until',
                ])
                SecurityAuditEvent.objects.create(
                    user=current, kind='investments_pin_enabled', reason='PIN de acesso a investimentos ativado ou alterado.'
                )
                request.session.pop('investments_pin_user', None)
                request.session.pop('investments_pin_version', None)
            messages.success(request, 'PIN de investimentos ativado. Ele será pedido ao entrar em Investimentos.')
            return redirect('account_security')
    return render(request, 'user/security/investment_pin.html', {
        'form': form,
        'pin_enabled': bool(profile.investments_pin_hash),
    })


def _investment_pin_destination(request, value):
    destination = safe_destination(request, value)
    return destination if destination.startswith('/investimentos/') else reverse('investments_dashboard')


@never_cache
@login_required
@sensitive_post_parameters('pin')
def investment_pin_unlock(request):
    destination = _investment_pin_destination(request, request.GET.get('next', ''))
    profile = Profile.objects.filter(user=request.user).first()
    if not profile or not profile.investments_pin_hash:
        return redirect(destination)
    form = InvestmentPinForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        now = timezone.now()
        with transaction.atomic():
            current_profile = Profile.objects.select_for_update().get(user=request.user)
            if current_profile.investments_pin_locked_until and current_profile.investments_pin_locked_until > now:
                locked = True
                accepted = False
            else:
                if current_profile.investments_pin_locked_until:
                    current_profile.investments_pin_locked_until = None
                    current_profile.investments_pin_failures = 0
                accepted = check_password(form.cleaned_data['pin'], current_profile.investments_pin_hash)
                locked = False
                if accepted:
                    current_profile.investments_pin_failures = 0
                    current_profile.investments_pin_locked_until = None
                else:
                    current_profile.investments_pin_failures += 1
                    if current_profile.investments_pin_failures >= 5:
                        current_profile.investments_pin_locked_until = now + timezone.timedelta(minutes=15)
                        locked = True
                current_profile.save(update_fields=['investments_pin_failures', 'investments_pin_locked_until'])
                pin_version = current_profile.investments_pin_version
        if accepted:
            request.session['investments_pin_user'] = request.user.pk
            request.session['investments_pin_version'] = pin_version
            return redirect(destination)
        form.add_error(None, 'Acesso temporariamente bloqueado por 15 minutos.' if locked else 'PIN incorreto.')
    response = render(request, 'user/security/investment_pin_unlock.html', {
        'form': form,
        'next': destination,
    })
    response['Referrer-Policy'] = 'strict-origin'
    return response


@never_cache
@login_required
@require_POST
def investment_pin_lock(request):
    request.session.pop('investments_pin_user', None)
    request.session.pop('investments_pin_version', None)
    messages.info(request, 'O acesso a Investimentos foi encerrado nesta sessão. O PIN será solicitado na próxima entrada.')
    return redirect('get_profile')
