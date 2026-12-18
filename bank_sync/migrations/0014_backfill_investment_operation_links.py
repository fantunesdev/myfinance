from datetime import date, datetime

from django.db import migrations


def parse_event_date(facts, fallback):
    for key in ('date', 'dateTime', 'postedAt', 'transactionDate'):
        value = facts.get(key)
        if not value:
            continue
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).date()
        except (AttributeError, TypeError, ValueError):
            try:
                return date.fromisoformat(value[:10])
            except (TypeError, ValueError):
                pass
    return fallback


def backfill_links(apps, schema_editor):
    Operation = apps.get_model('investments', 'InvestmentOperation')
    OperationMovement = apps.get_model('investments', 'InvestmentOperationMovement')
    Reconciliation = apps.get_model('bank_sync', 'ReconciledInvestmentOperation')
    CashReview = apps.get_model('bank_sync', 'InvestmentCashReview')
    BankTrade = apps.get_model('bank_sync', 'InvestmentBankTrade')
    CashAllocation = apps.get_model('bank_sync', 'CashAllocation')
    alias = schema_editor.connection.alias

    def attach(operation, movements):
        for movement in movements:
            existing = OperationMovement.objects.using(alias).filter(movement_id=movement.pk).first()
            role = existing.role if existing else 'primary'
            if existing and existing.operation_id != operation.pk:
                existing.delete()
            OperationMovement.objects.using(alias).get_or_create(
                operation_id=operation.pk, movement_id=movement.pk, role=role
            )

    def root_for(user_id, movements):
        ids = [movement.pk for movement in movements]
        if not ids:
            return None
        link = OperationMovement.objects.using(alias).filter(
            movement_id__in=ids, operation__user_id=user_id
        ).select_related('operation').order_by('operation_id').first()
        return link.operation if link else None

    for record in Reconciliation.objects.using(alias).select_related('event__connection').iterator(chunk_size=500):
        movements = list(record.movements.using(alias).all())
        if not movements:
            continue
        user_id = record.event.connection.user_id
        root = Operation.objects.using(alias).filter(pk=record.financial_operation_id, user_id=user_id).first()
        root = root or root_for(user_id, movements)
        if root is None:
            root = Operation.objects.using(alias).create(
                user_id=user_id,
                kind={'buy': 'purchase', 'purchase_group': 'purchase', 'sell': 'sale', 'income': 'income',
                      'maturity': 'maturity', 'transfer': 'transfer', 'tax': 'expense'}.get(record.kind, 'other'),
                state='confirmed' if record.state in ('applied', 'linked') else 'pending',
                date=parse_event_date(record.event.facts, record.created_at.date()),
                description=record.kind.replace('_', ' ').capitalize(),
                notes=record.evidence,
            )
        attach(root, movements)
        record.financial_operation_id = root.pk
        record.save(using=alias, update_fields=['financial_operation'])

    for review in CashReview.objects.using(alias).select_related('cash__connection').iterator(chunk_size=500):
        movements = list(review.movements.using(alias).all())
        if not movements:
            continue
        user_id = review.cash.connection.user_id
        root = Operation.objects.using(alias).filter(pk=review.financial_operation_id, user_id=user_id).first()
        root = root or root_for(user_id, movements)
        if root is None:
            root = Operation.objects.using(alias).create(
                user_id=user_id,
                kind='maturity' if review.action == 'apply' else 'other',
                state='confirmed' if review.action == 'apply' else 'pending',
                date=parse_event_date(review.cash.facts, review.created_at.date()),
                description='Vencimento' if review.action == 'apply' else 'Conferência bancária',
                notes=review.evidence,
            )
        attach(root, movements)
        review.financial_operation_id = root.pk
        review.save(using=alias, update_fields=['financial_operation'])

    for trade in BankTrade.objects.using(alias).iterator(chunk_size=500):
        operation_id = trade.reviews.using(alias).exclude(financial_operation_id__isnull=True).values_list(
            'financial_operation_id', flat=True
        ).first()
        if operation_id:
            trade.financial_operation_id = operation_id
            trade.save(using=alias, update_fields=['financial_operation'])

    for allocation in CashAllocation.objects.using(alias).filter(operation__isnull=True).iterator(chunk_size=1000):
        root = root_for(allocation.credit.user_id, [allocation.debit])
        if root:
            allocation.operation_id = root.pk
            allocation.save(using=alias, update_fields=['operation'])


class Migration(migrations.Migration):
    dependencies = [
        ('bank_sync', '0013_investment_operation_links'),
        ('investments', '0012_backfill_investment_operations'),
    ]
    operations = [migrations.RunPython(backfill_links, migrations.RunPython.noop)]
