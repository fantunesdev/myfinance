from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from investments.models import Asset, Broker, Investment, InvestmentOperation, InvestmentTransaction
from investments.services.operation import InvestmentOperationService
from investments.services.investment import InvestmentService
from investments.services.transaction import InvestmentTransactionService
from login.models import User


class UnifiedInvestmentOperationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='unified-ops', email='unified-ops@test.invalid')
        self.broker = Broker.objects.create(user=self.user, description='Inter', kind='bank')
        self.asset = Asset.objects.create(
            user=self.user, description='Caixa BRL', symbol='CASH-BRL', asset_type='currency'
        )
        self.wallet = Investment.objects.create(
            user=self.user,
            asset=self.asset,
            broker=self.broker,
            description='Caixa de investimentos BRL',
            start_date=date(2026, 1, 1),
            default_wallet_for=self.user,
        )
        self.lci_asset = Asset.objects.create(
            user=self.user, description='LCI', asset_type='fixed_income', currency='BRL'
        )
        self.lci = Investment.objects.create(
            user=self.user,
            asset=self.lci_asset,
            broker=self.broker,
            description='LCI Inter',
            start_date=date(2026, 1, 1),
        )

    def credit(self, amount, *, day=date(2026, 12, 1), user=None):
        user = user or self.user
        wallet = self.wallet if user == self.user else InvestmentTransactionService.get_or_create_default_wallet(user)
        return InvestmentTransaction.objects.create(
            user=user, investment=wallet, date=day, type='aporte', amount=Decimal(str(amount))
        )

    def test_one_application_uses_five_explicit_origins(self):
        credits = [self.credit(value) for value in ('2000', '1000', '1000', '500', '500')]
        operation = InvestmentOperationService.apply_cash(
            self.user,
            date=date(2026, 12, 7),
            description='Aplicação LCI',
            destinations=[{'investment': self.lci, 'amount': '5000'}],
            allocations=[{'credit_id': row.pk, 'amount': row.amount} for row in credits],
        )

        self.assertEqual(operation.kind, 'application')
        self.assertEqual(operation.state, 'confirmed')
        self.assertEqual(operation.movements.count(), 2)
        self.assertEqual(operation.cash_allocations.count(), 5)
        self.assertEqual(sum((row.amount for row in operation.cash_allocations.all()), Decimal('0')), Decimal('5000'))
        self.assertEqual(InvestmentService.get_position(self.wallet)['value'], Decimal('0'))
        self.assertEqual(InvestmentService.get_position(self.lci)['value'], Decimal('5000'))

    def test_one_credit_can_fund_multiple_operations_without_exceeding_balance(self):
        credit = self.credit('5000')
        first = InvestmentOperationService.apply_cash(
            self.user,
            date=date(2026, 12, 7),
            destinations=[{'investment': self.lci, 'amount': '3000'}],
            allocations=[{'credit_id': credit.pk, 'amount': '3000'}],
        )
        second = InvestmentOperationService.apply_cash(
            self.user,
            date=date(2026, 12, 8),
            destinations=[{'investment': self.lci, 'amount': '2000'}],
            allocations=[{'credit_id': credit.pk, 'amount': '2000'}],
        )
        self.assertEqual(first.cash_allocations.get().credit_id, credit.pk)
        self.assertEqual(second.cash_allocations.get().credit_id, credit.pk)
        self.assertEqual(credit.cash_allocations_out.count(), 2)
        with self.assertRaises(ValidationError):
            InvestmentOperationService.apply_cash(
                self.user,
                date=date(2026, 12, 9),
                destinations=[{'investment': self.lci, 'amount': '1'}],
                allocations=[{'credit_id': credit.pk, 'amount': '1'}],
            )
        self.assertEqual(InvestmentService.get_position(self.lci)['value'], Decimal('5000'))
        self.assertEqual(InvestmentOperation.objects.filter(user=self.user).count(), 2)

    def test_one_liquidation_can_contain_multiple_purchase_destinations(self):
        second_asset = Asset.objects.create(
            user=self.user, description='LCI secundária', asset_type='fixed_income'
        )
        second_lci = Investment.objects.create(
            user=self.user, asset=second_asset, broker=self.broker,
            description='LCI Inter 2', start_date=date(2026, 1, 1),
        )
        credits = [self.credit('2500'), self.credit('2500')]
        operation = InvestmentOperationService.apply_cash(
            self.user,
            date=date(2026, 12, 7),
            destinations=[
                {'investment': self.lci, 'amount': '2500'},
                {'investment': second_lci, 'amount': '2500'},
            ],
            allocations=[{'credit_id': row.pk, 'amount': row.amount} for row in credits],
        )
        self.assertEqual(operation.movements.count(), 3)
        self.assertEqual(operation.cash_allocations.count(), 2)
        self.assertEqual(InvestmentService.get_position(self.lci)['value'], Decimal('2500'))
        self.assertEqual(InvestmentService.get_position(second_lci)['value'], Decimal('2500'))

    def test_invalid_funding_rolls_back_root_movements_and_reservations(self):
        credit = self.credit('1000')
        with self.assertRaises(ValidationError):
            InvestmentOperationService.apply_cash(
                self.user,
                date=date(2026, 12, 7),
                destinations=[{'investment': self.lci, 'amount': '1000'}],
                allocations=[{'credit_id': credit.pk, 'amount': '999'}],
            )
        self.assertFalse(InvestmentOperation.objects.exists())
        self.assertEqual(InvestmentTransaction.objects.count(), 1)
        self.assertFalse(credit.cash_allocations_out.exists())

    def test_foreign_owner_funding_is_rejected_without_writes(self):
        other = User.objects.create(username='other-unified-ops', email='other-unified-ops@test.invalid')
        foreign_credit = self.credit('1000', user=other)
        with self.assertRaises(ValidationError):
            InvestmentOperationService.apply_cash(
                self.user,
                date=date(2026, 12, 7),
                destinations=[{'investment': self.lci, 'amount': '1000'}],
                allocations=[{'credit_id': foreign_credit.pk, 'amount': '1000'}],
            )
        self.assertFalse(InvestmentOperation.objects.exists())
        self.assertEqual(InvestmentTransaction.objects.count(), 1)

    def test_valuation_policy_defaults_by_asset_class_and_allows_per_investment_override(self):
        self.assertEqual(self.lci.valuation_policy, 'pluggy')
        self.assertTrue(self.lci.accepts_pluggy_value)
        self.lci.valuation_policy_override = 'institution'
        self.lci.save(update_fields=['valuation_policy_override'])
        self.assertEqual(self.lci.valuation_policy, 'institution')
        self.assertFalse(self.lci.accepts_pluggy_value)
