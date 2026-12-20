from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.forms.models import model_to_dict
from rest_framework.test import APIRequestFactory, force_authenticate

from api.views.transaction import TransactionView
from investments.models import InvestmentTransaction
from statement.forms.core.installment import InstallmentForm
from statement.forms.core.transaction import TransactionForm
from statement.models import Installment, Transaction
from statement.services.core.installment import InstallmentService
from statement.utils.installments import MAX_INSTALLMENTS, installment_values


@pytest.mark.parametrize(
    'amount,count,expected',
    [
        ('100.00', 3, ('33.33', '33.33', '33.34')),
        ('0.05', 3, ('0.01', '0.02', '0.02')),
        ('-100.00', 3, ('-33.33', '-33.33', '-33.34')),
    ],
)
def test_plan_conserves_total_and_spreads_only_one_cent(amount, count, expected):
    values = installment_values(amount, count)
    assert values == tuple(map(Decimal, expected))
    assert sum(values) == Decimal(amount)


def test_service_rejects_count_before_mutating_first_entry(ledger, entry):
    first = entry(value=100, installments_number=MAX_INSTALLMENTS + 1)
    before = model_to_dict(first)
    with pytest.raises(ValidationError):
        InstallmentService.create(None, user=ledger.user, transaction=first)
    first.refresh_from_db()
    assert model_to_dict(first) == before
    assert not Installment.objects.exists()
    assert Transaction.objects.count() == 1


def test_form_and_api_reject_excessive_count(ledger):
    form = TransactionForm(ledger.user, {'installments_number': MAX_INSTALLMENTS + 1})
    assert not form.is_valid()
    assert 'installments_number' in form.errors
    request = APIRequestFactory().post(
        '/api/transactions/',
        {
            'description': f'Plano 1/{MAX_INSTALLMENTS + 1}',
        },
        format='json',
    )
    force_authenticate(request, user=ledger.user)
    response = TransactionView.as_view({'post': 'create'})(request)
    assert response.status_code == 400
    assert not Transaction.objects.exists()


def test_wallet_receives_exact_total_and_metadata_edit_preserves_residue(ledger, entry):
    ledger.subcategory.is_investment = True
    ledger.subcategory.save(update_fields=['is_investment'])
    first = entry(value=100, installments_number=3, observation='')
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    rows = plan.transaction_set.order_by('paid')
    assert [Decimal(str(v)) for v in rows.values_list('value', flat=True)] == [
        Decimal('33.33'),
        Decimal('33.33'),
        Decimal('33.34'),
    ]
    assert InvestmentTransaction.objects.filter(statement_transaction__installment=plan).aggregate(total=Sum('amount'))[
        'total'
    ] == Decimal('100.00')
    anchor = rows.first()
    data = model_to_dict(anchor)
    data.update(description='Descrição ajustada', reorder_posted_dates='False')
    form = InstallmentForm(ledger.user, data, instance=anchor)
    assert form.is_valid(), form.errors
    from types import SimpleNamespace

    InstallmentService.update_installment_plan(SimpleNamespace(user=ledger.user), form, rows)
    assert [Decimal(str(v)) for v in rows.values_list('value', flat=True)] == [
        Decimal('33.33'),
        Decimal('33.33'),
        Decimal('33.34'),
    ]
    assert InvestmentTransaction.objects.filter(statement_transaction__installment=plan).aggregate(total=Sum('amount'))[
        'total'
    ] == Decimal('100.00')


def test_reducing_plan_to_one_keeps_one_installment(ledger, entry):
    from types import SimpleNamespace

    first = entry(value=90, installments_number=3)
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    row = plan.transaction_set.order_by('paid').first()
    data = model_to_dict(row)
    data.update(installments_number=1, reorder_posted_dates='False')
    form = InstallmentForm(ledger.user, data, instance=row)
    assert form.is_valid(), form.errors

    InstallmentService.update_installment_plan(SimpleNamespace(user=ledger.user), form, plan.transaction_set.order_by('paid'))

    rows = list(plan.transaction_set.order_by('paid'))
    assert len(rows) == 1
    assert rows[0].paid == 1
    assert rows[0].installments_number == 1


def test_reducing_plan_to_zero_converts_it_to_one_purchase(ledger, entry):
    from types import SimpleNamespace

    first = entry(value=90, installments_number=3)
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    row = plan.transaction_set.order_by('paid').first()
    data = model_to_dict(row)
    data.update(installments_number=0, reorder_posted_dates='False')
    form = InstallmentForm(ledger.user, data, instance=row)
    assert form.is_valid(), form.errors

    InstallmentService.update_installment_plan(SimpleNamespace(user=ledger.user), form, plan.transaction_set.order_by('paid'))

    row.refresh_from_db()
    assert row.value == 90
    assert row.installment_id is None
    assert row.installments_number == 0
    assert row.paid == 0
    assert not plan.transaction_set.exists()


def test_api_retry_of_total_plan_does_not_duplicate_residue(ledger):
    payload = {
        'description': 'Plano 1/3',
        'value': '100.00',
        'installment_value_mode': 'total',
        'posted_date': '2026-11-05',
        'account': ledger.account.pk,
        'category': ledger.category.pk,
        'subcategory': ledger.subcategory.pk,
        'matching_fields': ['value'],
    }

    def send():
        request = APIRequestFactory().post('/api/transactions/', payload, format='json')
        force_authenticate(request, user=ledger.user)
        return TransactionView.as_view({'post': 'create'})(request)

    first = send()
    assert first.status_code == 201, first.data
    second = send()
    assert second.status_code == 200, second.data
    assert second.data.get('duplicate')
    assert Installment.objects.count() == 1
    assert Transaction.objects.count() == 3


def test_historical_bank_counts_allow_individual_and_plan_metadata_edit(ledger, entry):
    from types import SimpleNamespace
    from statement.services.core.transaction import TransactionService

    plan = Installment.objects.create(user=ledger.user, description='Histórico', posted_date='2026-11-05')
    first = entry(value=50, installments_number=180, paid=1, source_type='pluggy', installment=plan)
    entry(value=49, installments_number=180, paid=2, source_type='pluggy', installment=plan)
    data = model_to_dict(first)
    data['description'] = 'Descrição individual'
    form = TransactionForm(ledger.user, data, instance=first)
    assert form.is_valid(), form.errors
    TransactionService.update(form, first)
    first.refresh_from_db()
    assert first.installments_number == 180
    assert first.description == 'Descrição individual'
    data = model_to_dict(first)
    data.update(description='Descrição do plano', reorder_posted_dates='False')
    form = InstallmentForm(ledger.user, data, instance=first)
    assert form.is_valid(), form.errors
    InstallmentService.update_installment_plan(
        SimpleNamespace(user=ledger.user), form, plan.transaction_set.order_by('paid')
    )
    assert list(plan.transaction_set.order_by('paid').values_list('value', flat=True)) == [50, 49]
    assert list(plan.transaction_set.values_list('installments_number', flat=True)) == [180, 180]
