"""JSON contract for the dashboard. Accounting stays in InvestmentService."""
from decimal import Decimal
from django.db.models import F, Q

from django.urls import reverse
from django.utils import timezone

from investments.models import Broker
from investments.services.investment import InvestmentService
from investments.services.transaction import InvestmentTransactionService


def dashboard_payload(user, revision):
    from bank_sync.models import ExternalInvestment, InvestmentHistoryJob, InvestmentEvent
    from investments.models import InvestmentTransaction

    dashboard = InvestmentService.get_dashboard(user)
    positions = dashboard['positions']
    external_by_investment = {
        item.investment_id: item
        for item in ExternalInvestment.objects.filter(
            connection__user=user, investment_id__in=[p['investment'].pk for p in positions]
        ).select_related('connection').prefetch_related('snapshots')
    }
    broker_values = dict(dashboard['by_broker'])
    payload = {
        'schema_version': 4,
        'user_id': user.pk,
        'revision': revision,
        'generated_at': timezone.now().isoformat(),
        'totals': {
            'total': str(dashboard['total']),
            'net_income': str(dashboard['net_income']),
            'available_to_invest': str(
                sum(
                    (position['value'] for position in positions if position['asset_type'] == 'currency'),
                    Decimal('0'),
                )
            ),
        },
        'positions': [
            {
                'id': position['investment'].pk,
                'label': position['investment'].display_name,
                'asset_id': position['asset'].pk,
                'asset': position['asset'].description,
                'asset_type': position['asset_type'],
                'asset_type_label': position['asset_type_label'],
                'status': position['investment'].status,
                'start_date': position['investment'].start_date.isoformat(),
                'due_date': position['investment'].due_date.isoformat() if position['investment'].due_date else None,
                'rate_type': position['investment'].rate_type or None,
                'rate': (
                    str(position['investment'].rate)
                    if position['investment'].rate is not None and position['investment'].rate > 0
                    else None
                ),
                'broker': str(position['broker']),
                'quantity': str(position['quantity']),
                'value': str(position['value']),
                'url': reverse('detail_investment', args=[position['investment'].pk]),
                'lot_count': 1,
                'is_portfolio': False,
                'valuation': valuation_metadata(position, external_by_investment.get(position['investment'].pk)),
            }
            for position in positions
        ],
        'brokers': [
            {
                'id': broker.pk,
                'label': broker.description,
                'value': str(broker_values.get(broker.description, Decimal('0'))),
            }
            for broker in Broker.objects.filter(user=user)
        ],
        'progression_datasets': dashboard['progression_datasets'],
        'interest_datasets': dashboard['interest_datasets'],
        'has_default_wallet': InvestmentTransactionService.get_default_wallet(user) is not None,
    }
    # Keep unmapped source balances visible without treating them as new money:
    # they can overlap a local position or represent a pending reinvestment.
    unmapped = []
    for external in ExternalInvestment.objects.filter(connection__user=user, investment__isnull=True):
        facts = external.facts
        if facts.get('status') != 'ACTIVE':
            continue
        try:
            balance = Decimal(str(facts.get('balance')))
        except (ValueError, ArithmeticError):
            continue
        if not balance.is_finite() or balance <= 0:
            continue
        unmapped.append({
            'id': external.pk,
            'label': facts.get('name') or 'Posição sem vínculo',
            'currency': facts.get('currencyCode'),
            'value': str(balance),
            'reference_at': facts.get('date'),
        })
    payload['source_coverage'] = {'unmapped_positions': unmapped}

    if InvestmentHistoryJob.objects.filter(connection__user=user).exists():
        recognized = (
            InvestmentTransaction.objects.filter(
                user=user,
                type__in=['rendimento', 'custo'],
            ).filter(
                Q(reconciled_operations__state__in=['applied', 'linked'])
                | Q(bank_cash_reviews__action='apply', bank_cash_reviews__trade__state='applied',
                    bank_cash_reviews__revision=F('bank_cash_reviews__cash__revision'))
            )
            .values('id', 'type', 'amount')
            .distinct()
        )
        confirmed = sum(
            (row['amount'] if row['type'] == 'rendimento' else -row['amount'] for row in recognized),
            Decimal('0'),
        )
        payload['totals']['confirmed_net_income'] = str(confirmed)
        payload['totals']['legacy_net_income'] = str(dashboard['net_income'] - confirmed)
        payload['reconciliation_pending'] = InvestmentEvent.objects.filter(
            connection__user=user, state__in=['new', 'historical', 'conflict']
        ).count()
    for position, record in zip(positions, payload['positions']):
        price = InvestmentService.get_average_purchase_price(position['investment'])
        record['average_purchase_price'] = str(price) if price is not None else None
    return payload


def valuation_metadata(position, external=None):
    """Describe the effective valuation source without changing the ledger value."""
    valuation = position.get('valuation')
    if valuation:
        return {
            'date': valuation.date.isoformat(), 'source': valuation.source,
            'basis': valuation.basis, 'value': str(position['value']), 'policy': 'institution',
            'status': 'available',
        }
    investment = position['investment']
    policy = investment.valuation_policy
    if policy == 'pluggy':
        snapshot = external.snapshots.order_by('-reference_at', '-id').first() if external else None
        if snapshot:
            return {
                'date': snapshot.reference_at.isoformat(), 'source': 'Pluggy',
                'value': str(snapshot.facts.get('balance', position['value'])), 'policy': policy,
                'status': 'available',
            }
    movements = list(investment.transactions.all())
    valuation_movement = next((
        movement for movement in movements
        if movement.type == 'atualizacao' and movement.affects_value
    ), None)
    if valuation_movement:
        return {
            'date': valuation_movement.date.isoformat(), 'source': 'Avaliação manual',
            'value': str(valuation_movement.current_value), 'policy': 'institution',
            'status': 'available',
        }
    if policy == 'institution':
        return {'date': None, 'source': None, 'value': str(position['value']), 'policy': policy,
                'status': 'valuation_missing'}
    latest = max((movement.date for movement in movements), default=None)
    return {'date': latest.isoformat() if latest else None, 'source': 'Cálculo interno',
            'value': str(position['value']), 'policy': policy, 'status': 'calculated'}
