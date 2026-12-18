from collections import defaultdict

from django.db import migrations


def backfill_operations(apps, schema_editor):
    Operation = apps.get_model('investments', 'InvestmentOperation')
    OperationMovement = apps.get_model('investments', 'InvestmentOperationMovement')
    Movement = apps.get_model('investments', 'InvestmentTransaction')
    alias = schema_editor.connection.alias
    groups = defaultdict(list)
    rows = Movement.objects.using(alias).select_related('investment__asset').order_by('user_id', 'date', 'id')
    for movement in rows.iterator(chunk_size=1000):
        # Provider snapshots are balance observations, not economic operations.
        if movement.type == 'atualizacao' and not movement.affects_value:
            continue
        key = ('legacy', movement.user_id, str(movement.operation_id)) if movement.operation_id else (
            'movement', movement.user_id, movement.pk
        )
        groups[key].append(movement)

    for key, movements in groups.items():
        kinds = {movement.type for movement in movements}
        if kinds == {'aporte', 'resgate'} and len({m.investment_id for m in movements}) > 1:
            wallet_leg = any(m.investment.default_wallet_for_id == m.user_id for m in movements)
            kind = 'application' if wallet_leg else 'transfer'
        else:
            movement = movements[0]
            is_wallet = movement.investment.default_wallet_for_id == movement.user_id
            if movement.type == 'aporte':
                kind = 'other' if is_wallet else ('application' if movement.investment.asset.asset_type == 'fixed_income' else 'purchase')
            elif movement.type == 'resgate':
                kind = 'other' if is_wallet else 'redemption'
            elif movement.type == 'rendimento':
                kind = 'income'
            elif movement.type == 'custo':
                kind = 'expense'
            else:
                kind = 'valuation'
        user_id = movements[0].user_id
        label = ', '.join(dict.fromkeys(m.investment.description for m in movements))[:180]
        operation = Operation.objects.using(alias).create(
            user_id=user_id,
            kind=kind,
            state='confirmed',
            date=min(m.date for m in movements),
            description=label,
            notes='Migrada do histórico financeiro existente.',
        )
        links = []
        for movement in movements:
            is_wallet = movement.investment.default_wallet_for_id == user_id
            role = 'source' if is_wallet and movement.type == 'resgate' else (
                'destination' if is_wallet and movement.type == 'aporte' else 'primary'
            )
            links.append(OperationMovement(operation_id=operation.pk, movement_id=movement.pk, role=role))
        OperationMovement.objects.using(alias).bulk_create(links)


class Migration(migrations.Migration):
    dependencies = [('investments', '0011_investment_valuation_policy_override')]
    operations = [migrations.RunPython(backfill_operations, migrations.RunPython.noop)]
