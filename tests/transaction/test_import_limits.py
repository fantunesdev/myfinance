import pytest
from django.core.exceptions import ValidationError
from django.test import override_settings

from clients.transaction_classifier.transaction_classifier import TransactionClassifierClient
from statement.models import AppConfig, Transaction
from statement.utils.import_budget import ImportBudget
from tests.transaction.test_file_import_api import csv_content, preview


def test_small_byte_limit_rejects_before_predictions(ledger, mocker):
    classifier = mocker.patch('statement.services.core.file_handler.TransactionClassifierClient')
    with override_settings(IMPORT_MAX_BYTES=16):
        response = preview(ledger, csv_content())
    assert response.status_code == 400
    assert 'tamanho' in response.data['errors']
    classifier.assert_not_called()
    assert not Transaction.objects.exists()


def test_row_limit_is_validated_before_any_predictions(ledger, mocker):
    classifier = mocker.patch('statement.services.core.file_handler.TransactionClassifierClient')
    with override_settings(IMPORT_MAX_ROWS=2):
        response = preview(ledger, csv_content([['05/11/2026', 'Mercado', '25,00', '']] * 3))
    assert response.status_code == 400
    assert 'linhas' in response.data['errors']
    classifier.assert_not_called()


def test_prediction_quota_keeps_remaining_rows_for_manual_review(ledger, mocker):
    config = AppConfig.get_solo()
    config.enable_transaction_classifier = True
    config.save()
    client = mocker.patch('statement.services.core.file_handler.TransactionClassifierClient')
    client.return_value.predict.return_value = {'description': 'Mercado', 'category_id': None, 'subcategory_id': None}
    with override_settings(IMPORT_MAX_PREDICTIONS=2):
        response = preview(ledger, csv_content([['05/11/2026', 'Mercado', '25,00', '']] * 3))
    assert response.status_code == 200
    assert len(response.data) == 3
    assert client.return_value.predict.call_count == 1
    assert 'deadline' in client.return_value.predict.call_args.kwargs
    assert all(row['needs_review'] for row in response.data[1:])
    assert not Transaction.objects.exists()


def test_shared_deadline_is_rechecked_between_predictors(mocker):
    clock = [0]
    mocker.patch('clients.transaction_classifier.transaction_classifier.time.monotonic', side_effect=lambda: clock[0])
    client = object.__new__(TransactionClassifierClient)
    client.subcategory = mocker.Mock()
    client.description = mocker.Mock()

    def first(*args, **kwargs):
        clock[0] = 21
        return {}

    client.subcategory.predict.side_effect = first
    with pytest.raises(TimeoutError):
        client.predict('Synthetic', deadline=20)
    client.description.predict.assert_not_called()
    assert client.subcategory.predict.call_args.kwargs['timeout'] <= 3


def test_deadline_checks_clock_without_sleeping(mocker):
    clock = [0]
    mocker.patch('statement.utils.import_budget.time.monotonic', side_effect=lambda: clock[0])
    budget = ImportBudget()
    clock[0] = 21
    with pytest.raises(ValidationError):
        budget.check()
