from datetime import date

from django.test import TestCase

from investments.models import Asset, Broker, Investment
from login.models import User


class AssetInvestmentModelTests(TestCase):
    def test_asset_groups_multiple_investments_across_brokers(self):
        user = User.objects.create(username='asset-group', email='asset-group@example.invalid')
        asset = Asset.objects.create(user=user, description='LCI pré 180 dias', asset_type='fixed_income')
        inter = Broker.objects.create(user=user, description='Banco Inter', kind='bank')
        itau = Broker.objects.create(user=user, description='Itaú', kind='bank')
        first = Investment.objects.create(
            user=user, asset=asset, broker=inter, description='Reserva', start_date=date(2026, 12, 7)
        )
        second = Investment.objects.create(
            user=user, asset=asset, broker=itau, description='', start_date=date(2026, 12, 8)
        )

        self.assertEqual(asset.investments.count(), 2)
        self.assertEqual(str(first), 'Reserva')
        self.assertEqual(second.display_name, 'LCI pré 180 dias · 08/12/2026 · Itaú')

