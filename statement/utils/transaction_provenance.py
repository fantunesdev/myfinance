from django.core.exceptions import ValidationError

from statement.utils.transaction_input import parse_notification

PLUGGY_FACT_LABELS = {
    'description': 'Descrição original',
    'amount': 'Valor original',
    'currency': 'Moeda original',
    'date': 'Data original',
    'purchase_date': 'Data da compra',
    'status': 'Status na origem',
    'direction': 'Tipo na origem',
    'operation': 'Operação na origem',
    'last_four': 'Final do cartão',
    'bill_id': 'Identificador da fatura',
    'forecast': 'Previsão de fatura',
    'payment_type': 'Forma de pagamento na origem',
    'number': 'Número da parcela',
    'total': 'Total de parcelas',
    'source_category': 'Categoria original',
}


def transaction_sources(instance, user):
    """Read saved source evidence without contacting integrations."""
    return transactions_sources([instance], user)[instance.pk]


def transactions_sources(instances, user):
    """Load source evidence for a group with a fixed number of database queries."""
    from bank_sync.models import ExternalTransaction, ProjectedInstallment
    from statement.models import Notification

    instances = list(instances)
    ids = [instance.pk for instance in instances]
    notifications = {
        notification.pk: notification
        for notification in Notification.objects.select_related('card').filter(
            pk__in=[instance.source_notification_id for instance in instances if instance.source_notification_id]
        )
    }
    links = {}
    for link in ExternalTransaction.objects.filter(
        transaction_id__in=ids,
        account__connection__user=user,
    ).select_related('account'):
        links.setdefault(link.transaction_id, []).append(link)
    projections = {
        projection.transaction_id: projection
        for projection in ProjectedInstallment.objects.filter(
            transaction_id__in=ids,
            account__connection__user=user,
            anchor__account__connection__user=user,
        ).select_related('anchor__account')
    }
    return {
        instance.pk: _format_transaction_sources(
            instance,
            user,
            notifications.get(instance.source_notification_id),
            links.get(instance.pk, []),
            projections.get(instance.pk),
        )
        for instance in instances
    }


def _format_transaction_sources(instance, user, notification, links, projection):
    sources = []

    def section(title, rows, note=''):
        sources.append(
            {
                'title': title,
                'rows': [(label, value) for label, value in rows if value is not None and value != ''],
                'note': note,
            }
        )

    if (
        notification
        and (notification.user_id or (notification.card.user_id if notification.card_id else None)) == user.pk
    ):
        section(
            'Notificação',
            [
                ('Aplicativo de origem', notification.app),
                ('Identificador da notificação', notification.pk),
                ('Recebida em', notification.created_at),
                ('Título original', notification.title),
                ('Mensagem original', notification.message),
            ],
        )
    elif instance.source_type == 'notification':
        section(
            'Notificação',
            [
                ('Aplicativo de origem', instance.source_app),
                ('Mensagem original', instance.original_description),
            ],
            'A notificação de origem não está disponível. Estes são os dados preservados no lançamento.',
        )

    if projection and not projection.confirmed and projection.anchor_id not in {link.pk for link in links}:
        links.append(projection.anchor)

    for link in links:
        is_anchor = projection and not projection.confirmed and link.pk == projection.anchor_id
        section(
            'Pluggy — compra de origem da previsão' if is_anchor else 'Pluggy',
            [
                ('Conta na integração', link.account.name),
                ('Identificador da conta', link.account.external_id),
                ('Identificador da transação', link.external_id),
                *[(label, link.facts.get(key)) for key, label in PLUGGY_FACT_LABELS.items()],
            ],
            'Dados originais preservados pela integração. A compra de origem é usada para calcular esta parcela.'
            if is_anchor
            else 'Dados originais preservados pela integração.',
        )

    if not links and instance.source_type in {'pluggy', 'pluggy_projection'}:
        section(
            'Pluggy',
            [
                ('Aplicativo de origem', instance.source_app),
                ('Descrição original', instance.original_description),
                ('Categoria original', instance.source_category),
            ],
            'O registro de origem não está disponível. Estes são os dados preservados no lançamento.',
        )
    return sources


def validate_notification_source(instance, user):
    instance.event_type = instance.event_type or 'unknown'
    notification = instance.source_notification
    if not notification:
        return
    owner = notification.user_id
    if owner is None and notification.card_id:
        owner = notification.card.user_id
    if not user or owner != user.pk:
        raise ValidationError('A notificação de origem não pertence ao usuário.')
    instance.source_type = 'notification'
    instance.source_app = notification.app
    instance.original_description = notification.message
    if not instance.merchant_description:
        instance.merchant_description = parse_notification(notification)['merchant_description']
