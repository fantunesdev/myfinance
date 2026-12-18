from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, TestCase

from bank_sync.models import BankConnection, InvestmentCashEvidence, InvestmentEvent, ReconciledInvestmentOperation
from investments.models import Asset, Broker, Investment, InvestmentTransaction
from investments.services.operation import InvestmentOperationService
from investments.services.transaction import InvestmentTransactionService
from investments.views.operation import InvestmentOperationHistoryView
from login.models import User


class InvestmentOperationHistoryTests(TestCase):
    def test_history_shows_registered_operation_and_excludes_unrelated_bank_records(self):
        user = User.objects.create(username='operation-history', email='operation-history@test.invalid')
        wallet = InvestmentTransactionService.get_or_create_default_wallet(user)
        asset = Asset.objects.create(user=user, description='LCI', asset_type='fixed_income')
        investment = Investment.objects.create(
            user=user, asset=asset, broker=wallet.broker, description='LCI Inter',
            start_date=date(2026, 1, 1),
        )
        credit = InvestmentTransaction.objects.create(
            user=user, investment=wallet, date=date(2026, 12, 1), type='aporte', amount=Decimal('1000')
        )
        operation = InvestmentOperationService.apply_cash(
            user, date=date(2026, 12, 7), description='Aplicação de LCI',
            destinations=[{'investment': investment, 'amount': '1000'}],
            allocations=[{'credit_id': credit.pk, 'amount': '1000'}],
        )
        connection = BankConnection.objects.create(user=user, item_id=uuid4())
        event = InvestmentEvent.objects.create(
            connection=connection, external_id='operation-history-event',
            facts={'date': '2026-12-07T08:44:28.000Z', 'type': 'BUY'},
        )
        reconciliation = ReconciledInvestmentOperation.objects.create(
            event=event, kind='buy', state='applied', evidence='Extrato conferido',
            financial_operation=operation,
        )
        cash = InvestmentCashEvidence.objects.create(
            connection=connection, external_id='operation-history-cash', account_id=uuid4(),
            facts={
                'date': '2026-12-07T08:44:28.000Z', 'type': 'CREDIT', 'amount': 21.83,
                'status': 'POSTED', 'description': 'JCP recebido', 'currencyCode': 'BRL',
            },
        )
        reconciliation.cash_evidence.add(cash)

        request = RequestFactory().get('/investimentos/operacoes/')
        SessionMiddleware(lambda value: value).process_request(request)
        MessageMiddleware(lambda value: value).process_request(request)
        request.user = user
        response = InvestmentOperationHistoryView().history(request)

        self.assertContains(response, 'Histórico de operações')
        self.assertContains(response, 'Aplicação de LCI')
        self.assertContains(response, 'LCI Inter')
        self.assertContains(response, '2026-12-07T08:44:28.000Z')
        self.assertContains(response, 'JCP recebido')
        self.assertContains(response, '21,83')
        self.assertEqual(operation.movements.count(), 2)
