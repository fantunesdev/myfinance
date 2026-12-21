import json
from datetime import date
from uuid import uuid4

from django.test import RequestFactory, TestCase
from django.utils import timezone

from bank_sync.event_views import event_list
from bank_sync.models import (
    BankConnection,
    ExternalInvestment,
    InvestmentCashEvidence,
    InvestmentEvent,
    InvestmentHistoryJob,
    InvestmentOperationEvent,
    ReconciledInvestmentOperation,
)
from investments.models import Asset, Investment, InvestmentTransaction
from investments.services.transaction import InvestmentTransactionService
from login.models import User


class InvestmentEventListTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='event-view', email='event-view@example.invalid')
        self.other = User.objects.create(username='event-other', email='event-other@example.invalid')
        self.connection = BankConnection.objects.create(user=self.user, item_id=uuid4())
        self.other_connection = BankConnection.objects.create(user=self.other, item_id=uuid4())
        self.wallet = InvestmentTransactionService.get_or_create_default_wallet(self.user)
        asset = Asset.objects.create(
            user=self.user, description='Ação de teste', symbol='TEST3', asset_type='variable_income'
        )
        self.investment = Investment.objects.create(
            user=self.user,
            asset=asset,
            broker=self.wallet.broker,
            description='Ação TEST3',
            start_date=date(2020, 1, 1),
        )
        self.source = ExternalInvestment.objects.create(
            connection=self.connection, external_id=uuid4(), investment=self.investment, facts={'name': 'TEST3'}
        )
        self.job = InvestmentHistoryJob.objects.create(
            connection=self.connection, state='succeeded', finished_at=timezone.now()
        )

    def event(self, state='historical', **overrides):
        event = InvestmentEvent.objects.create(
            connection=self.connection,
            external_id=str(uuid4()),
            state=state,
            last_seen_job=self.job,
            facts={'date': '2026-11-01T00:00:00Z', 'type': 'INTEREST', 'amount': 10, 'netAmount': 10, **overrides},
        )
        event.investments.add(self.source)
        return event

    def get(self, **params):
        request = RequestFactory().get('/investimentos/conciliacao/eventos/', params)
        request.user = self.user
        response = event_list(request)
        return response.status_code, json.loads(response.content)

    def test_default_shows_only_pending_and_counts_resolved_separately(self):
        pending = self.event()
        self.event('applied')
        self.event('linked')
        self.event('ignored')
        self.event('conflict')
        InvestmentEvent.objects.create(
            connection=self.other_connection,
            external_id=str(uuid4()),
            state='new',
            facts={'date': '2026-11-01T00:00:00Z'},
        )
        status, data = self.get()
        self.assertEqual(status, 200)
        self.assertEqual(data['filter'], 'pending')
        self.assertEqual(data['count'], 2)
        self.assertEqual(data['summary'], {'pending': 2, 'resolved': 3, 'total': 5, 'bank_pending': 0, 'bank_prior': 0})
        self.assertEqual({e['state'] for e in data['events']}, {'historical', 'conflict'})
        self.assertIn(pending.pk, [e['id'] for e in data['events']])

    def test_no_pending_does_not_return_the_first_page_of_history(self):
        for unused in range(21):
            self.event('applied')
        status, data = self.get()
        self.assertEqual((status, data['count'], data['events']), (200, 0, []))
        self.assertEqual(data['summary']['resolved'], 21)
        self.assertEqual(data['credits'], [])
        status, history = self.get(state='resolved')
        self.assertEqual((status, history['count'], len(history['events']), history['pages']), (200, 21, 20, 2))
        status, last = self.get(state='resolved', page=999)
        self.assertEqual((status, last['page'], len(last['events'])), (200, 2, 1))

    def test_bank_statement_redemption_and_crypto_purchase_visible_without_investment_event(self):
        for kind, amount, description in [
            ('CREDIT', 1184.90, 'Resgate - Cdb Porq Obj Banco Inter S A'),
            ('DEBIT', -1184.90, 'Compra - Criptomoedas'),
        ]:
            InvestmentCashEvidence.objects.create(
                connection=self.connection, external_id=str(uuid4()), account_id=uuid4(),
                facts={'date': '2026-11-16T00:00:00Z', 'type': kind, 'amount': amount,
                       'description': description, 'status': 'POSTED', 'currencyCode': 'BRL'},
            )
        before = list(InvestmentTransaction.objects.values())
        status, data = self.get(state='bank')
        self.assertEqual((status, data['count'], data['summary']['bank_pending']), (200, 2, 2))
        self.assertEqual(data['summary']['pending'], 0)
        self.assertEqual(data['events'], [])
        self.assertEqual({row['facts']['type'] for row in data['bank_entries']}, {'CREDIT', 'DEBIT'})
        self.assertEqual(list(InvestmentTransaction.objects.values()), before)
        self.assertFalse(InvestmentEvent.objects.exists())
        self.assertEqual(self.get()[1]['bank_entries'], [])

    def test_bank_statement_filter_excludes_other_users_settled_and_noninvestment_rows(self):
        event = self.event('linked')
        operation = ReconciledInvestmentOperation.objects.create(
            event=event, kind='sell', state='linked', evidence='Conferido'
        )
        for connection, overrides, linked in [
            (self.other_connection, {}, False),
            (self.connection, {}, True),
            (self.connection, {'status': 'PENDING'}, False),
            (self.connection, {'currencyCode': 'USD'}, False),
            (self.connection, {'description': 'Compra supermercado'}, False),
            (self.connection, {'type': 'CREDIT'}, False),
        ]:
            row = InvestmentCashEvidence.objects.create(
                connection=connection, external_id=str(uuid4()), account_id=uuid4(),
                facts={'date': '2026-11-16T00:00:00Z', 'type': 'DEBIT', 'amount': -10,
                       'description': 'Compra - Criptomoedas', 'status': 'POSTED',
                       'currencyCode': 'BRL', **overrides},
            )
            if linked:
                row.operations.add(operation)
        self.assertEqual(self.get(state='bank')[1]['bank_entries'], [])

    def test_bank_statement_tab_is_paginated_newest_first(self):
        for day in range(1, 23):
            InvestmentCashEvidence.objects.create(
                connection=self.connection, external_id=str(uuid4()), account_id=uuid4(),
                facts={'date': f'2026-11-{day:02d}T00:00:00Z', 'type': 'CREDIT', 'amount': 10,
                       'description': 'Resgate - CDB', 'status': 'POSTED', 'currencyCode': 'BRL'},
            )
        status, data = self.get(state='bank')
        self.assertEqual((status, data['count'], len(data['bank_entries']), data['pages']), (200, 22, 20, 2))
        self.assertEqual(data['bank_entries'][0]['facts']['date'][:10], '2026-11-22')
        self.assertEqual(len(self.get(state='bank', page=2)[1]['bank_entries']), 2)

    def test_resolved_provento_uses_confirmed_classification_and_readonly_evidence(self):
        event = self.event('applied', type='SELL', description='Rendimento')
        operation = ReconciledInvestmentOperation.objects.create(
            event=event, kind='income', state='applied', evidence='Crédito comprovado'
        )
        movement = InvestmentTransaction.objects.create(
            user=self.user,
            investment=self.investment,
            date=date(2026, 11, 1),
            type='rendimento',
            amount=10,
            affects_value=False,
        )
        operation.movements.add(movement)
        cash = InvestmentCashEvidence.objects.create(
            connection=self.connection,
            external_id=str(uuid4()),
            account_id=uuid4(),
            facts={'date': '2026-11-01T00:00:00Z', 'amount': 10, 'type': 'CREDIT', 'description': 'Dividendos TEST3'},
        )
        operation.cash_evidence.add(cash)
        status, data = self.get(state='resolved')
        row = data['events'][0]
        self.assertEqual((status, row['kind'], row['source_kind']), (200, 'income', 'ambiguous'))
        self.assertEqual(row['operation']['id'], operation.pk)
        self.assertEqual([m['id'] for m in row['matched_movements']], [movement.pk])
        self.assertEqual(row['settlements'][0]['facts']['amount'], 10)
        self.assertEqual(row['candidates'], [])
        self.assertEqual(row['cash_candidates'], [])
        self.assertEqual(data['credits'], [])

    def test_group_member_gets_its_operation_and_confirmed_purchase_kind(self):
        parent = self.event('linked', type='BUY')
        child = self.event('linked', type='BUY')
        operation = ReconciledInvestmentOperation.objects.create(
            event=parent, kind='purchase_group', state='linked', evidence='Liquidação agrupada'
        )
        InvestmentOperationEvent.objects.create(event=child, operation=operation)
        status, data = self.get(state='resolved')
        row = next(e for e in data['events'] if e['id'] == child.pk)
        self.assertEqual(status, 200)
        self.assertEqual(row['kind'], 'buy')
        self.assertEqual(row['operation']['id'], operation.pk)
        self.assertEqual(row['operation']['event_count'], 2)

    def test_history_evidence_never_leaks_foreign_user_records(self):
        event = self.event('applied')
        operation = ReconciledInvestmentOperation.objects.create(
            event=event, kind='income', state='applied', evidence='Conferido'
        )
        foreign_wallet = InvestmentTransactionService.get_or_create_default_wallet(self.other)
        foreign = InvestmentTransaction.objects.create(
            user=self.other,
            investment=foreign_wallet,
            date=date(2026, 11, 1),
            type='aporte',
            amount=99,
            notes='PRIVATE',
        )
        foreign_cash = InvestmentCashEvidence.objects.create(
            connection=self.other_connection,
            external_id=str(uuid4()),
            account_id=uuid4(),
            facts={'description': 'PRIVATE'},
        )
        operation.movements.add(foreign)
        operation.cash_evidence.add(foreign_cash)
        status, data = self.get(state='resolved')
        self.assertEqual(status, 200)
        self.assertEqual(data['events'][0]['matched_movements'], [])
        self.assertEqual(data['events'][0]['settlements'], [])
        self.assertNotIn('PRIVATE', json.dumps(data))

    def test_foreign_mapping_is_not_exposed_as_a_candidate_or_title(self):
        foreign_wallet = InvestmentTransactionService.get_or_create_default_wallet(self.other)
        foreign_wallet.description = 'PRIVATE-TITLE'
        foreign_wallet.save()
        self.source.investment = foreign_wallet
        self.source.save()
        self.event()
        status, data = self.get()
        self.assertEqual(status, 200)
        self.assertFalse(data['events'][0]['mapped'])
        self.assertEqual(data['events'][0]['candidates'], [])
        self.assertNotIn('PRIVATE-TITLE', json.dumps(data))

    def test_bad_filter_returns_validation_error(self):
        status, unused = self.get(state='not-a-state')
        self.assertEqual(status, 400)

    def test_default_empty_filter_and_explicit_all_have_distinct_meanings(self):
        self.event('applied')
        self.assertEqual(self.get(state='')[1]['count'], 0)
        self.assertEqual(self.get(state='all')[1]['count'], 1)

    def test_new_purchase_only_offers_usable_debits_and_purchase_records(self):
        self.event('new', type='BUY')
        InvestmentTransaction.objects.create(
            user=self.user, investment=self.investment, date=date(2026, 11, 1), type='atualizacao', current_value=500
        )
        for direction, status, currency in [
            ('CREDIT', 'POSTED', 'BRL'),
            ('DEBIT', 'PENDING', 'BRL'),
            ('DEBIT', 'POSTED', 'USD'),
            ('DEBIT', 'POSTED', 'BRL'),
        ]:
            InvestmentCashEvidence.objects.create(
                connection=self.connection,
                external_id=str(uuid4()),
                account_id=uuid4(),
                facts={
                    'date': '2026-11-01T00:00:00Z',
                    'type': direction,
                    'description': 'Aplicação - LCI teste' if direction == 'DEBIT' and status == 'POSTED' and currency == 'BRL' else 'Pagamento efetuado - Pagamento Fatura',
                    'status': status,
                    'currencyCode': currency,
                    'amount': 10,
                },
            )
        status, data = self.get()
        row = data['events'][0]
        self.assertEqual(status, 200)
        self.assertEqual(row['candidates'], [])
        self.assertEqual(len(row['cash_candidates']), 1)
        self.assertEqual(row['cash_candidates'][0]['facts']['type'], 'DEBIT')
        self.assertEqual(row['cash_candidates'][0]['facts']['status'], 'POSTED')
        self.assertEqual(row['cash_candidates'][0]['facts']['currencyCode'], 'BRL')

    def test_unmapped_event_offers_only_owned_active_investments_as_explicit_destinations(self):
        self.source.investment = None
        self.source.save(update_fields=['investment'])
        ExternalInvestment.objects.create(
            connection=self.connection, external_id=uuid4(), investment=self.investment, facts={'name': 'TEST3'}
        )
        available = Investment.objects.create(
            user=self.user, asset=self.investment.asset, broker=self.investment.broker,
            description='Outra aplicação', start_date=date(2026, 10, 1),
        )
        Investment.objects.create(
            user=self.other, asset=Asset.objects.create(
                user=self.other, description='Outro ativo', asset_type='fixed_income'
            ), broker=InvestmentTransactionService.get_or_create_default_wallet(self.other).broker,
            description='Investimento de outra pessoa', start_date=date(2026, 10, 1),
        )
        event = self.event('new', type='BUY')

        status, data = self.get()

        row = next(item for item in data['events'] if item['id'] == event.pk)
        self.assertEqual(status, 200)
        self.assertFalse(row['mapped'])
        self.assertEqual([item['id'] for item in row['investment_options']], [available.pk])
        self.assertIn('início 01/10/2026', row['investment_options'][0]['label'])

    def test_fixed_income_candidates_use_dates_rate_and_original_principal(self):
        self.source.investment = None
        self.source.facts = {
            'type': 'FIXED_INCOME', 'name': 'LCI BANCO',
            'purchaseDate': '2026-12-07T00:00:00Z', 'dueDate': '2027-12-07T00:00:00Z',
            'amountOriginal': 1000, 'rateType': 'CDI', 'rate': 100,
        }
        self.source.save(update_fields=['investment', 'facts'])
        ExternalInvestment.objects.create(
            connection=self.connection, external_id=uuid4(), investment=self.investment, facts={'type': 'EQUITY'}
        )
        asset = Asset.objects.create(user=self.user, description='LCI pré 360 dias', asset_type='fixed_income')
        exact = Investment.objects.create(
            user=self.user, asset=asset, broker=self.investment.broker, description='',
            start_date=date(2026, 12, 7), due_date=date(2027, 12, 7), rate_type='CDI', rate=100,
        )
        InvestmentTransaction.objects.create(
            user=self.user, investment=exact, date=date(2026, 12, 7), type='aporte', amount=1000
        )
        mismatched = Investment.objects.create(
            user=self.user, asset=asset, broker=self.investment.broker, description='Outra taxa',
            start_date=date(2026, 12, 7), due_date=date(2027, 12, 7), rate_type='CDI', rate=99,
        )
        InvestmentTransaction.objects.create(
            user=self.user, investment=mismatched, date=date(2026, 12, 7), type='aporte', amount=1000
        )
        event = self.event('new', type='BUY')

        status, data = self.get()

        row = next(item for item in data['events'] if item['id'] == event.pk)
        self.assertEqual(status, 200)
        self.assertEqual([item['id'] for item in row['investment_options']], [exact.pk])
        self.assertIn('aplicado R$ 1.000,00', row['investment_options'][0]['label'])
