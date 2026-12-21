"""Create idempotent in-app reminders for fixed income maturities."""

from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format

from investments.models import Investment, InvestmentReminderDispatch, InvestmentReminderPreference
from statement.models import Notification


def _phase_for(investment, today, days_before):
    remaining = (investment.due_date - today).days
    if remaining > 0 and remaining <= days_before:
        return 'upcoming'
    if remaining <= 0:
        # An early redemption means this lot no longer has a maturity to remind about.
        if investment.transactions.filter(type='resgate', date__lt=investment.due_date).exists():
            return None
        return 'overdue'
    return None


def _notification_content(investment, phase):
    due = date_format(investment.due_date, 'd/m/Y')
    if phase == 'upcoming':
        return (
            'Vencimento de investimento próximo',
            f'{investment.display_name} vence em {due}. Confira o vencimento e planeje o destino do valor.',
            'normal',
        )
    return (
        'Investimento vencido: confira o dinheiro parado',
        f'{investment.display_name} venceu em {due}. Confira o crédito no banco. '
        'Se o valor ainda não foi reaplicado, há dinheiro parado na conta.',
        'urgent',
    )


def dispatch_maturity_reminder(investment_id, *, today=None):
    today = today or timezone.localdate()
    with transaction.atomic():
        investment = Investment.objects.select_for_update().select_related('user', 'asset').get(pk=investment_id)
        preference, _ = InvestmentReminderPreference.objects.get_or_create(user_id=investment.user_id)
        if (not preference.enabled or not investment.due_date
                or investment.asset.asset_type != 'fixed_income' or investment.default_wallet_for_id):
            return False
        phase = _phase_for(investment, today, preference.days_before)
        if phase == 'upcoming' and investment.status != 'active':
            return False
        if phase is None or InvestmentReminderDispatch.objects.filter(
            investment=investment, due_date=investment.due_date, phase=phase
        ).exists():
            return False

        title, message, severity = _notification_content(investment, phase)
        notification = Notification.objects.create(
            user_id=investment.user_id,
            app='investments',
            title=title,
            message=message,
            is_used=False,
            is_read=False,
            severity=severity,
        )
        InvestmentReminderDispatch.objects.create(
            user_id=investment.user_id,
            investment=investment,
            notification=notification,
            due_date=investment.due_date,
            phase=phase,
        )
        return True


def dispatch_due_maturity_reminders(*, today=None):
    today = today or timezone.localdate()
    investments = Investment.objects.filter(
        due_date__isnull=False,
        asset__asset_type='fixed_income',
    ).exclude(default_wallet_for__isnull=False).values_list('pk', flat=True)
    return sum(dispatch_maturity_reminder(pk, today=today) for pk in investments)
