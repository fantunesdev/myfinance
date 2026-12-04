from django.urls import path

from login import account_email, security_views

urlpatterns = [
    path('', security_views.overview, name='account_security'),
    path('confirmar-identidade/', security_views.reauthenticate, name='security_reauthenticate'),
    path('2fa/confirmar/', security_views.challenge, name='two_factor_challenge'),
    path('2fa/configurar/', security_views.setup, name='two_factor_setup'),
    path('2fa/gerenciar/', security_views.manage_factor, name='two_factor_manage'),
    path('investimentos/pin/', security_views.investment_pin_settings, name='investment_pin_settings'),
    path('investimentos/entrar/', security_views.investment_pin_unlock, name='investment_pin_unlock'),
    path('investimentos/encerrar/', security_views.investment_pin_lock, name='investment_pin_lock'),
    path('navegadores/revogar/', security_views.revoke_browser, name='trusted_browser_revoke'),
    path('email/', account_email.request_change, name='change_account_email'),
    path('email/cancelar/', account_email.cancel_change, name='cancel_account_email'),
    path('email/confirmar/<str:token>/', account_email.confirm_change, name='confirm_account_email'),
]
