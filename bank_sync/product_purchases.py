"""Product level detail for purchases imported from Pluggy."""

from decimal import Decimal, ROUND_DOWN

from dateutil.relativedelta import relativedelta
from django.core.exceptions import ValidationError
from django.db import transaction

from statement.models import ProductPurchase, ProductPurchaseItem, Transaction

from .models import ExternalTransaction
from .services import money, source_date


def clean_items(raw):
    if not isinstance(raw, list) or not raw:
        raise ValidationError('Inclua ao menos um produto ou desative o detalhamento por produtos.')
    if len(raw) > 100:
        raise ValidationError('Uma compra pode ter no máximo 100 produtos detalhados.')
    result = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValidationError('Dados de produto inválidos.')
        description = str(item.get('description') or '').strip()
        if not description or len(description) > 255:
            raise ValidationError('Informe o nome de cada produto (até 255 caracteres).')
        value = money(item.get('value'))
        if value <= 0 or value >= Decimal('10000000000'):
            raise ValidationError(f'O valor de “{description}” deve ser maior que zero e caber no limite financeiro suportado.')
        result.append((description, value))
    return result


def _product_occurrence(parent, group, item, amount, sequence, count):
    return Transaction.objects.create(
        user=parent.user,
        card=parent.card,
        card_number=parent.card_number,
        category=parent.category,
        subcategory=parent.subcategory,
        type='saida',
        value=float(amount),
        currency=parent.currency,
        posted_date=parent.posted_date,
        payment_date=parent.payment_date,
        description=item.description,
        original_description=parent.original_description,
        source_category=parent.source_category,
        source_type='pluggy_product',
        source_app=parent.source_app,
        event_type='purchase',
        installments_number=count if count > 1 else 0,
        paid=sequence if count > 1 else 0,
        effected=False,
        home_screen=parent.home_screen,
        product_purchase=group,
        product_item=item,
    )


@transaction.atomic
def create_product_purchase(user, row, parent, raw_items, count, current, due):
    items = clean_items(raw_items)
    facts = row.facts
    purchase_date = source_date(facts.get('purchase_date') or facts.get('date')) or parent.posted_date
    first_due = due - relativedelta(months=current - 1) if count > 1 else due
    source_amount = abs(money(facts['amount']))
    imported_total = source_amount * count
    if imported_total >= Decimal('10000000000000000'):
        raise ValidationError('O total importado excede o limite financeiro suportado.')
    group = ProductPurchase.objects.create(
        user=user,
        source_account_key=str(row.account_id),
        fingerprint=row.fingerprint,
        source_description=facts['description'][:255],
        source_amount=source_amount,
        purchase_date=purchase_date,
        imported_total=imported_total,
        card_number=parent.card_number,
        installment_count=count,
        first_payment_date=first_due,
        anchor_transaction=parent,
    )
    parents = {}
    for sequence in range(1, count + 1):
        if sequence == current:
            occurrence = parent
            occurrence.value = 0
            occurrence.product_purchase = group
            occurrence.save(update_fields=['value', 'product_purchase'])
        else:
            occurrence = Transaction.objects.create(
                user=user,
                card=parent.card,
                card_number=parent.card_number,
                category=parent.category,
                subcategory=parent.subcategory,
                type='saida',
                value=0,
                currency=parent.currency,
                posted_date=parent.posted_date,
                payment_date=first_due + relativedelta(months=sequence - 1),
                description=parent.description,
                original_description=parent.original_description,
                source_category=parent.source_category,
                source_type='pluggy',
                source_app=parent.source_app,
                event_type='purchase',
                installments_number=count if count > 1 else 0,
                paid=sequence if count > 1 else 0,
                effected=False,
                home_screen=parent.home_screen,
                product_purchase=group,
            )
        parents[sequence] = occurrence

    for description, total_value in items:
        item = ProductPurchaseItem.objects.create(purchase=group, description=description, total_value=total_value)
        monthly = (total_value / count).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
        distributed = Decimal('0.00')
        for sequence in range(1, count + 1):
            amount = total_value - distributed if sequence == count else monthly
            distributed += amount
            occurrence = parents[sequence]
            # The occurrence date is the card payment month for this installment.
            if count > 1:
                occurrence_payment_date = first_due + relativedelta(months=sequence - 1)
            else:
                occurrence_payment_date = first_due
            if occurrence.payment_date != occurrence_payment_date:
                occurrence.payment_date = occurrence_payment_date
                occurrence.save(update_fields=['payment_date'])
            _product_occurrence(occurrence, group, item, amount, sequence, count)

    link_known_installments(row, group, parents)
    return group


def _matches_group(row, group):
    facts = row.facts
    installment_count = facts.get('total') if facts.get('payment_type') == 'INSTALLMENT' else 1
    return (
        row.account_id == int(group.source_account_key)
        and row.fingerprint == group.fingerprint
        and facts.get('description', '')[:255] == group.source_description
        and abs(abs(money(facts.get('amount'))) - group.source_amount) <= Decimal('0.01') * group.installment_count
        and source_date(facts.get('purchase_date') or facts.get('date')) == group.purchase_date
        and installment_count == group.installment_count
        and facts.get('last_four') == (group.card_number.last_four_digits if group.card_number_id else '')
        and facts.get('payment_type') in ('SINGLE', 'INSTALLMENT')
        and facts.get('direction') == 'DEBIT'
        and facts.get('operation') in ('PAGAMENTO', 'TARIFA')
        and facts.get('currency') == 'BRL'
        and facts.get('status') in ('POSTED', 'PENDING')
    )


def find_product_group(row):
    if not row.fingerprint:
        return None
    groups = ProductPurchase.objects.filter(
        source_account_key=str(row.account_id), fingerprint=row.fingerprint
    ).select_related('card_number')
    matches = [group for group in groups if _matches_group(row, group)]
    return matches[0] if len(matches) == 1 else None


def group_occurrence(group, row):
    facts = row.facts
    sequence = facts.get('number') if facts.get('payment_type') == 'INSTALLMENT' else 0
    occurrences = group.transactions.filter(product_item__isnull=True)
    matches = list(occurrences.filter(paid=sequence)[:2])
    return matches[0] if len(matches) == 1 else None


def link_known_installments(row, group, parents=None):
    parents = parents or {parent.paid if parent.installments_number else 1: parent
                          for parent in group.transactions.filter(product_item__isnull=True)}
    candidates = ExternalTransaction.objects.filter(
        account=row.account, fingerprint=row.fingerprint, state='new', transaction__isnull=True
    ) if row.fingerprint else ExternalTransaction.objects.filter(pk=row.pk)
    for sibling in candidates:
        if not _matches_group(sibling, group):
            continue
        sequence = sibling.facts.get('number') if sibling.facts.get('payment_type') == 'INSTALLMENT' else 1
        parent = parents.get(sequence)
        if parent:
            sibling.transaction = parent
            sibling.state = 'imported'
            sibling.save(update_fields=['transaction', 'state'])


@transaction.atomic
def replace_product_items(group, raw_items):
    items = clean_items(raw_items) if raw_items else []
    group.transactions.filter(product_item__isnull=False).delete()
    group.items.all().delete()
    count = group.installment_count
    parents = list(group.transactions.filter(product_item__isnull=True).order_by('paid', 'pk'))
    if len(parents) != count:
        raise ValidationError('O agrupamento está incompleto e não pode ser atualizado com segurança.')
    parent_by_sequence = {parent.paid if count > 1 else 1: parent for parent in parents}
    for description, total_value in items:
        item = ProductPurchaseItem.objects.create(purchase=group, description=description, total_value=total_value)
        monthly = (total_value / count).quantize(Decimal('0.01'), rounding=ROUND_DOWN)
        distributed = Decimal('0.00')
        for sequence in range(1, count + 1):
            amount = total_value - distributed if sequence == count else monthly
            distributed += amount
            _product_occurrence(parent_by_sequence[sequence], group, item, amount, sequence, count)
    return items
