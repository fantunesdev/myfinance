from bank_sync import event_views
from bank_sync.views import sync_investment_positions
from django.urls import path

from investments.views.asset import AssetView
from investments.views.broker import BrokerView
from investments.views.dashboard import InvestmentsDashboardView
from investments.views.investment import InvestmentView
from investments.views.transaction import InvestmentTransactionView
from investments.views.product import product_detail
from investments.views.operation import InvestmentOperationHistoryView
from investments.views.reminders import investment_reminder_settings

asset_view = AssetView()
broker_view = BrokerView()
dashboard_view = InvestmentsDashboardView()
operation_history_view = InvestmentOperationHistoryView()
investment_view = InvestmentView()
transaction_view = InvestmentTransactionView()

urlpatterns = [
    path('avisos-vencimento/', investment_reminder_settings, name='investment_reminder_settings'),
    path('operacoes/', operation_history_view.history, name='investment_operation_history'),
    path('conciliacao/',event_views.event_page,name='investment_events'),
    path('conciliacao/eventos/',event_views.event_list,name='investment_event_list'),
    path('conciliacao/coletar/',event_views.enqueue,name='investment_event_collect'),
    path('conciliacao/vincular-automaticamente/',event_views.auto_link,name='investment_auto_link'),
    path('conciliacao/extrato/<int:pk>/',event_views.bank_review,name='investment_bank_review'),
    path('conciliacao/extrato/<int:pk>/comprar/',event_views.bank_purchase,name='investment_bank_purchase'),
    path('conciliacao/<int:pk>/',event_views.review,name='investment_event_review'),
    path('sincronizar-pluggy/', sync_investment_positions, name='sync_investment_positions'),
    path('', dashboard_view.dashboard, name='investments_dashboard'),
    path('wallet/default/criar/', dashboard_view.create_default_wallet, name='create_default_investment_wallet'),
    path('aplicar/', investment_view.apply_available_cash, name='apply_available_investment_cash'),
    path('produtos/<int:pk>/', product_detail, name='detail_investment_product'),
    path('brokers/cadastrar/', broker_view.create, name='create_broker'),
    path('brokers/<int:id>/', broker_view.detail, name='detail_broker'),
    path('brokers/editar/<int:id>/', broker_view.update, name='update_broker'),
    path('brokers/remover/<int:id>/', broker_view.delete, name='delete_broker'),
    path('brokers/', broker_view.get_all, name='get_all_broker'),
    path('ativos/cadastrar/', asset_view.create, name='create_asset'),
    path('ativos/<int:id>/', asset_view.detail, name='detail_asset'),
    path('ativos/editar/<int:id>/', asset_view.update, name='update_asset'),
    path('ativos/remover/<int:id>/', asset_view.delete, name='delete_asset'),
    path('ativos/', asset_view.get_all, name='get_all_asset'),
    path('investimentos/cadastrar/', investment_view.create, name='create_investment'),
    path('investimentos/<int:id>/aplicar/', investment_view.apply_from_wallet, name='apply_investment_from_wallet'),
    path('investimentos/<int:id>/resgatar/', investment_view.redeem_to_wallet, name='redeem_investment_to_wallet'),
    path('investimentos/<int:id>/', investment_view.detail, name='detail_investment'),
    path('investimentos/editar/<int:id>/', investment_view.update, name='update_investment'),
    path('investimentos/remover/<int:id>/', investment_view.delete, name='delete_investment'),
    path('investimentos/', investment_view.get_all, name='get_all_investment'),
    path('movimentacoes/cadastrar/', transaction_view.create, name='create_investment_transaction'),
    path(
        'movimentacoes/<int:id>/aplicar/',
        transaction_view.apply_from_wallet_transaction,
        name='apply_from_wallet_transaction',
    ),
    path(
        'movimentacoes/<int:id>/resgatar/',
        transaction_view.redeem_from_investment_transaction,
        name='redeem_from_investment_transaction',
    ),
    path('movimentacoes/<int:id>/', transaction_view.detail, name='detail_investment_transaction'),
    path('movimentacoes/editar/<int:id>/', transaction_view.update, name='update_investment_transaction'),
    path('movimentacoes/remover/<int:id>/', transaction_view.delete, name='delete_investment_transaction'),
    path('movimentacoes/', transaction_view.get_all, name='get_all_investment_transaction'),
]
