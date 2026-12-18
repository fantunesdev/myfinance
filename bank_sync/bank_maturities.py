"""User-confirmed full fixed-income maturities received without a SELL event."""
import hashlib
import json
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.utils.dateparse import parse_datetime

from bank_sync.cash_reviews import bank_rows, candidates
from bank_sync.investment_events import event_date
from bank_sync.models import ExternalInvestment, InvestmentCashEvidence, InvestmentCashReview
from investments.events import investment_atomic
from investments.models import InvestmentTransaction as Movement
from investments.services.investment import InvestmentService
from investments.services.transaction import InvestmentTransactionService as Service


def maturity_amount(cash):
    facts = cash.facts
    if (facts.get('type') != 'CREDIT' or facts.get('status') != 'POSTED'
            or facts.get('currencyCode') != 'BRL'
            or not str(facts.get('description', '')).casefold().startswith('vencimento renda fixa - ')):
        raise ValidationError('Escolha um crédito efetivado de vencimento de renda fixa em reais.')
    try:
        value = Decimal(str(facts.get('amount')))
    except (InvalidOperation, ValueError):
        raise ValidationError('Valor do vencimento inválido.') from None
    if not value.is_finite() or value <= 0 or value > Decimal('999999999999.99') or value != value.quantize(Decimal('.01')):
        raise ValidationError('Valor do vencimento inválido.')
    return value


def maturity_plan(cash, source):
    from bank_sync.auto_reconciliation import family
    net = maturity_amount(cash)
    inv = source.investment
    day = event_date(cash.facts)
    due = parse_datetime(source.facts.get('dueDate') or '')
    if (not inv or inv.user_id != cash.connection.user_id or source.connection_id != cash.connection_id
            or inv.asset.user_id != inv.user_id or inv.broker.user_id != inv.user_id
            or inv.asset.asset_type != 'fixed_income' or inv.asset.currency != 'BRL'
            or inv.default_wallet_for_id or inv.due_date != day or not due or due.date() != day
            or not family(cash.facts.get('description')).intersection(family(source.facts.get('name', '') + ' ' + inv.asset.description))):
        raise ValidationError('O lote precisa pertencer à conexão e vencer na data deste crédito.')
    baseline = getattr(inv, 'reconciliation_baseline', None)
    if baseline and day <= baseline.date:
        raise ValidationError('Vencimento anterior à abertura conciliada; confira o histórico antes de registrar.')
    if source.investmentevent_set.filter(facts__type='SELL', facts__date__gte=day.isoformat()).exists():
        raise ValidationError('Há um evento de resgate para conferir na lista de operações.')
    if inv.transactions.filter(type__in=['aporte', 'resgate', 'rendimento', 'custo'], date__gte=day).exists():
        raise ValidationError('Há movimentações nesta data ou depois dela; confira os registros antes de registrar o vencimento.')
    # Closing snapshots describe the position after settlement; they cannot erase
    # the units needed to register the missing redemption on the same date.
    quote_ids = list(inv.transactions.filter(pluggy_snapshot__reference_at__date__gte=day).values_list('pk', flat=True))
    position = InvestmentService.get_position(inv, as_of=day, exclude_ids=quote_ids)
    principal, units = position['remaining_principal'], position['quantity']
    if principal <= 0 or units <= 0:
        raise ValidationError('Faltam principal e quantidade registrados para este lote.')
    proof = {'cash_id': cash.pk, 'revision': cash.revision, 'facts': cash.facts,
             'source_id': source.pk, 'source_facts': source.facts,
             'movements': list(inv.transactions.order_by('id').values())}
    confirmation = hashlib.sha256(json.dumps(proof, cls=DjangoJSONEncoder, sort_keys=True).encode()).hexdigest()
    return {'source_id': source.pk, 'investment_id': inv.pk, 'description': inv.description,
            'date': day.isoformat(), 'amount': str(net), 'principal': str(principal),
            'quantity': str(units), 'net_gain': str(net - principal), 'confirmation': confirmation,
            'position': position}


def maturity_options(cash):
    try:
        maturity_amount(cash)
    except ValidationError:
        return []
    if (cash.operations.exists() or cash.reviews.filter(action='apply').exists()
            or candidates(cash.connection.user, cash).exists()):
        return []
    result = []
    for source in ExternalInvestment.objects.filter(connection=cash.connection,
            investment__user=cash.connection.user, investment__due_date=event_date(cash.facts)).select_related('investment__asset', 'investment__broker'):
        try:
            result.append({k: v for k, v in maturity_plan(cash, source).items() if k != 'position'})
        except ValidationError:
            continue
    return result


@investment_atomic()
def register_maturity(user, cash_id, revision, source_id, confirmation, evidence):
    Service.lock_user(user)
    cash = InvestmentCashEvidence.objects.select_for_update().select_related('connection').get(pk=cash_id, connection__user=user)
    if cash.revision != revision:
        raise ValidationError('O comprovante mudou; recarregue e confira os dados.')
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValidationError('Confirme a identificação do lote e descreva a conferência.')
    if (cash.reviews.exists() or not bank_rows(user).filter(pk=cash.pk, reviewed=False, prior_to_baseline=False).exists()
            or candidates(user, cash).exists()):
        raise ValidationError('Este comprovante já foi utilizado ou há um resgate existente para conferir.')
    source = ExternalInvestment.objects.select_for_update().select_related('investment__asset', 'investment__broker').get(
        pk=source_id, connection=cash.connection, investment__user=user)
    plan = maturity_plan(cash, source)
    if not isinstance(confirmation, str) or confirmation != plan['confirmation']:
        raise ValidationError('Os dados do lote mudaram; recarregue a conferência antes de confirmar.')
    inv, net, position = source.investment, Decimal(plan['amount']), plan['position']
    wallet = Service.get_or_create_default_wallet(user)
    before = Service.snapshot_balances(user, [inv.pk, wallet.pk])
    operation = uuid4()
    day = event_date(cash.facts)
    notes = f'Vencimento confirmado pelo extrato #{cash.pk}, revisão {cash.revision}; lote #{inv.pk}. {evidence.strip()}'
    made = []
    def add(investment, kind, amount=0, **kwargs):
        m = Movement(user=user, investment=investment, date=day, type=kind, amount=amount,
                     operation_id=operation, notes=notes, **kwargs)
        m.full_clean()
        m.save()
        made.append(m)
        return m
    result = net - Decimal(plan['principal']) - position['unwithdrawn_income']
    if result:
        add(inv, 'rendimento' if result > 0 else 'custo', abs(result))
    # Preserve valuations already recognized; settlement leaves this full lot at zero.
    add(inv, 'atualizacao', current_value=net, quantity=Decimal(plan['quantity']))
    add(inv, 'resgate', net, quantity=Decimal(plan['quantity']), redemption_principal=Decimal(plan['principal']))
    funding = add(wallet, 'aporte', net)
    inv.status = 'closed'
    inv.save(update_fields=['status'])
    Service.validate_balances(user, [inv.pk, wallet.pk], before)
    final = InvestmentService.get_position(inv)
    if any(final[key] != 0 for key in ('value', 'quantity', 'remaining_principal')):
        raise ValidationError('Há avaliações ou movimentos posteriores que impedem encerrar este lote. Confira o histórico.')
    review = InvestmentCashReview.objects.create(cash=cash, revision=cash.revision, action='apply', automatic=False,
        evidence=f'{notes} Principal R$ {plan["principal"]}; recebido R$ {plan["amount"]}; resultado líquido R$ {plan["net_gain"]}; conferência {confirmation}.')
    review.movements.set(made)
    from investments.services.operation import InvestmentOperationService
    InvestmentOperationService.for_cash_review(review, kind='maturity', description=f'Vencimento de {inv}')
    return review, funding
