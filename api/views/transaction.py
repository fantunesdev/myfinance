import logging
from decimal import Decimal, InvalidOperation
import re
from datetime import datetime

import requests
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction as db_transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from api.serializers.base_serializer import BaseSerializer
from api.serializers.transaction import TransactionSerializer
from api.views.base_view import BaseView
from statement.models import Transaction
from statement.utils.installments import installment_values, validate_installment_count
from statement.forms.core.transaction import TransactionForm
from statement.access import visible_cards
from statement.services.core.account import AccountService
from statement.services.core.card import CardService
from statement.services.core.category import CategoryService
from statement.services.core.file_handler import FileHandlerService
from statement.services.core.installment import InstallmentService
from statement.services.core.transaction import TransactionService
from statement.utils.datetime import DateTimeUtils
from statement.views.core.transaction import TransactionView as StatementView

logger = logging.getLogger('myfinance')


class TransactionView(BaseView):
    """
    Classe que gerencia a view das categorias na API.
    """

    model = Transaction
    service = TransactionService
    serializer = TransactionSerializer
    statement_view = StatementView
    installment_info = None
    form_class = TransactionForm

    @db_transaction.atomic
    def create(self, request):
        error = self._owner_error(request)
        if error is not None:
            return error
        from statement.services.core.fixed_imports import FixedExpenseMatcher

        fixed_match = FixedExpenseMatcher(
            request.user,
            account=request.data.get('account'),
            card=request.data.get('card'),
        ).find(request.data)
        if fixed_match:
            return Response(
                {
                    'detail': 'Cobrança de despesa fixa ignorada.',
                    'ignored': True,
                    'fixed_transaction_id': fixed_match,
                },
                status=status.HTTP_200_OK,
            )

        description = request.data.get('description')
        try:
            self._get_installments_number(description, request.data.get('installment_text'))
        except ValidationError, TypeError, ValueError:
            return Response({'detail': 'Número de parcelas inválido ou acima do limite.'}, status=400)

        # Se for um parcelamento, mas não for a primeira parcela, a parcela já foi cadastrada anteriormente.
        if self._is_installment_but_not_first():
            return Response({'detail': 'Parcela já cadastrada'}, status=status.HTTP_200_OK)

        try:
            self._process_transaction_request(request)
        except ObjectDoesNotExist, ValueError, TypeError, ValidationError:
            return Response({'detail': 'Dados ou vínculos inválidos para este usuário.'}, status=400)

        duplicate = self._find_duplicate_transaction(request)
        if duplicate:
            return Response(
                {
                    'detail': 'Lançamento duplicado ignorado.',
                    'duplicate': True,
                    'duplicate_id': duplicate.id,
                },
                status=status.HTTP_200_OK,
            )

        result = super().create(request)

        if self.installment_info and result.status_code == status.HTTP_201_CREATED:
            return self._handle_installment_creation(result)

        return result

    def list(self, request):
        """
        Obtém todas as instâncias do modelo

        :param request: Requisição HTTP.
        :return: Response com a lista de instâncias.
        """
        user = self._set_user(request)
        transactions = self.service.get_all(user)
        return self._serialize_and_return(transactions, request=request)

    @action(detail=False, methods=['get'], url_path=r'year/(?P<year>\d{4})')
    def get_by_year(self, request, year):
        """
        Obtém os lançamentos por ano.
        """
        return self._get_transactions_by_date(request, year=year)

    @action(detail=False, methods=['get'], url_path=r'year/(?P<year>\d{4})/month/(?P<month>\d{1,2})')
    def get_by_year_and_month(self, request, year, month):
        """
        Obtém os lançamentos por ano e mês.
        """
        return self._get_transactions_by_date(request, year=year, month=month)

    @action(
        detail=False,
        methods=['get'],
        url_path=r'accounts/(?P<account_id>\d+)/year/(?P<year>\d{4})/month/(?P<month>\d{1,2})',
    )
    def get_extract_by_year_and_month(self, request, account_id, year, month):
        """
        Obtém os lançamentos por conta, ano e mês.
        """
        return self._get_transactions_by_date(request, account=account_id, year=year, month=month)

    @action(
        detail=False, methods=['get'], url_path=r'cards/(?P<card_id>\d+)/year/(?P<year>\d{4})/month/(?P<month>\d{1,2})'
    )
    def get_invoice_by_year_and_month(self, request, card_id, year, month):
        """
        Obtém os lançamentos por conta, ano e mês.
        """
        return self._get_transactions_by_date(request, card=card_id, year=year, month=month)

    def _is_installment_but_not_first(self):
        """
        Método auxiliar para verificar se a transação não é a primeira parcela.

        :return: True se não for a primeira parcela, False caso contrário.
        """
        try:
            if not self.installment_info:
                return False
            installment_number = int(self.installment_info.group(1))
            # Retorna True se NÃO for a primeira parcela
            return installment_number != 1
        except ValueError, AttributeError, IndexError:
            return False

    def _process_transaction_request(self, request):
        """
        Método que complementa a requisição com os dados necessários do model Transaction.

        :param request: Requisição da API.
        :return: Não retorna nada, pois request.data é atualizado diretamente no objeto request.
        """
        description = request.data.get('description')
        # Normaliza possíveis campos de data recebidos no JSON
        # Aceita 'posted_date' ou 'date' (ex: '2026-02-06 02:26:55') e converte para 'YYYY-MM-DD'
        raw_date = request.data.get('posted_date') or request.data.get('date')
        if raw_date:
            try:
                # Se vier no formato 'YYYY-MM-DD HH:MM:SS', pega a parte da data
                if isinstance(raw_date, str) and ' ' in raw_date:
                    raw_date = raw_date.split(' ')[0]
                # Tenta formatar no padrão YYYY-MM-DD
                from statement.utils.datetime import DateTimeUtils

                # If already in YYYY-MM-DD, this will validate
                _ = DateTimeUtils.string_to_date(raw_date)
                request.data['posted_date'] = raw_date
            except Exception:
                # fallback: ignore and keep whatever is in request.data; let form validation handle it
                pass
        request.data['description'] = self._clean_description(description)

        # Monta um dicionário com atributos obrigatórios para o model Transaction
        request.data.update(
            {
                'user': request.user.id,
                'installments_number': self._get_installments_number(description, request.data.get('installment_text')),
                'paid': 0,
                'currency': 'BRL',
                'type': CategoryService.get_by_id(request.data.get('category')).type,
            }
        )

        # Se o lançamento for em uma conta, seta os campos necessários para o processamento
        if request.data.get('account'):
            request.data['account'] = AccountService.get_by_id(request.data.get('account'), request.user).pk
            request.data['payment_date'] = request.data.get('posted_date')

        # Se o lançamento for em um cartão, seta os campos necessários para o processamento
        if request.data.get('card'):
            card = CardService.get_by_id(request.data.get('card'), request.user)
            date = DateTimeUtils.string_to_date(request.data.get('posted_date'))
            payment_date = CardService.set_processing_date(card, date)

            request.data.update(
                {
                    'card': card.id,
                    'payment_date': payment_date.strftime('%Y-%m-%d'),
                }
            )

        # Se foi informado card_number, preserva o id para o ModelForm
        if request.data.get('card_number'):
            try:
                request.data['card_number'] = int(request.data.get('card_number'))
            except Exception:
                pass

        # Se for a primeira parcela de um parcelamento, atualiza o valor para o valor total.
        # O valor da parcela será dividido igualmente dentro de InstallmentService.create(),
        # mais especificamente no método _set_transaction_value(), dentro de _set_first_installment()
        if self.installment_info:
            try:
                installment_number = int(self.installment_info.group(1))
                if installment_number == 1:
                    value = Decimal(str(request.data.get('value', 0)))
                    installments_number = int(request.data.get('installments_number'))
                    if request.data.get('installment_value_mode') == 'total':
                        request.data['_duplicate_value'] = str(installment_values(value, installments_number)[0])
                    else:
                        request.data['_duplicate_value'] = request.data.get('value')
                        request.data['value'] = str(value * installments_number)
            except ValueError, AttributeError, InvalidOperation:
                pass

    def _find_duplicate_transaction(self, request):
        installment_duplicate = self._find_installment_duplicate(request)
        if installment_duplicate:
            return installment_duplicate

        matching_fields = self._get_duplicate_matching_fields(request)
        if not matching_fields:
            return None

        filters = {'user': request.user}
        if request.data.get('account'):
            filters['account_id'] = self._get_fk_id(request.data.get('account'))
        if request.data.get('card'):
            filters['card_id'] = self._get_fk_id(request.data.get('card'))

        for field in matching_fields:
            field_filter = self._build_duplicate_filter(field, request.data)
            if field_filter is None:
                return None
            filters.update(field_filter)

        return Transaction.objects.filter(**filters).first()

    def _find_installment_duplicate(self, request):
        if not request.data.get('installments_number'):
            return None

        posted_date = self._normalize_date(request.data.get('posted_date') or request.data.get('date'))
        if not posted_date:
            return None

        filters = {
            'user': request.user,
            'posted_date': posted_date,
            'paid': self._get_current_installment_number(),
            'installments_number': request.data.get('installments_number'),
        }
        if request.data.get('account'):
            filters['account_id'] = self._get_fk_id(request.data.get('account'))
        card_id = self._get_fk_id(request.data.get('card')) if request.data.get('card') else None
        if request.data.get('card_number'):
            filters['card_number_id'] = self._get_fk_id(request.data.get('card_number'))

        transactions = Transaction.objects.filter(**filters)
        if card_id:
            transactions = transactions.filter(Q(card_id=card_id) | Q(card_number__card_id=card_id))

        matching_fields = self._get_duplicate_matching_fields(request)
        disambiguator_fields = self._get_installment_disambiguator_fields(matching_fields)
        if disambiguator_fields:
            narrowed_transactions = self._narrow_installment_duplicates(
                transactions,
                request.data,
                disambiguator_fields,
            )
            if narrowed_transactions is None:
                return None
            candidates = list(narrowed_transactions[:2])
            return candidates[0] if len(candidates) == 1 else None

        candidates = list(transactions[:2])
        if len(candidates) == 1:
            return candidates[0]
        return None

    def _get_installment_disambiguator_fields(self, matching_fields):
        ignored_fields = {'posted_date', 'account', 'card', 'card_number'}
        return [field for field in matching_fields if field not in ignored_fields]

    def _narrow_installment_duplicates(self, transactions, data, matching_fields):
        for field in matching_fields:
            field_filter = self._build_duplicate_filter(field, data)
            if field_filter is None:
                return None
            transactions = transactions.filter(**field_filter)
        return transactions

    def _get_duplicate_matching_fields(self, request):
        raw_fields = request.data.get('matching_fields') or request.data.get('duplicate_match_fields')
        if isinstance(raw_fields, str):
            try:
                import json

                raw_fields = json.loads(raw_fields)
            except Exception:
                raw_fields = raw_fields.split(',')
        return [field for field in (raw_fields or []) if field]

    def _build_duplicate_filter(self, field, data):
        match field:
            case 'posted_date':
                date_value = self._normalize_date(data.get('posted_date') or data.get('date'))
                return {'posted_date': date_value} if date_value else None
            case 'description':
                return {'description': data.get('description') or ''}
            case 'original_description':
                return {'original_description': data.get('original_description') or ''}
            case 'value':
                try:
                    value = data.get('_duplicate_value') or data.get('value')
                    return {'value': float(value)}
                except TypeError, ValueError:
                    return None
            case 'account':
                account_id = self._get_fk_id(data.get('account'))
                return {'account_id': account_id} if account_id else {'account__isnull': True}
            case 'card':
                card_id = self._get_fk_id(data.get('card'))
                return {'card_id': card_id} if card_id else {'card__isnull': True}
            case 'card_number':
                card_number_id = self._get_fk_id(data.get('card_number'))
                return {'card_number_id': card_number_id} if card_number_id else {'card_number__isnull': True}
            case 'category':
                return {'category_id': self._get_fk_id(data.get('category'))} if data.get('category') else None
            case 'subcategory':
                return {'subcategory_id': self._get_fk_id(data.get('subcategory'))} if data.get('subcategory') else None
            case 'type':
                return {'type': data.get('type') or 'saida'}
            case _:
                return None

    def _get_fk_id(self, value):
        return getattr(value, 'id', value)

    def _get_current_installment_number(self):
        if not self.installment_info:
            return 1
        try:
            return int(self.installment_info.group(1))
        except ValueError, AttributeError, IndexError:
            return 1

    def _normalize_date(self, value):
        if not value:
            return None
        value = str(value).strip()
        for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
            try:
                return datetime.strptime(value[:10], fmt).date()
            except ValueError:
                continue
        try:
            from dateutil.parser import parse

            return parse(value).date()
        except Exception:
            return None

    def _handle_installment_creation(self, result):
        """
        Método auxiliar para criar o parcelamento.

        :param result: Resultado da primeira parcela cadastrada no banco.
        :return: Resposta da API com os dados do parcelamento criado.
        """
        transaction = TransactionService.get_by_id(result.data.get('id'))
        installment = InstallmentService.create(
            form=None,
            user=transaction.user,
            transaction=transaction,
        )
        serializer = BaseSerializer(installment, model=InstallmentService.model)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def _get_installments_number(self, description, installment_text=None):
        """
        Método auxiliar para obter o número de parcelas.

        :param description: Descrição do lançamento.
        :return: Número de parcelas.
        """
        source = installment_text or description
        if source and (not isinstance(source, str) or len(source) > 512):
            raise ValidationError('Descrição de parcelamento inválida.')
        if not source:
            self.installment_info = None
            return 0

        installment_match = re.search(r'(\d+)\s*[/\-]\s*(\d+)', source)

        # Se não for encontrado o padrão 1/10 (parcela/numero_de_parcelas), retorna 0
        if not installment_match:
            self.installment_info = None
            return 0

        self.installment_info = installment_match
        try:
            # retorna o total de parcelas como inteiro
            count = int(installment_match.group(2))
            validate_installment_count(count)
            return count
        except ValueError, IndexError:
            return 0

    def _clean_description(self, description):
        """
        Método auxiliar para limpar a descrição do lançamento.

        :param description: Descrição do lançamento.
        :return: Descrição limpa.
        """
        # Se não há match para a parcela, retorna a descrição original
        if not self.installment_info:
            return description

        # Remove a installment_info do final da descrição (Exemplo: "Parcela 1/3")
        description = description.replace(f' {self.installment_info.group(0)}', '')

        # Remove palavras de parcela junto com separador opcional após (como '-', ':', etc.)
        keywords = ['parcela', 'parc']
        pattern = r'\b(?:' + '|'.join(keywords) + r')\b[\s\-:–—]*'
        description = re.sub(pattern, '', description, flags=re.IGNORECASE)

        # Remove múltiplos espaços e pontuação solta no final
        return re.sub(r'\s+', ' ', description).strip(' -–—:')

    def _serialize_and_return(self, instances, request=None):
        """
        Sobrescreve o método da classe base para passar o request como contexto.
        Necessário para que o serializer acesse query parameters como 'expand'.
        """
        from django.db.models import QuerySet

        if isinstance(instances, QuerySet):
            instances = instances.select_related(
                'account__bank',
                'card',
                'card_number__card',
                'dream',
                'installment',
                'source_notification__card',
            )
        context = {'request': request} if request else {}
        has_many = isinstance(instances, QuerySet) or isinstance(instances, (list, tuple))
        serializer = self._get_serializer(instances, many=has_many, context=context)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def _get_transactions_by_date(self, request, account=None, card=None, year=None, month=None):
        """
        Método auxiliar para obter transações por data.
        """
        kwargs = {'user': request.user, 'payment_date__year': year}

        if month:
            kwargs['payment_date__month'] = month
        if account:
            from django.shortcuts import get_object_or_404

            kwargs['account'] = get_object_or_404(AccountService.model, pk=account, user=request.user)
        if card:
            from django.shortcuts import get_object_or_404

            kwargs['card'] = get_object_or_404(visible_cards(request.user), pk=card)

        home_screen = request.query_params.get('home_screen', '').lower() in ('true', '1', 'yes')

        if home_screen:
            kwargs['home_screen'] = True

        transactions = TransactionService.get_by_filter(**kwargs)

        if not transactions:
            message = 'Lançamentos não encontrados.'
            return Response({'detail': message}, status=status.HTTP_404_NOT_FOUND)

        return self._serialize_and_return(transactions, request=request)

    @action(detail=False, methods=['post'], url_path='import')
    def import_transactions(self, request):
        """
        Método para importar transações.
        """
        file = request.FILES.get('file')
        if not file:
            return Response({'detail': 'Arquivo não encontrado.'}, status=status.HTTP_400_BAD_REQUEST)

        # Obtém o tipo de importação: 'csv' ou 'tasker_json'
        import_type = request.data.get('import_type', 'csv')

        try:
            file_handler = FileHandlerService(request)

            # Se for Tasker JSON, processa as notificações e retorna dados para importação
            if import_type == 'tasker_json':
                notifications_data = file_handler.read_file(file_type='tasker_json')
                # Aqui você pode retornar as notificações processadas
                # O frontend vai lidar com a criação de Notification records
                return Response(notifications_data, status=status.HTTP_200_OK)

            # CSV configurável
            transactions = file_handler.read_file(file_type='csv')
            return Response(transactions, status=status.HTTP_200_OK)
        except ValidationError as error:
            return Response({'errors': ' '.join(error.messages)}, status=400)
        except requests.exceptions.JSONDecodeError as e:
            logger.warning('Erro na conversão para JSON: %s', e)
            return Response({'errors': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except requests.exceptions.RequestException as e:
            logger.warning('Erro na requisição ao transaction_classifier: %s', e)
            return Response({'errors': str(e)}, status=status.HTTP_502_BAD_GATEWAY)
        except Exception as e:  # pylint: disable=broad-except
            return Response({'errors': str(e)}, status=status.HTTP_400_BAD_REQUEST)
