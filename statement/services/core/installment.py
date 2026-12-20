import copy
import datetime
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction as db_transaction
from django.forms.models import model_to_dict

from statement.forms.core.transaction import TransactionForm
from statement.models import Installment
from statement.utils.installments import installment_values, validate_installment_count
from statement.services.base_service import BaseService
from statement.services.core.card import CardService
from statement.services.core.transaction import TransactionService
from statement.utils.datetime import DateTimeUtils


class InstallmentService(BaseService):
    """Serviço para gerenciar operações relacionadas ao modelo Installment."""

    model = Installment
    user_field = 'user'

    @staticmethod
    def _is_truthy(value):
        return value is True or str(value).lower() == 'true'

    @classmethod
    @db_transaction.atomic
    def create(cls, form, user=None, id=None, transaction=None):
        """
        Sobrescreve o método pai adicionando o nome e a data de lançamento do parcelamento a partir da primeira parcela.

        :form (ModelForm): Formulário do model da instância.
        :user (models.User): Usuário da requisição
        :id (int): Usado para classes filhas que precisam receber o id da classe mãe.
        :transaction (Transaction): Transação associada à parcela (obrigatório).
        """
        if not transaction:
            raise ValueError("A instância de 'Transaction' é obrigatória para criar um Installment.")

        validate_installment_count(transaction.installments_number)
        # Validate and compute before any persistent mutation.
        transaction._installment_values = installment_values(transaction.value, transaction.installments_number)

        installment = Installment.objects.create(
            posted_date=transaction.posted_date,
            description=transaction.description,
            user=user,
        )
        cls._set_installments_plan(installment, transaction)
        return installment

    @classmethod
    def _set_installments_plan(cls, installment, transaction):
        """
        Atualiza a primeira parcela e adiciona as demais parcelas
        """
        transaction = cls._set_first_installment(installment, transaction)
        cls._add_installments(transaction)

    @classmethod
    def _set_first_installment(cls, installment, transaction):
        """
        Atribui os valores da primeira parcela e a atualiza
        """
        transaction.installment = installment
        transaction.paid = 1
        if transaction.card:
            transaction.payment_date = CardService.set_processing_date(transaction.card, transaction.posted_date)
        transaction.value = cls._set_transaction_value(transaction)
        cls._update_first_transaction(transaction)
        return transaction

    @classmethod
    def _add_installments(cls, transaction):
        """
        Cadastra as parcelas do parcelamento

        :transaction (models.Transaction): Uma instância do model Transaction.
        """
        validate_installment_count(transaction.installments_number)
        start = transaction.paid + 1
        stop = transaction.installments_number + 1

        next_transaction = copy.copy(transaction)

        for i in range(start, stop):
            next_transaction.paid = i
            if hasattr(transaction, '_installment_values'):
                next_transaction.value = transaction._installment_values[i - 1]
            next_transaction.payment_date = DateTimeUtils.add_months(next_transaction.payment_date, 1)

            # Cria um dicionário com os dados da transação atual (sem o id)
            data = model_to_dict(next_transaction)
            data.pop('id', None)

            # Formata datas e valores para o formulário
            for key, value in list(data.items()):
                if isinstance(value, datetime.date):
                    data[key] = value.strftime('%Y-%m-%d')
                elif isinstance(value, bool):
                    data[key] = 'on' if value else ''
                elif value is None:
                    data[key] = ''

            # Cria um formulário com dados (sem instance) para que o save crie uma nova linha
            transaction_form = TransactionForm(next_transaction.user, data)
            TransactionService.create(transaction_form, next_transaction.user)

    @classmethod
    def _remove_installments(cls, form, transactions):
        """
        Remove parcelas do parcelamento

        :transactions (list): Uma lista do modelo Transaction
        :total (int): Numero total de parcelas depois da remoção
        """
        for transaction in transactions:
            TransactionService.delete(transaction)

    @staticmethod
    def _set_transaction_value(transaction):
        """
        Obtém o valor da primeira parcela
        """
        values = getattr(transaction, '_installment_values', None)
        return values[0] if values else installment_values(transaction.value, transaction.installments_number)[0]

    @classmethod
    def _update_first_transaction(cls, transaction):
        """
        Atualiza a primeira parcela.

        :transaction (models.Transaction): Uma instância do model Transaction.
        :value (float): O valor a ser atualizado.
        """
        data = {
            'value': transaction.value,
            'paid': transaction.paid,
            'payment_date': transaction.payment_date,
            'installment': transaction.installment,
        }
        if transaction.card:
            data['posted_date'] = transaction.posted_date
        cls.patch(transaction, data)

    @staticmethod
    def _set_transaction_form(form, transaction):
        """
        Atualiza os valores da transação com os dados do formulário.
        """
        # Criar uma cópia do objeto transaction
        new_transaction = copy.copy(transaction)

        if form.is_valid():
            for field, value in form.cleaned_data.items():
                if hasattr(new_transaction, field):
                    if value is None:
                        original_value = getattr(transaction, field, None)
                        setattr(new_transaction, field, original_value)
                    else:
                        setattr(new_transaction, field, value)

            # Cria uma cópia dos dados do formulário
            form_data = form.data.copy() if hasattr(form.data, 'copy') else dict(form.data)
            # Preserve each row's calculated ordinal and due date when editing the plan.
            form_data['paid'] = transaction.paid
            form_data['payment_date'] = transaction.payment_date

            # Dinamicamente adiciona todos os campos obrigatórios que não estão no formulário
            for field_name, field in TransactionForm(transaction.user).fields.items():
                # Verifica se o campo é obrigatório e não está nos dados do formulário
                if field.required and (field_name not in form_data or not form_data[field_name]):
                    # Obtém o valor do campo da transação original
                    original_value = getattr(transaction, field_name, None)

                    # Formata o valor dependendo do tipo de campo
                    if original_value is not None:
                        if isinstance(original_value, datetime.date):
                            form_data[field_name] = original_value.strftime('%Y-%m-%d')
                        elif isinstance(original_value, bool):
                            form_data[field_name] = 'on' if original_value else ''
                        elif hasattr(original_value, 'pk'):  # Verifica se é uma instância de modelo
                            form_data[field_name] = str(original_value.pk)
                        else:
                            form_data[field_name] = str(original_value)

            # Preserva o relacionamento com installment
            if hasattr(transaction, 'installment') and transaction.installment:
                new_transaction.installment = transaction.installment
                # Adiciona o ID do installment nos dados do formulário se for um campo no formulário
                if 'installment' in TransactionForm(transaction.user).fields:
                    form_data['installment'] = str(transaction.installment.pk)

            if InstallmentService._is_truthy(form.cleaned_data.get('reorder_posted_dates')):
                new_transaction.posted_date = transaction.posted_date
                form_data['posted_date'] = transaction.posted_date.strftime('%Y-%m-%d')

            return TransactionForm(transaction.user, data=form_data, files=form.files, instance=new_transaction)
        return form

    @classmethod
    @db_transaction.atomic
    def update_installment_plan(cls, request, form, transactions):
        """
        Gerencia o número de parcelas adicionando ou removendo caso necessário
        """
        if transactions.filter(source_type__in=['pluggy', 'pluggy_projection']).exists():
            return cls._update_received_plan(request, form, transactions)
        transactions_number = transactions.first().installments_number
        form_number = form.cleaned_data['installments_number']
        if form_number == 0:
            rows = list(transactions.order_by('paid', 'pk'))
            first = rows[0]
            # Zero means convert the plan back to one purchase, preserving its total.
            total_value = sum((Decimal(str(row.value)) for row in rows), Decimal('0'))
            converted_form = copy.copy(form)
            converted_form.data = form.data.copy()
            converted_form.cleaned_data = form.cleaned_data.copy()
            converted_form.data['value'] = total_value
            converted_form.cleaned_data['value'] = total_value
            converted_form.data['installments_number'] = 0
            converted_form.cleaned_data['installments_number'] = 0
            converted_form.data['installment'] = ''
            converted_form.cleaned_data['installment'] = None
            plan = first.installment_id
            first.installment = None
            first.paid = 0
            first.installments_number = 0
            for row in rows[1:]:
                cls._remove_installments(form, [row])
            cls._update_transactions(request, converted_form, [first])
            first.paid = 0
            first.installment = None
            first.save(update_fields=['paid', 'installment'])
            if plan:
                Installment.objects.filter(pk=plan).delete()
            return
        if form_number != transactions_number:
            validate_installment_count(form_number)

        match form_number:
            case n if n > transactions_number:
                last_transaction = cls._update_transactions(request, form, transactions)
                cls._add_installments(last_transaction)
            case n if n < transactions_number:
                total = transactions_number - form_number
                remove = transactions[:total]
                update = transactions[total:]
                cls._remove_installments(form, remove)
                cls._update_transactions(request, form, update)
            case transactions_number:
                cls._update_transactions(request, form, transactions)

    @classmethod
    @db_transaction.atomic
    def _update_received_plan(cls, request, form, transactions):
        from django.contrib.auth import get_user_model

        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        rows = list(transactions.select_for_update().order_by('paid', 'pk'))
        anchor = rows[0]
        if form.cleaned_data['installments_number'] != anchor.installments_number:
            raise ValidationError(
                'O total de parcelas recebidas deve ser corrigido na origem. Novas parcelas serão importadas pela Pluggy.'
            )
        # Source occurrences already contain individual amounts and billing dates.
        # Editing the plan must not recalculate these from the original purchase.
        if (
            form.cleaned_data.get('posted_date') != anchor.posted_date
            or form.cleaned_data.get('card') != anchor.card
            or cls._is_truthy(form.cleaned_data.get('reorder_posted_dates'))
        ):
            raise ValidationError('Altere as datas ou o cartão nas parcelas individuais deste parcelamento importado.')
        same_value = Decimal(str(form.cleaned_data['value'])) == Decimal(str(anchor.value))
        for row in rows:
            item = copy.copy(form)
            item.data = form.data.copy()
            item.cleaned_data = form.cleaned_data.copy()
            preserve = [
                'paid',
                'installment',
                'installments_number',
                'posted_date',
                'payment_date',
                'source_type',
                'source_app',
                'event_type',
                'original_description',
                'merchant_description',
                'source_category',
                'source_notification',
            ]
            if same_value:
                preserve.append('value')
            for name in preserve:
                value = getattr(row, name)
                item.cleaned_data[name] = value
                if hasattr(value, 'pk'):
                    value = value.pk
                elif isinstance(value, datetime.date):
                    value = value.isoformat()
                item.data[name] = '' if value is None else value
            row_form = cls._set_transaction_form(item, row)
            if not row_form.is_valid():
                raise ValidationError(str(row_form.errors))
            TransactionService.update(row_form, row)

    @classmethod
    def _update_transactions(cls, request, form, transactions):
        """
        Atualiza as parcelas de um parcelamento
        """
        reorder_posted_dates = cls._is_truthy(form.cleaned_data.get('reorder_posted_dates'))
        base_posted_date = form.cleaned_data.get('posted_date')

        transactions = list(transactions)
        preserve_values = (
            bool(transactions)
            and 'value' in form.cleaned_data
            and (Decimal(str(form.cleaned_data['value'])) == Decimal(str(transactions[0].value)))
        )
        for index, transaction in enumerate(transactions):
            if 'card' in form.data:
                transaction.card = form.cleaned_data.get('card')
            if reorder_posted_dates:
                transaction.posted_date = DateTimeUtils.add_months(base_posted_date, index)
            else:
                transaction.posted_date = base_posted_date

            if transaction.card:
                if reorder_posted_dates:
                    transaction.payment_date = (
                        transaction.posted_date
                        if transaction.card.prepaid
                        else transaction.posted_date.replace(day=transaction.card.expiration_day)
                    )
                else:
                    payment_date = CardService.set_processing_date(transaction.card, transaction.posted_date)
                    transaction.payment_date = DateTimeUtils.add_months(payment_date, index)
            else:
                transaction.payment_date = DateTimeUtils.add_months(base_posted_date, index)
            transaction.paid = index + 1
            item_form = form
            if preserve_values:
                item_form = copy.copy(form)
                item_form.data = form.data.copy()
                item_form.cleaned_data = form.cleaned_data.copy()
                item_form.data['value'] = transaction.value
                item_form.cleaned_data['value'] = transaction.value
            transaction_form = cls._set_transaction_form(item_form, transaction)
            last_transaction = TransactionService.update(transaction_form, transaction)
        return last_transaction

    @classmethod
    @db_transaction.atomic
    def advance_transactions(cls, form, installments):
        """
        Avança uma quantidade de parcelas a partir de uma data
        """
        advanced = 0
        not_advanced = 0
        quantity = form.cleaned_data['quantity']
        initial_date = form.cleaned_data['initial_date']
        next_expiration = CardService.set_processing_date(installments.first().card, initial_date)
        for transaction in installments:
            if transaction.payment_date > initial_date:
                if advanced < quantity:
                    transaction.payment_date = next_expiration
                    TransactionService.patch(transaction, {'payment_date': transaction.payment_date})
                    advanced += 1
                else:
                    not_advanced += 1
                    transaction.payment_date = DateTimeUtils.add_months(next_expiration, not_advanced)
                    TransactionService.patch(transaction, {'payment_date': transaction.payment_date})
