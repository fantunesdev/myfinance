import secrets
import time

from django.contrib import messages
from django.contrib.auth import authenticate, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from clients.transaction_classifier.transaction_classifier import TransactionClassifierClient
from login.entities.user import User
from login.forms import user_forms
from login.forms.password_form import PasswordChangeCustomForm
from login.models import Profile
from login import security
from login.login_limits import check_login_attempt, login_succeeded, LoginThrottled, LoginUnavailable
from login.security_views import safe_destination
from login.services import user_services
from login.services.profile import ProfileService
from statement.models import AppConfig
from statement.services.core.device import DeviceService
from statement.services.core.fixed_expenses import FixedExpensesService
from statement.services.core.notification import NotificationService
from statement.services.core.notification_title import NotificationTitleService

# Create your views here.


def create_user(request):
    """
    Método que cria um novo usuário.
    :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
    """
    if request.method == 'POST':
        user_form = user_forms.UserForm(request.POST, request.FILES)
        if user_form.is_valid():
            new_user = User(
                username=user_form.cleaned_data['username'],
                password=user_form.cleaned_data['password1'],
                name=user_form.cleaned_data['name'],
                email=user_form.cleaned_data['email'],
                is_superuser=False,
                is_staff=False,
                is_active=True,
                date_joined=None,
                photo=user_form.cleaned_data['photo'],
            )
            db_user = user_services.create_user(new_user)
            Profile.objects.create(user=db_user)
            return redirect('login_user')
        else:
            print(user_form.errors)
    else:
        user_form = user_forms.UserForm()
    return render(request, 'user/user_form.html', {'user_form': user_form})


def login_user(request):
    """
    Método que faz o login do usuário.
    :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
    """
    if request.method == 'POST':
        login_form = user_forms.LoginForm(request=request, data=request.POST)
        try:
            check_login_attempt(request, request.POST.get('username', ''))
        except (LoginThrottled, LoginUnavailable) as error:
            # Do not render a bound AuthenticationForm: rendering its errors can authenticate.
            login_form = user_forms.LoginForm()
            messages.error(request, 'Aguarde um pouco antes de tentar entrar novamente.')
            response = render(
                request,
                'user/login.html',
                {'login_form': login_form},
                status=429 if isinstance(error, LoginThrottled) else 503,
            )
            response['Retry-After'] = str(getattr(error, 'retry_after', 60))
            return response
        if login_form.is_valid():
            username = login_form.cleaned_data['username']
            password = login_form.cleaned_data['password']
            user = authenticate(request, username=username, password=password)
            if user:
                login_succeeded(username)
                destination = safe_destination(request, request.POST.get('next') or request.GET.get('next'))
                if security.begin_login(request, user, user.backend, destination=destination):
                    return redirect('two_factor_challenge')
                return redirect(destination)
            else:
                messages.error(request, 'As credenciais estão incorretas')
    else:
        login_form = user_forms.LoginForm()
    return render(request, 'user/login.html', {'login_form': login_form})


@login_required
def change_password(request):
    """
    Método que altera a senha do usuário.
    :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
    """
    if request.user.two_factor_enabled and not security.recent(request):
        request.session['security_return'] = request.path
        return redirect('security_reauthenticate')
    if request.user.has_usable_password():
        form_class = PasswordChangeCustomForm
    else:
        verified = request.session.get('google_reauthenticated', {})
        if verified.get('user') != str(request.user.pk) or not 0 <= time.time() - verified.get('at', 0) <= 300:
            messages.error(request, 'Confirme sua conta Google no perfil antes de definir uma senha.')
            return redirect('get_profile')
        form_class = SetPasswordForm
    password_form = form_class(request.user, request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and password_form.is_valid():
        user = password_form.save()
        request.session.pop('google_reauthenticated', None)
        update_session_auth_hash(request, user)
        return redirect('get_profile')
    return render(request, 'user/password_form.html', {'form_senha': password_form})


@login_required
def update_profile(request):
    """
    Método que atualiza o perfil do usuário.
    :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
    """
    if request.method == 'POST':
        profile_form = user_forms.ProfileForm(request.POST, request.FILES, instance=request.user)
        if profile_form.is_valid():
            profile_form.photo = profile_form.cleaned_data['photo']
            profile_form.save()
            return redirect('get_profile')
        else:
            print(profile_form.errors)
    else:
        profile_form = user_forms.ProfileForm(instance=request.user)
    return render(request, 'user/profile_form.html', {'profile_form': profile_form})


@login_required
def logout_user(request):
    """
    Método que faz o logout do usuário.
    :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
    """
    logout(request)
    return redirect('login_user')


@require_POST
def inactivity_logout(request):
    """Log out only the browser session which reported inactivity (CSRF protected)."""
    if not request.user.is_authenticated:
        return JsonResponse({'success': True})
    browser_id = request.session.get('inactivity_browser_id')
    if not browser_id or not secrets.compare_digest(request.POST.get('session', '').encode(), browser_id.encode()):
        return JsonResponse({'success': False}, status=409)
    logout(request)
    return JsonResponse({'success': True})


@login_required
def edit_inactivity_logout(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    form = user_forms.InactivityLogoutForm(
        request.POST if request.method == 'POST' else None,
        instance=profile,
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('get_profile')
    return render(
        request,
        'base/form.html',
        {
            'form': form,
            'class_title': 'Privacidade e segurança',
        },
    )


@login_required
def get_profile(request):
    """
    Método que exibe as informações e configurações do usuário.

    :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
    """
    transaction_classifier = None
    transaction_classifier_enabled = False

    # Determina se o classificador está ativado (seguro: não falha se a tabela AppConfig estiver ausente)
    try:
        appcfg_enabled = False
        try:
            appcfg_enabled = AppConfig.get_solo().enable_transaction_classifier
        except Exception:
            appcfg_enabled = False

        transaction_classifier_enabled = appcfg_enabled

        if transaction_classifier_enabled:
            microservice_client = TransactionClassifierClient(request.user)
            status = microservice_client.status()
            transaction_classifier = status['data']
    except Exception:
        transaction_classifier = (
            [
                {
                    'ai': 'Transaction Classifier',
                    'name': name,
                    'description': f'{name.capitalize()} Predictor',
                    'status': 'Aguardando conexão com o classificador',
                    'date': None,
                }
                for name in ('subcategory', 'description')
            ]
            if transaction_classifier_enabled
            else None
        )

    profile = ProfileService(request.user)
    pin_profile = Profile.objects.filter(user=request.user).only('investments_pin_hash').first()
    fixed_expenses = FixedExpensesService.get_all(request.user)
    # dispositivos do usuário
    devices = DeviceService.get_all(request.user)
    templatetags = {
        'transaction_classifier': transaction_classifier,
        'transaction_classifier_enabled': transaction_classifier_enabled,
        'profile': profile,
        'investments_pin_enabled': bool(pin_profile and pin_profile.investments_pin_hash),
        'fixed_expenses': fixed_expenses,
        'devices': devices,
        'recent_notifications': [],
        'notification_titles': [],
    }
    try:
        templatetags['recent_notifications'] = list(
            NotificationService.get_by_filter(order='-created_at', user=request.user)[:5]
        )
    except Exception:
        templatetags['recent_notifications'] = []
    # Ensure notification titles exist and prepare user preferences list
    try:
        titles = NotificationService.get_by_filter(order='-created_at', user=request.user)
        # collect distinct titles from notifications
        distinct_titles = list({n.title for n in titles if getattr(n, 'title', None)})
        NotificationTitleService.ensure_titles(distinct_titles)
        all_titles = NotificationTitleService.get_all_titles()
        enabled = NotificationTitleService.get_enabled_titles_for_user(request.user)
        templatetags['notification_titles'] = [
            {'id': nt.id, 'title': nt.title, 'enabled': (nt.title in enabled)} for nt in all_titles
        ]
    except Exception:
        templatetags['notification_titles'] = []
    return render(request, 'user/get_profile.html', templatetags)


@login_required
def edit_user_notification_titles(request):
    """Endpoint para atualizar preferências de títulos de notificação do usuário."""
    if request.method != 'POST':
        return redirect('get_profile')
    enabled_ids = request.POST.getlist('enabled_ids')
    try:
        NotificationTitleService.set_user_enabled_titles(request.user, enabled_ids)
    except Exception:
        pass
    return redirect('get_profile')


@login_required
def get_user_notification_titles(request):
    """Exibe a lista completa de títulos de notificação e o estado do usuário."""
    try:
        # Garante que existam títulos derivados das notificações já salvas
        titles_qs = NotificationService.get_by_filter(order='-created_at', user=request.user)
        distinct_titles = list({n.title for n in titles_qs if getattr(n, 'title', None)})
    except Exception:
        distinct_titles = []

    try:
        NotificationTitleService.ensure_titles(distinct_titles)
        all_titles = NotificationTitleService.get_all_titles()
        enabled = NotificationTitleService.get_enabled_titles_for_user(request.user)
        notification_titles = [{'id': nt.id, 'title': nt.title, 'enabled': (nt.title in enabled)} for nt in all_titles]
    except Exception:
        notification_titles = []

    return render(request, 'user/list.html', {'notification_titles': notification_titles})


@login_required
def update_configs(request):
    """
    Método que atualiza o perfil do usuário.
    :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
    """
    if request.method == 'POST':
        profile_form = user_forms.ProfileForm(request.POST, request.FILES, instance=request.user)
        if profile_form.is_valid():
            profile_form.photo = profile_form.cleaned_data['photo']
            profile_form.save()
            return redirect('get_profile')
        else:
            print(profile_form.errors)
    else:
        profile_form = user_forms.ProfileForm(instance=request.user)
    return render(request, 'user/profile_form.html', {'profile_form': profile_form})
