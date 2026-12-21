from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.utils.decorators import method_decorator

from investments.models import InvestmentOperation, InvestmentOperationMovement
from investments.services.transaction import InvestmentTransactionService
from statement.views.base_view import BaseView


class InvestmentOperationHistoryView(BaseView):
    class_title = 'Histórico de operações'

    @method_decorator(login_required)
    def history(self, request):
        wallet = InvestmentTransactionService.get_default_wallet(request.user)
        operations = (
            InvestmentOperation.objects.filter(user=request.user, movement_links__isnull=False)
            .exclude(state='ignored')
            .distinct()
            .prefetch_related(
                Prefetch(
                    'movement_links',
                    queryset=InvestmentOperationMovement.objects.select_related(
                        'movement__investment__asset', 'movement__investment__broker'
                    ).order_by('id'),
                ),
                'cash_allocations__credit__investment',
                'cash_allocations__debit__investment',
                'reconciliations__cash_evidence__connection',
                'cash_reviews__cash__connection',
                'bank_trades__credit__connection',
                'bank_trades__debit__connection',
            )
        )
        rows = []
        for operation in operations:
            links = list(operation.movement_links.all())
            movements = [link.movement for link in links]
            economic = [m for m in movements if not wallet or m.investment_id != wallet.pk]
            total = sum((m.amount for m in economic), Decimal('0'))
            sources = list(operation.cash_allocations.all())
            assets = list(dict.fromkeys(m.investment.display_name for m in economic))
            evidence = []
            for reconciliation in operation.reconciliations.all():
                evidence.extend(
                    cash for cash in reconciliation.cash_evidence.all()
                    if cash.connection.user_id == request.user.pk
                )
            for review in operation.cash_reviews.all():
                if review.cash.connection.user_id == request.user.pk:
                    evidence.append(review.cash)
            for trade in operation.bank_trades.all():
                evidence.extend(
                    cash for cash in (trade.credit, trade.debit)
                    if cash.connection.user_id == request.user.pk
                )
            evidence_rows = list({item.pk: item for item in evidence}.values())
            rows.append({
                'operation': operation,
                'movements': movements,
                'sources': sources,
                'assets': assets,
                'total': total,
                'evidence': [
                    {
                        'date': item.facts.get('date') or item.facts.get('dateTime') or 'Data não informada',
                        'description': item.facts.get('description') or item.facts.get('name') or 'Comprovante bancário Pluggy',
                        'amount': item.facts.get('amount'),
                    }
                    for item in evidence_rows
                ],
            })
        return self._render(request, None, 'investments/operation_history.html', {'rows': rows})
