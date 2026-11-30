
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect
from django.utils.decorators import method_decorator

from statement.access import visible_card_numbers
from statement.forms.core.installment import AdvanceInstallmentForm, InstallmentForm
from statement.models import Installment
from statement.services.core.installment import InstallmentService
from statement.services.core.transaction import TransactionService
from statement.utils.transaction_provenance import transactions_sources
from statement.views.base_view import BaseView


class InstallmentView(BaseView):
    """
    View responsável pela gestão dos parcelamentos
    """

    class_has_user = True
    class_title = 'Parcelamento'
    class_form = InstallmentForm
    model = Installment
    service = InstallmentService
    redirect_url = 'get_current_month_transactions'

    def __init__(self):
        """
        Atualiza o dicionário template_is_global sem sobrescrever toda a estrutura da classe base.
        """
        super().__init__()
        self.template_is_global.update(
            {
                'delete': False,
                'detail': False,
                'update': False,
            }
        )
        self._first_transaction = None

    @method_decorator(login_required)
    def update(self, request, id):
        try:
            instance = self.service.get_by_id(id, request.user)
        except self.model.DoesNotExist as error:
            raise Http404 from error
        self._first_transaction = self._get_transaction(request, id)
        self._context = 'update'
        form = self._set_form(request, instance)
        if form.is_valid():
            self._preserve_unrendered_fields_after_validation(form, self._first_transaction)
            try:
                self._custom_actions(request=request, form=form, instance=form.instance)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return redirect(self.redirect_url)

        additional_context = self._add_context_on_templatetags(request, instance)
        specific_content = {
            'old_instance': instance,
            'update': True,
            **additional_context,
        }
        template = self._set_template_by_global_status('update')
        return self._render(request, form, template, specific_content)

    @method_decorator(login_required)
    def advance_transactions(self, request, id):
        user = self._get_user(request)
        installment = self.service.get_by_id(id, user)
        transactions = TransactionService.get_by_filter(installment=installment)
        if request.method == 'POST':
            form = AdvanceInstallmentForm(request.POST)
            if form.is_valid():
                InstallmentService.advance_transactions(form, transactions)
                return redirect(self.redirect_url)
            else:
                print(form.errors)
        else:
            form = AdvanceInstallmentForm()
        specific_content = {'transactions': transactions}
        return self._render(request, form, 'installment/advance.html', specific_content)

    def _get_transactions(self, request, id):
        """
        Obtém as parcelas de um parcelamento.

        :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
        :id (int): A chave primária do parcelamento
        """
        kwargs = {
            'installment': id,
            'user': request.user,
        }
        transactions = TransactionService.get_by_filter(**kwargs).order_by('paid', 'pk')
        return transactions

    def _get_transaction(self, request, id):
        """
        Obtém as parcelas de um parcelamento.

        :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
        :id (int): A chave primária do parcelamento
        """
        kwargs = {
            'installment': id,
            'user': request.user,
        }
        transactions = TransactionService.get_by_filter(**kwargs).order_by('paid', 'pk').first()
        return transactions

    def _add_context_on_templatetags(self, request, instance):
        card_numbers = list(visible_card_numbers(request.user).values('id', 'number', 'name', 'card_id', 'home_screen'))
        transactions = TransactionService.get_by_filter(installment=instance, user=request.user).order_by('paid', 'pk')
        context = {
            'transactions': transactions,
            'card_numbers_json': card_numbers,
        }
        if self._context not in {'detail', 'delete'}:
            return context

        transactions = transactions.select_related(
            'currency', 'category', 'subcategory', 'account__bank', 'account__type',
            'card__flag', 'card_number', 'dream',
        )
        rows = list(transactions)
        sources = []
        evidence = transactions_sources(rows, request.user)
        for row in rows:
            for source in evidence[row.pk]:
                existing = next((item for item in sources if (
                    item['title'] == source['title'] and item['rows'] == source['rows']
                    and item['note'] == source['note']
                )), None)
                if existing:
                    existing['installments'].append(row.paid)
                else:
                    sources.append({**source, 'installments': [row.paid]})
        effected_count = sum(row.effected for row in rows)
        context.update({
            'transactions': transactions,
            'first_transaction': rows[0] if rows else None,
            'installment_count': len(rows),
            'effected_count': effected_count,
            'pending_count': len(rows) - effected_count,
            'projection_count': sum(row.source_type == 'pluggy_projection' for row in rows),
            'has_variable_values': len({row.value for row in rows}) > 1,
            'first_payment_date': min((row.payment_date for row in rows), default=None),
            'last_payment_date': max((row.payment_date for row in rows), default=None),
            'transaction_sources': sources,
        })
        return context

    def _set_form(self, request, instance):
        """
        Sobrescreve a função da classe pai para retornar um formulário customizado
        """
        return InstallmentForm(request.user, request.POST or None, instance=self._first_transaction)

    def _preserve_unrendered_fields_after_validation(self, form, original_instance):
        original_transaction = type(self._first_transaction).objects.get(pk=self._first_transaction.pk)
        super()._preserve_unrendered_fields_after_validation(form, original_transaction)

    def _custom_actions(self, request, form, instance):
        """
        Sobrescreve o método da classe mãe para adicionar ações depois que as ações de create, update ou delete
        são executadas.

        :request (django.http.HttpRequest): - Informações sobre o cabeçalho, método e outros dados da requisição.
        :form (ModelForm): O formulário do modelo da instância.
        :instance: A instância criada, atualizada ou removida no banco de dados.
        """
        match self._context:
            case 'update':
                transactions = self._get_transactions(request, instance.installment_id)
                InstallmentService.update_installment_plan(request, form, transactions)
