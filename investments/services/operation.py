from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.db.models import Q
from decimal import Decimal

from investments.events import investment_atomic
from investments.models import InvestmentOperation, InvestmentOperationMovement, InvestmentTransaction
from investments.services.base import InvestmentBaseService


class InvestmentOperationService(InvestmentBaseService):
    """Coordinates economic operations; movements remain the accounting ledger."""

    @classmethod
    @investment_atomic()
    def create(
        cls, user, *, kind, date, movements=(), state='confirmed', description='', notes='',
        idempotency_key='', supersedes=None, roles=None,
    ):
        get_user_model().objects.select_for_update().get(pk=user.pk)
        if not isinstance(movements, (list, tuple, set)):
            raise ValidationError('Os movimentos da operação devem ser uma coleção explícita.')
        movement_ids = [int(item.pk if isinstance(item, InvestmentTransaction) else item) for item in movements]
        if len(movement_ids) != len(set(movement_ids)):
            raise ValidationError('Um movimento não pode ser repetido na mesma operação.')
        rows = list(
            InvestmentTransaction.objects.select_for_update()
            .filter(user=user, pk__in=movement_ids)
            .select_related('investment')
        )
        if len(rows) != len(movement_ids):
            raise ValidationError('Todos os movimentos devem pertencer ao usuário da operação.')
        if supersedes and supersedes.user_id != user.pk:
            raise ValidationError('A operação original pertence a outro usuário.')

        operation = None
        if idempotency_key:
            operation = InvestmentOperation.objects.filter(
                user=user, idempotency_key=idempotency_key
            ).first()
            if operation and (operation.kind != kind or operation.date != date):
                raise ValidationError('A referência da operação já foi usada com outros dados.')
        if operation is None:
            operation = InvestmentOperation(
                user=user,
                kind=kind,
                state=state,
                date=date,
                description=description,
                notes=notes,
                idempotency_key=idempotency_key or None,
                supersedes=supersedes,
            )
            operation.full_clean()
            operation.save()

        cls.attach_movements(operation, rows, roles=roles)
        return operation

    @classmethod
    @investment_atomic()
    def attach_movements(cls, operation, movements, *, roles=None):
        get_user_model().objects.select_for_update().get(pk=operation.user_id)
        operation = InvestmentOperation.objects.select_for_update().get(
            pk=operation.pk, user_id=operation.user_id
        )
        movement_ids = [int(item.pk if isinstance(item, InvestmentTransaction) else item) for item in movements]
        if len(movement_ids) != len(set(movement_ids)):
            raise ValidationError('Um movimento não pode ser repetido na mesma operação.')
        rows = list(InvestmentTransaction.objects.select_for_update().filter(
            user_id=operation.user_id, pk__in=movement_ids
        ))
        if len(rows) != len(movement_ids):
            raise ValidationError('A operação não pode associar movimentos de outro usuário.')
        role_map = roles or {}
        existing = set(operation.movement_links.values_list('movement_id', flat=True))
        links = []
        for movement in rows:
            if movement.pk in existing:
                continue
            links.append(InvestmentOperationMovement(
                operation=operation,
                movement=movement,
                role=role_map.get(movement.pk, 'primary'),
            ))
        if links:
            InvestmentOperationMovement.objects.bulk_create(links)
        return operation

    @classmethod
    @investment_atomic()
    def confirm(cls, user, operation_id):
        cls.lock_user(user)
        operation = InvestmentOperation.objects.select_for_update().get(pk=operation_id, user=user)
        if operation.state not in ('pending', 'review'):
            raise ValidationError('Somente uma operação pendente ou em revisão pode ser confirmada.')
        operation.state = 'confirmed'
        operation.save(update_fields=['state'])
        return operation

    @classmethod
    @investment_atomic()
    def request_review(cls, user, operation_id, reason):
        cls.lock_user(user)
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError('Informe o motivo da revisão.')
        operation = InvestmentOperation.objects.select_for_update().get(pk=operation_id, user=user)
        if operation.state not in ('pending', 'confirmed'):
            raise ValidationError('A operação não pode ser colocada em revisão neste estado.')
        operation.state = 'review'
        operation.notes = '\n'.join(part for part in (operation.notes, reason.strip()) if part)
        operation.save(update_fields=['state', 'notes'])
        return operation

    @classmethod
    def refresh_dates_for_movements(cls, movements):
        operation_ids = set()
        for movement in movements:
            operation_ids.update(movement.financial_operations.values_list('pk', flat=True))
        for operation in InvestmentOperation.objects.filter(pk__in=operation_ids):
            first_date = operation.movements.order_by('date', 'pk').values_list('date', flat=True).first()
            if first_date and first_date != operation.date:
                operation.date = first_date
                operation.save(update_fields=['date'])

    @classmethod
    def refresh_dates_for_movements(cls, movements):
        operation_ids = set()
        for movement in movements:
            operation_ids.update(movement.financial_operations.values_list('pk', flat=True))
        for operation in InvestmentOperation.objects.filter(pk__in=operation_ids):
            first_date = operation.movements.order_by('date', 'pk').values_list('date', flat=True).first()
            if first_date and first_date != operation.date:
                operation.date = first_date
                operation.save(update_fields=['date'])

    @classmethod
    def manual_kind(cls, movement):
        return {
            'aporte': 'application',
            'resgate': 'redemption',
            'rendimento': 'income',
            'custo': 'expense',
            'atualizacao': 'valuation',
        }[movement.type]

    @classmethod
    def root_for_movements(cls, user, movements):
        ids = [int(item.pk if isinstance(item, InvestmentTransaction) else item) for item in movements]
        roots = list(InvestmentOperation.objects.filter(
            user=user, movement_links__movement_id__in=ids
        ).distinct().order_by('pk'))
        if len(roots) > 1:
            raise ValidationError('Os movimentos pertencem a operações diferentes. Revise o agrupamento antes de conciliar.')
        return roots[0] if roots else None

    @classmethod
    def for_reconciliation(cls, reconciliation):
        from bank_sync.investment_events import event_date
        from bank_sync.models import InvestmentBankTrade

        reconciliation.refresh_from_db()
        if reconciliation.financial_operation_id:
            return reconciliation.financial_operation
        cash_ids = list(reconciliation.cash_evidence.values_list('pk', flat=True))
        trades = list(InvestmentBankTrade.objects.filter(
            Q(credit_id__in=cash_ids) | Q(debit_id__in=cash_ids)
        ).select_related('financial_operation')) if cash_ids else []
        roots = {trade.financial_operation_id: trade.financial_operation for trade in trades
                 if trade.financial_operation_id}
        if len(roots) > 1:
            raise ValidationError('As evidências já pertencem a operações diferentes.')
        root = next(iter(roots.values()), None)
        movements = list(reconciliation.movements.all())
        movement_root = cls.root_for_movements(reconciliation.event.connection.user, movements)
        if root and movement_root and root.pk != movement_root.pk:
            raise ValidationError('A evidência bancária e os movimentos já pertencem a operações diferentes.')
        root = root or movement_root
        event = reconciliation.event
        source = event.investments.filter(investment__user=reconciliation.event.connection.user).select_related(
            'investment__asset'
        ).first()
        source_asset_type = source.investment.asset.asset_type if source and source.investment_id else None
        kind = {
            'purchase_group': 'purchase',
            'buy': 'application' if source_asset_type == 'fixed_income' else 'purchase',
            'sell': 'sale',
            'income': 'income',
            'maturity': 'maturity',
            'transfer': 'transfer',
            'tax': 'expense',
        }.get(reconciliation.kind, 'other')
        if root is None:
            root = cls.create(
                reconciliation.event.connection.user,
                kind=kind,
                date=event_date(event.facts),
                state='confirmed' if reconciliation.state in ('applied', 'linked') else 'pending',
                description=reconciliation.kind.replace('_', ' ').capitalize(),
                notes=reconciliation.evidence,
                idempotency_key=f'pluggy-reconciliation:{reconciliation.pk}',
            )
        else:
            root.kind = kind
            root.state = 'confirmed' if reconciliation.state in ('applied', 'linked') else 'pending'
            root.date = event_date(event.facts)
            root.description = reconciliation.kind.replace('_', ' ').capitalize()
            root.notes = reconciliation.evidence
            root.save(update_fields=['kind', 'state', 'date', 'description', 'notes'])
        cls.attach_movements(root, movements)
        reconciliation.financial_operation = root
        reconciliation.save(update_fields=['financial_operation'])
        return root

    @classmethod
    def for_cash_review(cls, review, *, kind, description=''):
        review.refresh_from_db()
        if review.financial_operation_id:
            return review.financial_operation
        from bank_sync.investment_events import event_date

        movements = list(review.movements.all())
        root = cls.root_for_movements(review.cash.connection.user, movements)
        if root:
            root.kind = kind
            root.state = 'confirmed' if review.action == 'apply' else 'pending'
            root.date = event_date(review.cash.facts)
            root.description = description or kind.capitalize()
            root.notes = review.evidence
            root.save(update_fields=['kind', 'state', 'date', 'description', 'notes'])

        root = root or cls.create(
            review.cash.connection.user,
            kind=kind,
            date=event_date(review.cash.facts),
            state='confirmed' if review.action == 'apply' else 'pending',
            description=description or kind.capitalize(),
            notes=review.evidence,
            movements=movements,
            idempotency_key=f'pluggy-cash:{review.cash_id}:r{review.revision}',
        )
        review.financial_operation = root
        review.save(update_fields=['financial_operation'])
        return root

    @classmethod
    def for_bank_trade(cls, trade, movements):
        if trade.financial_operation_id:
            return trade.financial_operation
        from bank_sync.investment_events import event_date

        root = cls.root_for_movements(trade.investment.user, movements)

        root = root or cls.create(
            trade.investment.user,
            kind='purchase',
            date=event_date(trade.debit.facts),
            state='confirmed' if trade.state == 'applied' else 'review',
            description=f'Compra de {trade.investment}',
            notes=trade.evidence,
            movements=list(movements),
            idempotency_key=f'pluggy-bank-trade:{trade.pk}',
        )
        if root:
            cls.attach_movements(root, movements)
        trade.financial_operation = root
        trade.save(update_fields=['financial_operation'])
        return root

    @classmethod
    @investment_atomic()
    def apply_cash(cls, user, *, date, destinations, allocations, description='', notes=''):
        """Apply one or more explicit cash credits to one or more investments."""
        from bank_sync.investment_events import allocate_cash
        from investments.services.investment import InvestmentService
        from investments.services.transaction import InvestmentTransactionService

        InvestmentTransactionService.lock_user(user)
        wallet = InvestmentTransactionService.get_or_create_default_wallet(user)
        if not destinations:
            raise ValidationError('Selecione pelo menos um investimento de destino.')
        parsed = []
        for item in destinations:
            investment_id = getattr(item.get('investment'), 'pk', item.get('investment'))
            try:
                amount = InvestmentTransactionService.positive_amount(item.get('amount'))
                from investments.models import Investment
                investment = Investment.objects.select_for_update().select_related('asset').get(
                    pk=investment_id, user=user, status='active'
                )
            except (TypeError, ValueError, Investment.DoesNotExist):
                raise ValidationError('Selecione investimentos ativos do usuário.') from None
            if investment.pk == wallet.pk or investment.asset.currency != 'BRL':
                raise ValidationError('O destino deve ser um investimento ativo em reais, diferente do caixa.')
            parsed.append({**item, 'investment': investment, 'amount': amount})

        total = sum((item['amount'] for item in parsed), Decimal('0'))
        if sum((InvestmentTransactionService.positive_amount(a.get('amount')) for a in allocations), Decimal('0')) != total:
            raise ValidationError('A soma das origens deve fechar exatamente o total aplicado.')
        when = date
        if InvestmentService.get_position(wallet, as_of=when)['value'] < total:
            raise ValidationError('Saldo insuficiente no caixa para esta data.')
        before = InvestmentTransactionService.snapshot_balances(
            user, [wallet.pk, *(item['investment'].pk for item in parsed)]
        )

        operation = cls.create(
            user,
            kind='application',
            date=when,
            state='confirmed',
            description=description or 'Aplicação de investimentos',
            notes=notes,
        )
        debit = InvestmentTransaction(
            user=user,
            investment=wallet,
            date=when,
            type='resgate',
            amount=total,
            notes=notes or description,
        )
        debit.full_clean()
        debit.save()
        allocate_cash(user, wallet, debit, when, allocations, operation=operation)

        created = [debit]
        roles = {debit.pk: 'source'}
        for item in parsed:
            movement = InvestmentTransaction(
                user=user,
                investment=item['investment'],
                date=when,
                due_date=item.get('due_date') or item['investment'].due_date,
                type='aporte',
                amount=item['amount'],
                quantity=item.get('quantity'),
                unit_price=item.get('unit_price'),
                notes=notes or description,
            )
            movement.full_clean()
            movement.save()
            created.append(movement)
            roles[movement.pk] = 'destination'

        cls.attach_movements(operation, created, roles=roles)
        InvestmentTransactionService.validate_balances(
            user, [wallet.pk, *(item['investment'].pk for item in parsed)], before
        )
        return operation

