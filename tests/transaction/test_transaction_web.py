from datetime import date
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from bank_sync.models import BankConnection, ExternalAccount, ExternalTransaction, ProjectedInstallment
from statement.models import (
    AppConfig,
    Installment,
    Notification,
    NotificationTitle,
    NotificationTitlePreference,
    Transaction,
)
from statement.services.core.installment import InstallmentService
from statement.utils.transaction_provenance import transactions_sources


@pytest.fixture
def browser(authenticated_web, ledger):
    authenticated_web.client.force_login(ledger.user)
    return authenticated_web.client


def web_payload(ledger, **overrides):
    return {
        'description': 'Mercado',
        'value': '30',
        'posted_date': '2026-11-05',
        'payment_date': '2026-11-05',
        'category': ledger.category.pk,
        'subcategory': ledger.subcategory.pk,
        'account': ledger.account.pk,
        'currency': 'BRL',
        'installments_number': 0,
        'paid': 0,
        'payment_method': 2,
        **overrides,
    }


def test_transaction_create_update_detail_and_delete(browser, ledger):
    response = browser.post(reverse('create_transaction', args=['saida']), web_payload(ledger))
    assert response.status_code == 302
    item = Transaction.objects.get()
    assert browser.get(reverse('detail_transaction', args=[item.pk])).status_code == 200
    payload = web_payload(ledger, type='saida', description='Updated', installment_option='editar')
    response = browser.post(reverse('update_transaction', args=[item.pk]), payload)
    assert response.status_code == 302
    item.refresh_from_db()
    assert item.description == 'Updated'
    assert browser.post(reverse('delete_transaction', args=[item.pk])).status_code == 302
    assert not Transaction.objects.exists()


def test_detail_shows_original_notification_with_escaped_content(browser, ledger, entry):
    notification = Notification.objects.create(
        user=ledger.user, app='bank.app', title='Compra aprovada',
        message='Compra original\n<script>alert(1)</script>',
    )
    item = entry(source_type='notification', source_notification=notification, description='Editada')
    response = browser.get(reverse('detail_transaction', args=[item.pk]))
    html = response.content.decode()
    assert response.status_code == 200
    assert '<details class="transaction-detail-source">' in html
    assert '<details class="transaction-detail-source" open' not in html
    assert 'Origem e dados originais do lançamento' in html
    assert 'Compra aprovada' in html
    assert 'bank.app' in html
    assert 'Compra original\n&lt;script&gt;alert(1)&lt;/script&gt;' in html
    assert '<script>alert(1)</script>' not in html


@pytest.fixture
def source_record(ledger):
    def create(item=None, owner=None):
        connection = BankConnection.objects.create(user=owner or ledger.user, item_id=uuid4())
        account = ExternalAccount.objects.create(
            connection=connection, external_id=uuid4(), name='Conta original Pluggy', currency='BRL',
        )
        return ExternalTransaction.objects.create(
            account=account, external_id=uuid4(), transaction=item,
            facts={
                'description': 'COMPRA ORIGINAL PLUGGY', 'amount': '-123.45', 'currency': 'BRL',
                'date': '2026-10-31', 'last_four': '1234', 'number': 1, 'total': 3,
                'source_category': 'Categoria do banco', 'status': 'POSTED',
            },
        )
    return create


def test_detail_shows_pluggy_facts_even_when_linked_to_notification(browser, ledger, entry, source_record):
    notification = Notification.objects.create(
        user=ledger.user, app='bank.app', title='Compra', message='Mensagem original do banco',
    )
    item = entry(source_type='notification', source_notification=notification, value=999)
    original = source_record(item)
    response = browser.get(reverse('detail_transaction', args=[item.pk]))
    html = response.content.decode()
    for value in (
        'Mensagem original do banco', 'Conta original Pluggy', str(original.external_id),
        'COMPRA ORIGINAL PLUGGY', '-123.45', '2026-10-31', 'Categoria do banco', 'POSTED',
    ):
        assert value in html
    assert len(response.context['transaction_sources']) == 2


def test_detail_identifies_projected_installment_source(browser, entry, source_record):
    anchor = source_record()
    item = entry(source_type='pluggy_projection')
    ProjectedInstallment.objects.create(
        account=anchor.account, anchor=anchor, transaction=item, fingerprint='purchase', number=2,
    )
    response = browser.get(reverse('detail_transaction', args=[item.pk]))
    html = response.content.decode()
    assert 'compra de origem da previsão' in html
    assert 'COMPRA ORIGINAL PLUGGY' in html
    assert 'A compra de origem é usada para calcular esta parcela.' in html


@pytest.mark.parametrize('source_type', ['notification', 'pluggy'])
def test_detail_preserves_source_description_when_original_record_is_missing(browser, entry, source_type):
    item = entry(source_type=source_type, source_app='Banco original', original_description='Descrição preservada')
    response = browser.get(reverse('detail_transaction', args=[item.pk]))
    html = response.content.decode()
    assert 'Origem e dados originais do lançamento' in html
    assert 'Banco original' in html
    assert 'Descrição preservada' in html
    assert 'não está disponível' in html


def test_detail_omits_section_for_manual_entry(browser, entry):
    item = entry()
    response = browser.get(reverse('detail_transaction', args=[item.pk]))
    assert 'Origem e dados originais do lançamento' not in response.content.decode()


def test_detail_does_not_expose_another_users_source_records(browser, ledger, entry, source_record):
    notification = Notification.objects.create(
        user=ledger.other, app='private.app', title='Private title', message='Private message',
    )
    item = entry(source_notification=notification)
    source_record(item, owner=ledger.other)
    response = browser.get(reverse('detail_transaction', args=[item.pk]))
    html = response.content.decode()
    assert 'Private message' not in html
    assert 'private.app' not in html
    assert 'COMPRA ORIGINAL PLUGGY' not in html
    assert not response.context['transaction_sources']


def test_detail_rejects_another_users_transaction(browser, ledger, entry):
    item = entry(user=ledger.other, account=ledger.other_account, source_type='pluggy')
    assert browser.get(reverse('detail_transaction', args=[item.pk])).status_code == 404


def test_transaction_create_keeps_domain_errors_on_the_form(browser, ledger, mocker):
    mocker.patch('statement.views.core.transaction.TransactionService.create', side_effect=ValidationError('Rejected'))
    response = browser.post(reverse('create_transaction', args=['saida']), web_payload(ledger))
    assert response.status_code == 200
    assert 'Rejected' in response.context['form'].non_field_errors()
    assert not Transaction.objects.exists()


def test_transaction_annual_and_description_filters(browser, ledger, entry):
    own = entry(home_screen=True)
    entry(user=ledger.other, account=ledger.other_account, home_screen=True)
    response = browser.get(reverse('get_transactions_by_year', args=[2026]))
    assert response.status_code == 200
    assert [item.pk for item in response.context['instances']] == [own.pk]
    response = browser.get(reverse('get_transactions_by_description', args=['Mercado']))
    assert response.status_code == 200
    assert [item.pk for item in response.context['instances']] == [own.pk]


def test_account_extract_filters_account_and_period(browser, ledger, entry):
    own = entry()
    entry(account=None, card=ledger.card)
    response = browser.get(reverse('get_extract_by_account_year_and_month', args=[ledger.account.pk, 2026, 11]))
    assert response.status_code == 200
    assert [item.pk for item in response.context['instances']] == [own.pk]
    assert browser.get(reverse('get_current_month_extract_by_account', args=[ledger.account.pk])).status_code == 200


@pytest.mark.parametrize('source', ['pluggy', 'notifications', 'file', 'invalid'])
def test_import_page_selects_known_sources_and_preserves_card_context(browser, ledger, source):
    response = browser.get(reverse('import_transactions'), {'fonte': source})
    assert response.status_code == 200
    assert response.context['import_source'] == ('pluggy' if source == 'invalid' else source)
    assert response.context['card_numbers_json'][0]['id'] == ledger.number.pk


@pytest.mark.parametrize('classifier', ['enabled', 'disabled', 'offline'])
def test_import_page_converts_owned_enabled_notifications_without_creating_transactions(
    browser, ledger, mocker, classifier
):
    AppConfig.objects.create(enable_transaction_classifier=classifier != 'disabled')
    title = NotificationTitle.objects.create(title='Compra')
    NotificationTitlePreference.objects.create(user=ledger.user, title=title, enabled=True)
    item = Notification.objects.create(
        user=ledger.user,
        app='bank.app',
        title='Compra no crédito',
        message='Compra de R$ 25,00 em Loja. Cartão final 1234',
    )
    client = mocker.patch('statement.views.core.transaction.TransactionClassifierClient')
    if classifier == 'offline':
        client.return_value.predict.side_effect = RuntimeError('offline')
    else:
        client.return_value.predict.return_value = {
            'description': 'Loja',
            'category_id': ledger.category.pk,
            'subcategory_id': ledger.subcategory.pk,
        }
    response = browser.get(reverse('import_transactions'), {'fonte': 'notifications'})
    assert response.status_code == 200
    rows = response.context['notifications_json']
    assert len(rows) == 1
    assert rows[0]['notification_id'] == item.pk
    assert rows[0]['card_number_id'] == ledger.number.pk
    assert rows[0]['value'] == 25
    assert not Transaction.objects.exists()
    item.refresh_from_db()
    assert item.card == ledger.card


def test_import_page_can_render_legacy_titles_if_preferences_are_unavailable(browser, ledger, mocker):
    Notification.objects.create(
        user=ledger.user,
        card=ledger.card,
        app='bank.app',
        title='Legacy',
        message='Compra de R$ 25,00 em Loja. Cartão final 1234',
    )
    mocker.patch(
        'statement.services.core.notification_title.NotificationTitleService.get_enabled_titles_for_user',
        side_effect=RuntimeError('unavailable'),
    )
    response = browser.get(reverse('import_transactions'))
    assert response.status_code == 200
    assert len(response.context['notifications_json']) == 1


@pytest.mark.parametrize(
    'route, payload, valid',
    [
        ('update_next_month_view', {'day': 20, 'active': 'on'}, True),
        ('update_next_month_view', {'day': 40}, False),
        ('update_fuel_tracking', {'active': 'on'}, False),
        ('update_fuel_tracking', {}, True),
    ],
)
def test_profile_financial_preferences_validate_before_saving(browser, ledger, route, payload, valid):
    response = browser.post(reverse(route), payload)
    assert response.status_code == (302 if valid else 200)


def test_installment_plan_can_be_deleted_from_its_confirmation_page(browser, ledger, entry):
    first = entry(account=None, card=ledger.card, value=75, installments_number=3)
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    response = browser.get(reverse('delete_installment', args=[plan.pk]))
    assert response.status_code == 200
    assert browser.post(reverse('delete_installment', args=[plan.pk])).status_code == 302
    assert not Transaction.objects.filter(installment_id=plan.pk).exists()


@pytest.mark.parametrize('second_value, total, variable', [(25, 'R$ 50,00', False), (35, 'R$ 60,00', True)])
def test_installment_detail_summarizes_saved_values_and_statuses(browser, ledger, entry, second_value, total, variable):
    plan = Installment.objects.create(user=ledger.user, description='Compra parcelada', posted_date=date(2026, 11, 5))
    first = entry(installment=plan, paid=1, installments_number=3, value=25, effected=True)
    second = entry(
        installment=plan, paid=3, installments_number=3, value=second_value, payment_date=date(2027, 1, 10),
    )
    response = browser.get(reverse('detail_installment', args=[plan.pk]))
    html = response.content.decode()
    assert response.status_code == 200
    assert total in html
    assert response.context['installment_count'] == 2
    assert response.context['effected_count'] == 1
    assert response.context['pending_count'] == 1
    assert response.context['has_variable_values'] is variable
    assert ('Valores variáveis' in html) is variable
    assert response.context['last_payment_date'] == date(2027, 1, 10)
    assert reverse('advance_installments', args=[plan.pk]) in html
    assert reverse('update_installment', args=[plan.pk]) in html
    assert reverse('delete_installment', args=[plan.pk]) in html
    assert reverse('detail_transaction', args=[first.pk]) in html
    assert reverse('detail_transaction', args=[second.pk]) in html
    assert 'Origem e dados originais do parcelamento' not in html


def test_installment_detail_groups_shared_sources_and_includes_later_parcels(
    browser, ledger, entry, source_record, django_assert_num_queries,
):
    plan = Installment.objects.create(user=ledger.user, description='Compra integrada', posted_date=date(2026, 11, 5))
    notification = Notification.objects.create(
        user=ledger.user, app='bank.app', title='Compra aprovada', message='Notificação compartilhada <b>original</b>',
    )
    first = entry(installment=plan, paid=1, source_type='notification', source_notification=notification)
    second = entry(installment=plan, paid=2, source_type='notification', source_notification=notification)
    confirmed = source_record(second)
    projected = entry(installment=plan, paid=3, source_type='pluggy_projection')
    ProjectedInstallment.objects.create(
        account=confirmed.account, anchor=confirmed, transaction=projected, fingerprint='purchase', number=3,
    )
    foreign = source_record(second, owner=ledger.other)
    foreign.facts = {'description': 'Dados privados de outra pessoa'}
    foreign.save(update_fields=['facts'])

    with django_assert_num_queries(3):
        evidence = transactions_sources([first, second, projected], ledger.user)
    assert len(evidence[first.pk]) == 1
    assert len(evidence[second.pk]) == 2
    assert len(evidence[projected.pk]) == 1

    response = browser.get(reverse('detail_installment', args=[plan.pk]))
    html = response.content.decode()
    assert response.status_code == 200
    sources = response.context['transaction_sources']
    assert len(sources) == 3
    assert sources[0]['installments'] == [1, 2]
    assert sources[1]['installments'] == [2]
    assert sources[2]['installments'] == [3]
    assert 'Origem e dados originais do parcelamento' in html
    assert 'Notificação compartilhada &lt;b&gt;original&lt;/b&gt;' in html
    assert html.count('Notificação compartilhada') == 1
    assert 'COMPRA ORIGINAL PLUGGY' in html
    assert 'compra de origem da previsão' in html
    assert 'Dados privados de outra pessoa' not in html
    assert response.context['projection_count'] == 1


def test_installment_detail_handles_an_empty_plan(browser, ledger):
    plan = Installment.objects.create(user=ledger.user, description='Plano vazio', posted_date=date(2026, 11, 5))
    response = browser.get(reverse('detail_installment', args=[plan.pk]))
    html = response.content.decode()
    assert response.status_code == 200
    assert 'Plano vazio' in html
    assert 'Nenhuma parcela cadastrada' in html
    assert reverse('advance_installments', args=[plan.pk]) not in html
    assert reverse('update_installment', args=[plan.pk]) not in html


def test_installment_detail_rejects_another_users_plan(browser, ledger, entry):
    plan = Installment.objects.create(user=ledger.other, description='Privado', posted_date=date(2026, 11, 5))
    entry(installment=plan, user=ledger.other, account=ledger.other_account)
    assert browser.get(reverse('detail_installment', args=[plan.pk])).status_code == 404


@pytest.mark.parametrize('new_count', [2, 3, 4])
def test_installment_plan_changes_keep_the_requested_number_of_rows(browser, ledger, entry, new_count):
    first = entry(account=None, card=ledger.card, value=75, installments_number=3)
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    payload = web_payload(
        ledger,
        account='',
        card=ledger.card.pk,
        type='saida',
        value=25,
        installments_number=new_count,
        reorder_posted_dates='False',
        paid=1,
    )
    response = browser.post(reverse('update_installment', args=[plan.pk]), payload)
    assert response.status_code == 302
    assert Transaction.objects.filter(installment=plan).count() == new_count
    rows = list(Transaction.objects.filter(installment=plan).order_by('paid'))
    assert [row.paid for row in rows] == list(range(1, new_count + 1))
    assert all(row.value == 25 for row in rows)
    assert [row.payment_date for row in rows] == [
        date(2026 + (11 + index) // 12, (11 + index) % 12 + 1, 10) for index in range(new_count)
    ]


def test_installment_advance_form_shows_validation_errors(browser, ledger, entry):
    first = entry(account=None, card=ledger.card, value=75, installments_number=3)
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    route = reverse('advance_installments', args=[plan.pk])
    assert browser.get(route).status_code == 200
    assert browser.post(route, {'quantity': 'invalid', 'initial_date': 'invalid'}).status_code == 200


def test_installment_advancement_moves_only_the_requested_count_to_the_next_invoice(browser, ledger, entry):
    first = entry(account=None, card=ledger.card, value=75, installments_number=3)
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    response = browser.post(
        reverse('advance_installments', args=[plan.pk]), {'quantity': 2, 'initial_date': '2026-11-05'}
    )
    assert response.status_code == 302
    rows = list(Transaction.objects.filter(installment=plan).order_by('paid'))
    assert [row.payment_date for row in rows] == [date(2026, 12, 10), date(2026, 12, 10), date(2027, 1, 10)]
    assert all(row.value == 25 for row in rows)


def test_installment_advancement_rolls_back_all_dates_if_a_write_fails(browser, ledger, entry, mocker):
    from statement.services.core.transaction import TransactionService

    first = entry(account=None, card=ledger.card, value=75, installments_number=3)
    plan = InstallmentService.create(None, user=ledger.user, transaction=first)
    before = list(Transaction.objects.filter(installment=plan).order_by('pk').values_list('payment_date', flat=True))
    original_patch = TransactionService.patch
    calls = 0

    def failing_patch(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError('write failed')
        return original_patch(*args, **kwargs)

    mocker.patch.object(TransactionService, 'patch', side_effect=failing_patch)
    with pytest.raises(RuntimeError, match='write failed'):
        browser.post(reverse('advance_installments', args=[plan.pk]), {'quantity': 2, 'initial_date': '2026-11-05'})
    assert (
        list(Transaction.objects.filter(installment=plan).order_by('pk').values_list('payment_date', flat=True))
        == before
    )
