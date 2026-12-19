from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from login.models import User


class Broker(models.Model):
    KIND_CHOICES = (
        ('bank', 'Banco'),
        ('broker', 'Corretora'),
        ('exchange', 'Exchange'),
        ('wallet', 'Carteira'),
        ('other', 'Outro'),
    )

    description = models.CharField(max_length=80)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='broker')
    user = models.ForeignKey(User, on_delete=models.PROTECT)

    def __str__(self):
        return self.description

    @property
    def kind_label(self):
        return self.get_kind_display()

    class Meta:
        ordering = ['description']
        unique_together = ('description', 'user')


class Asset(models.Model):
    DEFAULT_VALUATION_POLICY_BY_TYPE = {
        'fixed_income': 'pluggy',
        'variable_income': 'pluggy',
        'crypto': 'pluggy',
        'currency': 'institution',
        'international': 'pluggy',
        'other': 'pluggy',
    }
    TYPE_CHOICES = (
        ('fixed_income', 'Renda fixa'),
        ('variable_income', 'Renda variável'),
        ('crypto', 'Cripto'),
        ('currency', 'Moeda'),
        ('international', 'Exterior'),
        ('other', 'Outro'),
    )
    INCOME_BEHAVIOR_CHOICES = (
        ('none', 'Não gera renda'),
        ('interest', 'Juros/rendimento'),
        ('dividend', 'Dividendos/proventos'),
    )

    description = models.CharField(max_length=120)
    symbol = models.CharField(max_length=20, blank=True)
    asset_type = models.CharField(max_length=30, choices=TYPE_CHOICES)
    income_behavior = models.CharField(max_length=20, choices=INCOME_BEHAVIOR_CHOICES, default='none')
    currency = models.CharField(max_length=3, default='BRL')
    user = models.ForeignKey(User, on_delete=models.PROTECT)

    def __str__(self):
        return self.symbol or self.description

    @property
    def asset_type_label(self):
        return self.get_asset_type_display()

    @property
    def income_behavior_label(self):
        return self.get_income_behavior_display()

    @property
    def default_valuation_policy(self):
        return self.DEFAULT_VALUATION_POLICY_BY_TYPE.get(self.asset_type, 'institution')

    class Meta:
        ordering = ['asset_type', 'description']
        unique_together = ('description', 'symbol', 'user')


class InvestmentProduct(models.Model):
    """Explicit institution product/portfolio grouping; custody lots remain intact."""
    description = models.CharField(max_length=140)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    broker = models.ForeignKey(Broker, on_delete=models.PROTECT)
    asset_type = models.CharField(max_length=30, choices=Asset.TYPE_CHOICES)
    kind = models.CharField(max_length=20, choices=(('product', 'Produto'), ('portfolio', 'Carteira consolidada')), default='product')
    key = models.CharField(max_length=100)
    source_rules = models.JSONField(default=dict, blank=True)
    valuation_policy = models.CharField(max_length=20,
        choices=(('institution', 'Avaliação independente'), ('pluggy', 'Posição Pluggy')),
        default='institution')
    evidence = models.TextField()

    def __str__(self):
        return self.description

    def clean(self):
        super().clean()
        if self.broker_id and self.user_id and self.broker.user_id != self.user_id:
            raise ValidationError('O produto e o intermediário devem pertencer ao mesmo usuário.')
        if not self.evidence.strip():
            raise ValidationError({'evidence': 'Documente o agrupamento do produto.'})
        allowed = {'type', 'subtype', 'rate', 'rateType', 'fixedAnnualRate', 'purchaseDate', 'dueDate', 'issuerCNPJ', 'code', 'isin'}
        if not isinstance(self.source_rules, dict) or set(self.source_rules) - allowed:
            raise ValidationError({'source_rules': 'Condições de produto inválidas.'})

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'broker', 'key'], name='unique_user_investment_product')]


class ProductValuation(models.Model):
    """Dated, evidenced assessment of an entire product, never an income flow."""
    product = models.ForeignKey(InvestmentProduct, on_delete=models.PROTECT, related_name='valuations')
    date = models.DateField()
    value = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(0)])
    basis = models.CharField(max_length=20, choices=(('gross', 'Bruto'), ('net', 'Líquido'), ('reported', 'Saldo informado')))
    source = models.CharField(max_length=120)
    evidence = models.TextField()
    reference_key = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        if not self.evidence.strip() or not self.source.strip():
            raise ValidationError('Informe a origem e a evidência da avaliação.')
        if self.product_id and self.product.valuation_policy != 'institution':
            raise ValidationError('Este produto não usa avaliação independente.')

    class Meta:
        ordering = ['date', 'id']
        constraints = [models.UniqueConstraint(fields=['product', 'reference_key'], name='unique_product_valuation_reference')]


class InvestmentOperation(models.Model):
    """Economic operation that groups internal movements without replacing them."""
    KIND_CHOICES = (
        ('application', 'Aplicação'),
        ('purchase', 'Compra'),
        ('sale', 'Venda'),
        ('redemption', 'Resgate'),
        ('maturity', 'Vencimento'),
        ('income', 'Provento'),
        ('expense', 'Custo ou imposto'),
        ('transfer', 'Transferência'),
        ('valuation', 'Avaliação patrimonial'),
        ('other', 'Outra operação'),
    )
    STATE_CHOICES = (
        ('pending', 'Pendente'),
        ('confirmed', 'Confirmada'),
        ('review', 'Em revisão'),
        ('ignored', 'Ignorada para investimentos'),
        ('corrected', 'Corrigida'),
        ('reversed', 'Revertida'),
    )

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='investment_operations')
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    state = models.CharField(max_length=16, choices=STATE_CHOICES, default='confirmed')
    date = models.DateField()
    description = models.CharField(max_length=180, blank=True)
    notes = models.TextField(blank=True)
    idempotency_key = models.CharField(max_length=120, blank=True, null=True)
    supersedes = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.PROTECT, related_name='revisions'
    )
    movements = models.ManyToManyField(
        'InvestmentTransaction', through='InvestmentOperationMovement', related_name='financial_operations'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'idempotency_key'],
                name='unique_user_investment_operation_key',
            ),
        ]

    def clean(self):
        super().clean()
        if self.supersedes_id and self.supersedes.user_id != self.user_id:
            raise ValidationError('A revisão deve pertencer ao mesmo usuário da operação original.')


class InvestmentOperationMovement(models.Model):
    ROLE_CHOICES = (
        ('primary', 'Movimento principal'),
        ('source', 'Origem'),
        ('destination', 'Destino'),
        ('result', 'Rendimento ou custo'),
        ('valuation', 'Avaliação'),
        ('other', 'Outro efeito'),
    )

    operation = models.ForeignKey(InvestmentOperation, on_delete=models.CASCADE, related_name='movement_links')
    movement = models.ForeignKey('InvestmentTransaction', on_delete=models.CASCADE, related_name='operation_links')
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default='primary')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['operation', 'movement', 'role'], name='unique_operation_movement_role'),
        ]


class Investment(models.Model):
    hidden_detail_fields = ('default_wallet_for', 'default_wallet_for_id', 'product', 'product_id')
    STATUS_CHOICES = (
        ('active', 'Ativo'),
        ('closed', 'Encerrado'),
    )
    VALUATION_POLICY_CHOICES = (
        ('pluggy', 'Posição da instituição via Pluggy'),
        ('institution', 'Avaliação independente/manual'),
    )

    product = models.ForeignKey(InvestmentProduct, null=True, blank=True, editable=False, on_delete=models.PROTECT, related_name='lots')
    description = models.CharField(max_length=140)
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name='investments')
    broker = models.ForeignKey(Broker, on_delete=models.PROTECT, related_name='investments')
    start_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='active')
    valuation_policy_override = models.CharField(
        max_length=20, choices=VALUATION_POLICY_CHOICES, null=True, blank=True
    )
    notes = models.TextField(blank=True)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    default_wallet_for = models.OneToOneField(
        User,
        null=True,
        blank=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name='default_investment_wallet',
    )

    def __str__(self):
        return self.description


class InvestmentReminderPreference(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='investment_reminder_preference')
    days_before = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
    )
    enabled = models.BooleanField(default=True)

    def __str__(self):
        return f'{self.user}: avisar {self.days_before} dias antes'


class InvestmentReminderDispatch(models.Model):
    PHASE_CHOICES = (('upcoming', 'Vencimento próximo'), ('overdue', 'Vencimento ocorrido'))

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='investment_reminder_dispatches')
    investment = models.ForeignKey(Investment, on_delete=models.CASCADE, related_name='reminder_dispatches')
    notification = models.OneToOneField(
        'statement.Notification', on_delete=models.CASCADE, related_name='investment_reminder_dispatch'
    )
    due_date = models.DateField()
    phase = models.CharField(max_length=12, choices=PHASE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=('investment', 'due_date', 'phase'), name='unique_investment_reminder_per_due_phase'
        )]

    def __str__(self):
        return f'{self.investment} · {self.get_phase_display()} · {self.due_date:%d/%m/%Y}'

    @property
    def accepts_pluggy_value(self):
        return self.valuation_policy == 'pluggy'

    @property
    def valuation_policy(self):
        # Group assessments remain authoritative for every lot in that product.
        if self.product_id:
            return self.product.valuation_policy
        if self.valuation_policy_override:
            return self.valuation_policy_override
        from bank_sync.models import ExternalInvestment
        connection_policy = ExternalInvestment.objects.filter(investment=self).values_list(
            'connection__valuation_policy', flat=True
        ).first()
        return connection_policy or self.asset.default_valuation_policy

    def clean(self):
        super().clean()
        if self.product_id and (self.product.user_id != self.user_id
                or self.product.broker_id != self.broker_id
                or self.product.asset_type != self.asset.asset_type
                or self.default_wallet_for_id):
            raise ValidationError('O lote deve corresponder ao proprietário, intermediário e categoria do produto.')

    @property
    def status_label(self):
        return self.get_status_display()

    class Meta:
        ordering = ['asset__asset_type', 'description']


class InvestmentTransaction(models.Model):
    hidden_detail_fields = (
        'operation_id',
        'funding_transaction',
        'funding_transaction_id',
        'redemption_principal',
    )
    TYPE_CHOICES = (
        ('aporte', 'Aporte/Aplicação'),
        ('resgate', 'Resgate'),
        ('rendimento', 'Rendimento/Provento'),
        ('atualizacao', 'Atualização de valor'),
        ('custo', 'Taxa/Imposto'),
    )

    investment = models.ForeignKey(Investment, on_delete=models.PROTECT, related_name='transactions')
    date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    quantity = models.DecimalField(
        max_digits=20, decimal_places=8, null=True, blank=True, validators=[MinValueValidator(Decimal('0'))]
    )
    unit_price = models.DecimalField(
        max_digits=14, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(Decimal('0.000001'))]
    )
    current_value = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    statement_transaction = models.OneToOneField(
        'statement.Transaction',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='investment_transaction',
    )
    operation_id = models.UUIDField(null=True, blank=True, db_index=True)
    funding_transaction = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        editable=False,
        on_delete=models.PROTECT,
        related_name='funded_transactions',
    )
    redemption_principal = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        editable=False,
    )
    affects_value = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    user = models.ForeignKey(User, on_delete=models.PROTECT)

    def __str__(self):
        return f'{self.get_type_display()} - {self.investment}'

    @property
    def type_label(self):
        return self.get_type_display()

    def clean(self):
        super().clean()
        if self.investment_id and self.user_id and self.investment.user_id != self.user_id:
            raise ValidationError('O investimento deve pertencer ao usuário da movimentação.')
        if self.type != 'atualizacao' and self.quantity is not None and self.quantity <= 0:
            raise ValidationError({'quantity': 'A quantidade deve ser positiva.'})
        if self.type == 'atualizacao':
            if self.current_value is None:
                raise ValidationError({'current_value': 'Informe o valor atualizado.'})
        elif self.amount is None or self.amount <= 0:
            raise ValidationError({'amount': 'O valor deve ser maior que zero.'})

    class Meta:
        ordering = ['-date', '-id']
