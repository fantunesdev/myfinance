from datetime import date

from dateutil.relativedelta import relativedelta
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction as db_transaction
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.utils.timezone import now

from clients.transaction_classifier.transaction_classifier import TransactionClassifierClient
from statement.access import visible_card_numbers
from statement.forms.core.transaction import TransactionExpenseForm, TransactionForm, TransactionRevenueForm
from statement.forms.general_forms import NavigationForm, UploadFileForm
from statement.models import AppConfig, CardNumber, Transaction
from statement.services.core.card import CardService
from statement.services.core.csv_import_config import CSVImportConfigService
from statement.services.core.fixed_expenses import FixedExpensesService
from statement.services.core.installment import InstallmentService
from statement.services.core.notification import NotificationService
from statement.services.core.subcategory import SubcategoryService
from statement.services.core.transaction import TransactionService
from statement.utils.datetime import DateTimeUtils
from statement.utils.transaction_provenance import transaction_sources
from statement.views.base_view import BaseView


class TransactionView(BaseView):
    """
    View responsável pela gestão dos lançamentos
    """

    class_has_user = True
    class_title = 'Lançamento'
    class_form = TransactionForm
    model = Transaction
    service = TransactionService
    redirect_url = 'get_current_month_transactions'

    def __init__(self):
        """
        Atualiza o dicionário template_is_global sem sobrescrever toda a estrutura da classe base.
        """
        super().__init__()
        self.template_is_global.update(
            {
                'create': False,
                'delete': False,
                'get_all': False,
                'detail': False,
                'update': False,
            }
        )
        self._type = None

    @method_decorator(login_required)
    def create(self, request, type, id=None):
        self._type = type
        # Custom create to include card_numbers_json in the template context
        self._context = 'create'
        user = self._get_user(request)
        if request.method == 'POST':
            form = self._set_form(request, instance=None)
            if form.is_valid():
                try:
                    with db_transaction.atomic():
                        instance = self.service.create(form=form, user=user, id=id)
                        self._custom_actions(request=request, form=form, instance=instance)
                except ValidationError as error:
                    form.add_error(None, error.messages)
                else:
                    return redirect(self.redirect_url)
            else:
                print('Formulário inválido:')
                print(form.errors)
        else:
            form = self._set_form(request, instance=None)

        # Fornece os números de cartão em JSON para uso pelo JavaScript do formulário
        card_numbers_qs = visible_card_numbers(request.user)
        card_numbers = list(card_numbers_qs.values('id', 'number', 'name', 'card_id', 'home_screen'))

        specific_content = {
            'create': True,
            'card_numbers_json': card_numbers,
        }
        template = self._set_template_by_global_status('create')
        return self._render(request, form, template, specific_content)

    @method_decorator(login_required)
    def get_current_month(self, request):
        """
        View responsável por exibir os lançamentos ano-mês atual.
        """
        year, month = self._get_current_month(request)
        return self.get_by_year_and_month(request, year, month)

    @method_decorator(login_required)
    def get_by_year_and_month(self, request, year, month):
        """
        View responsável por exibir os lançamentos de um ano e mês específicos.
        """
        filters = self._set_monthly_filter_by_date_attr('payment', request.user, year, month, home_screen=True)
        filters.update(self._set_additional_filters())
        instances = self.service.get_by_filter(**filters)
        template = self._set_template_by_global_status('get_all')
        specific_context = self._set_specific_context(instances, year, month)
        return self._render(request, None, template, specific_context)

    @method_decorator(login_required)
    def get_by_year(self, request, year):
        """
        View responsável por exibir os lançamentos de um ano e mês específicos.
        """
        instances = self.service.get_by_filter(payment_date__year=year, user=request.user, home_screen=True)
        template = self._set_template_by_global_status('get_all')
        specific_context = {
            'instances': instances,
            'navigation': {
                'previous': year - 1,
                'current': year,
                'next': year + 1,
            },
        }
        return self._render(request, None, template, specific_context)

    @method_decorator(login_required)
    def get_by_description(self, request, description):

        """
        View de pesquisa, exibe lançamentos por palavras chave
        """
        kwargs = {
            'description__icontains': description,
            'user': request.user,
        }
        instances = self.service.get_by_filter(**kwargs)
        template = self._set_template_by_global_status('get_all')
        specific_context = {'instances': instances}
        return self._render(request, None, template, specific_context)

    @method_decorator(login_required)
    def import_transactions(self, request):
        """
        Página que faz o upload para o carregamento de lançamentos por arquivo
        """
        form = UploadFileForm(request.user)

        specific_context = {
            'notifications_json': [],
        }

        return self._render(request, form, 'transaction/import.html', specific_context)

    @method_decorator(login_required)
    def import_data(self, request):
        """
        Página que oferece opções de importação: por arquivo ou por notificações
        """
        form = UploadFileForm(request.user)
        csv_import_configs = CSVImportConfigService.get_all(request.user).select_related('account', 'card')
        card_numbers_qs = CardNumber.objects.select_related('card').filter(card__user=request.user)
        card_numbers = list(card_numbers_qs.values('id', 'number', 'name', 'card_id', 'home_screen'))

        # Busca as notificações não usadas (vinculadas e não vinculadas)
        notifications = []
        all_notifications = list(NotificationService.get_by_filter(is_used=False))

        # Busca os cartões do usuário para validação
        cards = CardService.get_all(request.user)
        card_ids = {card.id for card in cards}

        # Tenta identificar proprietário (cartão e card_number quando possível) para todas as notificações
        previous_cards = {n.id: n.card_id for n in all_notifications}
        CardService.are_notifications_owner(cards, all_notifications)

        # Persist newly identified cards so the confirmed transaction can retain its origin.
        for notification in all_notifications:
            if notification.card_id and not previous_cards[notification.id]:
                notification.save(update_fields=['card'])

        # Filtra apenas as notificações que pertencem aos cartões do usuário
        # Se houver títulos habilitados configurados, filtra pelas notificações cujo
        # título esteja ativo. Caso contrário, não aplica esse filtro para manter
        # compatibilidade quando a tabela não existir ou não estiver populada.
        try:
            from statement.services.core.notification_title import NotificationTitleService

            enabled_titles = NotificationTitleService.get_enabled_titles_for_user(request.user)
        except Exception as e:
            enabled_titles = None

        # normalize enabled titles for case-insensitive / substring matching
        if enabled_titles is None:

            def _title_allowed(n):
                return True

        else:
            enabled_norm = [t.lower() for t in enabled_titles]

            def _title_allowed(n):
                t = (n.title or '').lower()
                for et in enabled_norm:
                    if et in t or t in et:
                        return True
                return False

        user_notifications = [
            n for n in all_notifications if getattr(n, 'card_id', None) in card_ids and _title_allowed(n)
        ]

        # Converte as notificações em transações para exibição
        for notification in user_notifications:
            transaction_data = NotificationService.build_transaction_from_notification(
                notification, request.user, notification.card
            )
            # Formata para o padrão do JavaScript
            value = transaction_data.get('value', '')
            if isinstance(value, str):
                value = value.replace(',', '.')  # Converte formato BR para padrão
                try:
                    value = float(value)
                except (ValueError, TypeError):
                    value = 0

            try:
                microservice_client = TransactionClassifierClient(request.user)
                if transaction_data.get('ignored_fixed_expense') or transaction_data['event_type'] in ('card_payment', 'unknown') or not transaction_data['merchant_description'] or not AppConfig.get_solo().enable_transaction_classifier:
                    predicted = {'category_id': None, 'subcategory_id': None, 'description': transaction_data['description']}
                else:
                    predicted = microservice_client.predict(
                        transaction_data['merchant_description'], '',
                        source_type='notification', source_app=transaction_data['source_app'],
                        event_type=transaction_data['event_type'], merchant_description=transaction_data['merchant_description'],
                    )
            except Exception as e:
                predicted = {
                    'category_id': None,
                    'subcategory_id': None,
                    'description': transaction_data.get('description', ''),
                }
                print(f'Erro ao classificar transação da notificação {notification.id}:', e)
            notifications.append(
                {
                    'id': notification.id,
                    'date': transaction_data.get('posted_date', '').strftime('%Y-%m-%d')
                    if transaction_data.get('posted_date')
                    else '',
                    'value': value,
                    'category': predicted['category_id'],
                    'subcategory': predicted['subcategory_id'],
                    'description': predicted['description'],
                    'original_description': notification.message if hasattr(notification, 'message') else '',
                    'card_id': getattr(notification, 'card_id', None),
                    'card_description': getattr(notification.card, 'description', None)
                    if getattr(notification, 'card', None)
                    else None,
                    'card_number_id': getattr(notification, 'card_number_id', None),
                    'card_number_display': (
                        (
                            getattr(notification, 'card_number', None)
                            and (notification.card_number.name or notification.card_number.number)
                        )
                        if getattr(notification, 'card_number', None)
                        else None
                    ),
                    'notification_id': notification.id,
                    'ignored_fixed_expense': transaction_data.get('ignored_fixed_expense', False),
                    'fixed_transaction_id': transaction_data.get('fixed_transaction_id'),
                    **{key: transaction_data[key] for key in ('merchant_description', 'source_type', 'source_app', 'source_notification', 'event_type', 'needs_review', 'review_reason')},
                }
            )

        # Ordena notificações por cartão e por número do cartão para facilitar agrupamento no frontend
        notifications.sort(key=lambda n: (n.get('card_id') or 0, n.get('card_number_id') or 0))
        specific_context = {
            'file_notifications_json': [],
            'notifications_json': notifications,
            'has_notifications': len(notifications) > 0,
            'csv_import_configs': csv_import_configs,
            'csv_import_configs_json': [
                    {
                        'id': config.id,
                        'name': config.name,
                        'target_model': config.target_model,
                        'date_column': config.date_column,
                        'description_column': config.description_column,
                        'value_column': config.value_column,
                        'installment_column': config.installment_column,
                        'installment_format': config.installment_format,
                        'payment_method': config.payment_method,
                        'account': config.account_id,
                        'card': config.card_id,
                        'matching_fields': config.matching_fields or [],
                    }
                    for config in csv_import_configs
                ],
            'card_numbers_json': card_numbers,
        }

        source = request.GET.get('fonte', 'pluggy')
        specific_context['import_source'] = source if source in {'pluggy', 'notifications', 'file'} else 'pluggy'
        specific_context['prefer_pluggy'] = specific_context['import_source'] == 'pluggy'

        return self._render(request, form, 'transaction/import_base.html', specific_context)

    def _get_current_month(self, request):
        """
        Obtém o mês atual levando em conta a configuração de "next month view" do perfil.
        Se o usuário habilitou e o dia atual for maior ou igual ao configurado, avança um mês.
        """
        today = now()
        from statement.services.next_month_view import NextMonthViewService

        try:
            nm = NextMonthViewService.get(request.user)
        except Exception:
            nm = None

        if nm and getattr(nm, 'active', False):
            try:
                day = int(getattr(nm, 'day', 0))
            except Exception:
                day = 0
            if day > 0 and today.day >= day:
                dt = today + relativedelta(months=1)
                return [dt.year, dt.month]
        return [today.year, today.month]

    def _set_monthly_filter_by_date_attr(self, attr, user, year, month, **extra_filters):
        """
        Seta os filtros por data, seja payment_date ou posted_date.
        """
        return {
            f'{attr}_date__year': year,
            f'{attr}_date__month': month,
            'user': user,
            **extra_filters,
        }

    def _set_additional_filters(self, **kwargs):
        """
        Método que permite subclasses adicionarem filtros específicos.

        :kwargs (dict): Os filtros para o select.

        :seealso: Consulte os atributos do modelo em statement/models.py
        :seealso: https://docs.djangoproject.com/en/4.2/ref/models/querysets/#filter
        """
        return {}

    def _add_context_on_templatetags(self, request, instance):
        card_numbers_qs = visible_card_numbers(request.user)
        card_numbers = list(card_numbers_qs.values('id', 'number', 'name', 'card_id', 'home_screen'))
        return {
            'card_numbers_json': card_numbers,
            'transaction_sources': transaction_sources(instance, request.user)
            if self._context in {'detail', 'delete'} else [],
        }

    def _set_specific_context(self, instances, year, month, **kwargs):
        # Calcula o valor total para o conjunto renderizado (de forma eficiente quando possível)
        from django.db.models import Sum

        try:
            total_value = instances.aggregate(total=Sum('value'))['total'] or 0
        except Exception:
            total_value = sum((getattr(i, 'value', 0) or 0) for i in instances)

        return {
            'instances': instances,
            'total_value': total_value,
            **self._set_dashboard_templatetags(instances, year, month),
            **self.set_navigation_templatetags(year, month),
            'year_month': DateTimeUtils.date(year, month, 1),
            **kwargs,
        }

    def _set_dashboard_templatetags(self, instances, year, month):
        """
        Seta as templatetags de receitas, despesas, cartões, dinheiro e fixas para o dashboard
        """
        revenue = 0
        expenses = 0
        card = 0
        cash = 0
        fixed = 0
        subcategory_config_cache = {}
        dashboard_excluded_transaction_ids = set()
        for instance in instances:
            if instance.subcategory_id not in subcategory_config_cache:
                subcategory_config_cache[instance.subcategory_id] = SubcategoryService.get_chart_config_values(
                    instance.user,
                    instance.subcategory_id,
                )

            if not subcategory_config_cache[instance.subcategory_id]['show_in_monthly_cashflow_donut']:
                dashboard_excluded_transaction_ids.add(instance.id)
                continue

            if instance.type == 'saida':   # Saídas
                payment_card = instance.card
                if not payment_card and getattr(instance, 'card_number_id', None):
                    payment_card = instance.card_number.card
                # Pré-pagos são gastos à vista, mesmo quando vinculados a um cartão.
                if payment_card and not payment_card.prepaid:
                    card += instance.value
                # Despesas à vista
                else:
                    cash += instance.value

                # Contagem das despesas fixas
                if instance.fixed:
                    fixed += instance.value

                # Contagem total de gastos
                expenses += instance.value
            else:   # Entradas
                revenue += instance.value
        if instances:
            fixed_expenses = FixedExpensesService.get_active_by_date(year, month, instances[0].user)
            fixed += sum(map(lambda x: x.value, fixed_expenses))
        return {
            'dashboard_excluded_transaction_ids': dashboard_excluded_transaction_ids,
            'dashboard': {
                'card': card,
                'cash': cash,
                'difference': revenue - expenses,
                'expenses': expenses,
                'fixed': fixed,
                'revenue': revenue,
            }
        }

    def _set_form(self, request, instance):
        """
        Permite que subclasses customizem o formulário
        """
        match self._context:
            case 'create':
                if request.method == 'POST':
                    post_data = request.POST.dict()
                    post_data['type'] = self._type
                    return self.class_form(request.user, post_data, request.FILES or None)

                # Preparar dados iniciais a partir do query string
                initial_data = {}
                dream_id = request.GET.get('dream')
                if dream_id:
                    initial_data['dream'] = dream_id

                if self._type == 'entrada':
                    return TransactionRevenueForm(request.user, initial=initial_data)
                return TransactionExpenseForm(request.user, initial=initial_data)
            case 'update':
                if request.method == 'POST':
                    return self.class_form(request.user, request.POST, request.FILES, instance=instance)
                else:
                    return self.class_form(request.user, instance=instance)
            case _:
                raise ValueError('Sem contexto definido.')

    def _custom_actions(self, request, form, instance):
        """
        Sobrescreve o método da classe mãe para adicionar ações depois que as ações de create, update ou delete
        são executadas.

        :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
        :form (ModelForm): O formulário do modelo da instância.
        :instance: A instância criada, atualizada ou removida no banco de dados.
        """
        # Bank occurrences and forecasts must not regenerate legacy installments.
        if getattr(instance, 'source_type', '') in ('pluggy', 'pluggy_projection'):
            return
        match self._context:
            case 'create':
                if instance.installments_number > 0:
                    user = self._get_user(request)
                    InstallmentService.create(form=form, user=user, transaction=instance)
            case 'update':
                if instance.installments_number > 0 and not instance.installment:
                    user = self._get_user(request)
                    InstallmentService.create(form=form, user=user, transaction=instance)

    def set_navigation_templatetags(self, year, month):
        """
        Seta as templatetags para o menu superior de navegação por mês e ano.

        :year (int): Ano.
        :month (int): Mês.
        """
        year_month = date(year, month, 1)
        next_month = year_month + relativedelta(months=1)
        previous_month = year_month - relativedelta(months=1)
        return {
            'navigation': {
                'previous': previous_month,
                'next': next_month,
                'month': month,
                'year': year,
                'form': NavigationForm(initial={'year': year, 'month': month}),
            }
        }
