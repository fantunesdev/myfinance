from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.decorators import method_decorator

from investments.services.transaction import InvestmentTransactionService
from bank_sync.models import InvestmentEvent
from login.models import Profile
from statement.views.base_view import BaseView


class InvestmentsDashboardView(BaseView):
    class_title = 'Investimentos'

    @method_decorator(login_required)
    def dashboard(self, request):
        profile = Profile.objects.filter(user=request.user).only('investments_pin_hash').first()
        context = {
            'investments_pin_enabled': bool(profile and profile.investments_pin_hash),
            'pending_investment_event_count': InvestmentEvent.objects.filter(
                connection__user=request.user,
                state__in=('new', 'historical', 'conflict'),
            ).count(),
            'dashboard_config': {
                'userId': request.user.pk,
                'apiUrl': reverse('investments-dashboard'),
                'syncUrl': reverse('sync_investment_positions'),
            }
        }
        return self._render(
            request, None, 'investments/dashboard.html', context
        )

    @method_decorator(login_required)
    def create_default_wallet(self, request):
        if request.method == 'POST':
            try:
                InvestmentTransactionService.get_or_create_default_wallet(
                    request.user
                )
            except ValidationError as error:
                messages.error(request, ' '.join(error.messages))
            else:
                messages.success(
                    request, 'Carteira padrão criada com sucesso.'
                )
        return redirect('investments_dashboard')
