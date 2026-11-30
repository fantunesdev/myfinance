import json
from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import TestCase, RequestFactory
from django.utils.dateparse import parse_datetime

from bank_sync.bank_maturities import maturity_options, register_maturity
from bank_sync.event_views import bank_review, event_list
from bank_sync.models import (BankConnection, ExternalInvestment, InvestmentCashEvidence,
                              InvestmentEvent, InvestmentSnapshot)
from investments.models import Asset, Investment, InvestmentTransaction as Movement
from investments.services.investment import InvestmentService
from investments.services.transaction import InvestmentTransactionService as Service
from login.models import User


class BankMaturityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='maturity', email='maturity@example.invalid')
        self.other = User.objects.create(username='other-maturity', email='other-maturity@example.invalid')
        self.connection = BankConnection.objects.create(user=self.user, item_id=uuid4())
        self.wallet = Service.get_or_create_default_wallet(self.user)
        asset = Asset.objects.create(user=self.user, description='LCI Inter', asset_type='fixed_income')
        self.lot = Investment.objects.create(user=self.user, asset=asset, broker=self.wallet.broker,
            description='LCI de maio', status='closed', start_date=date(2026, 5, 19), due_date=date(2026, 11, 23))
        Movement.objects.create(user=self.user, investment=self.lot, date=date(2026, 11, 11),
            type='aporte', amount='5280.47', quantity='528047')
        Movement.objects.create(user=self.user, investment=self.lot, date=date(2026, 11, 17),
            type='atualizacao', current_value='5578.87', quantity='528047')
        self.closing = Movement.objects.create(user=self.user, investment=self.lot, date=date(2026, 11, 24),
            type='atualizacao', current_value=0, quantity=0)
        self.source = ExternalInvestment.objects.create(connection=self.connection, external_id=uuid4(),
            investment=self.lot, reference_at=parse_datetime('2026-11-24T14:48:05Z'),
            facts={'name': 'LCI - BANCO INTER S.A', 'dueDate': '2026-11-23T03:00:00Z',
                   'status': 'TOTAL_WITHDRAWAL', 'balance': 0, 'quantity': 0})
        self.cash = InvestmentCashEvidence.objects.create(connection=self.connection,
            external_id=str(uuid4()), account_id=uuid4(), facts={
                'type': 'CREDIT', 'status': 'POSTED', 'currencyCode': 'BRL', 'amount': 5590.75,
                'description': 'Vencimento Renda Fixa - Lci Pre 180 Banco Inter S A',
                'date': '2026-11-23T03:58:58Z'})
        self.jcp = Movement.objects.create(user=self.user, investment=self.wallet,
            date=date(2026, 11, 23), type='aporte', amount='42.26')

    def confirm(self, **overrides):
        data = {'user': self.user, 'cash_id': self.cash.pk, 'revision': 1, 'source_id': self.source.pk,
                'confirmation': maturity_options(self.cash)[0]['confirmation'], 'evidence': 'Conferi o lote no banco.'}
        data.update(overrides)
        return register_maturity(**data)

    def test_preview_is_readonly_and_full_maturity_creates_the_missing_funding(self):
        before = list(Movement.objects.values())
        options = maturity_options(self.cash)
        self.assertEqual(options[0]['principal'], '5280.47')
        self.assertEqual(Decimal(options[0]['net_gain']), Decimal('310.28'))
        self.assertEqual(list(Movement.objects.values()), before)
        review, funding = self.confirm()
        self.assertFalse(review.automatic)
        self.assertEqual(funding.amount, Decimal('5590.75'))
        self.assertEqual(funding.date, date(2026, 11, 23))
        position = InvestmentService.get_position(self.lot)
        self.assertEqual((position['value'], position['remaining_principal'], position['quantity']), (0, 0, 0))
        self.assertEqual(position['income'], Decimal('310.28'))
        self.assertEqual(InvestmentService.get_position(self.wallet)['value'], Decimal('5633.01'))
        self.assertEqual(Movement.objects.filter(pk__in=[m['id'] for m in before]).count(), len(before))
        self.closing.refresh_from_db()
        self.assertEqual(self.closing.current_value, 0)
        request = RequestFactory().get('/', {'state': 'bank_history'}); request.user = self.user
        data = json.loads(event_list(request).content)
        self.assertEqual(data['bank_entries'][0]['review']['action'], 'apply')
        # A pending purchase now receives both the JCP and the redeemed money.
        event = InvestmentEvent.objects.create(connection=self.connection, external_id=str(uuid4()),
            facts={'type': 'BUY', 'date': '2026-11-24T00:00:00Z', 'netAmount': 5633.01})
        request = RequestFactory().get('/'); request.user = self.user
        credits = json.loads(event_list(request).content)['credits']
        self.assertEqual({c['id'] for c in credits}, {self.jcp.pk, funding.pk})
        self.assertEqual(sum(Decimal(c['available']) for c in credits), Decimal('5633.01'))

    def test_repeat_and_revised_receipt_do_not_duplicate_money(self):
        self.confirm()
        before = list(Movement.objects.values())
        for revision in (1, 2):
            self.cash.revision = revision; self.cash.save()
            with self.assertRaises(ValidationError):
                register_maturity(self.user, self.cash.pk, revision, self.source.pk, 'old', 'Conferi.')
        self.assertEqual(list(Movement.objects.values()), before)
        self.assertEqual(maturity_options(self.cash), [])

    def test_stale_preview_and_missing_evidence_are_rejected_atomically(self):
        token = maturity_options(self.cash)[0]['confirmation']
        self.source.facts['name'] = 'LCI Inter revisada'; self.source.save()
        before = list(Movement.objects.values())
        with self.assertRaises(ValidationError):
            self.confirm(confirmation=token)
        with self.assertRaises(ValidationError):
            self.confirm(evidence=' ')
        self.assertEqual(list(Movement.objects.values()), before)

    def test_other_user_cannot_confirm_and_an_existing_sale_must_be_linked(self):
        with self.assertRaises(InvestmentCashEvidence.DoesNotExist):
            self.confirm(user=self.other)
        Movement.objects.create(user=self.user, investment=self.lot, date=date(2026, 11, 23),
                                type='resgate', amount='5590.75')
        self.assertEqual(maturity_options(self.cash), [])
        with self.assertRaises(ValidationError):
            register_maturity(self.user, self.cash.pk, 1, self.source.pk, 'old', 'Conferi.')

    def test_future_positive_valuation_cannot_resurrect_the_matured_lot(self):
        self.closing.current_value = 1; self.closing.save()
        before = list(Movement.objects.values())
        with self.assertRaises(ValidationError):
            self.confirm()
        self.assertEqual(list(Movement.objects.values()), before)
        self.assertFalse(self.cash.reviews.exists())

    def test_closing_snapshot_on_settlement_day_does_not_erase_quantity_to_redeem(self):
        self.closing.date = date(2026, 11, 23); self.closing.save()
        InvestmentSnapshot.objects.create(external=self.source, movement=self.closing,
            reference_at=parse_datetime('2026-11-23T14:00:00Z'), fingerprint='closed',
            facts={'balance': 0, 'quantity': 0})
        self.confirm()
        position = InvestmentService.get_position(self.lot)
        self.assertEqual((position['value'], position['quantity'], position['remaining_principal']), (0, 0, 0))

    def test_wrong_maturity_date_and_baseline_are_not_offered(self):
        from bank_sync.models import InvestmentReconciliationBaseline
        self.lot.due_date = date(2026, 11, 22); self.lot.save()
        self.assertEqual(maturity_options(self.cash), [])
        self.lot.due_date = date(2026, 11, 23); self.lot.save()
        InvestmentReconciliationBaseline.objects.create(investment=self.lot,
            date=date(2026, 11, 23), evidence='Já incluído na abertura')
        self.assertEqual(maturity_options(self.cash), [])

    def test_wrong_connection_cannot_be_used_as_source(self):
        token = maturity_options(self.cash)[0]['confirmation']
        self.source.connection = BankConnection.objects.create(user=self.user, item_id=uuid4())
        self.source.save()
        before = list(Movement.objects.values())
        with self.assertRaises(ExternalInvestment.DoesNotExist):
            register_maturity(self.user, self.cash.pk, 1, self.source.pk, token, 'Conferi.')
        self.assertEqual(list(Movement.objects.values()), before)

    def test_api_requires_post_and_explicit_confirmation(self):
        request = RequestFactory().get('/'); request.user = self.user
        self.assertEqual(bank_review(request, self.cash.pk).status_code, 405)
        option = maturity_options(self.cash)[0]
        request = RequestFactory().post('/', json.dumps({'action': 'maturity', 'revision': 1,
            'source_id': self.source.pk, 'confirmation': option['confirmation'], 'evidence': 'Conferido.'}),
            content_type='application/json'); request.user = self.user
        self.assertEqual(bank_review(request, self.cash.pk).status_code, 200)
