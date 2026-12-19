from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from investments.models import InvestmentReminderPreference


class InvestmentReminderPreferenceForm(forms.ModelForm):
    days_before = forms.IntegerField(
        label='Avisar quantos dias antes do vencimento', min_value=1, max_value=365,
        help_text='Escolha um prazo entre 1 e 365 dias.',
    )

    class Meta:
        model = InvestmentReminderPreference
        fields = ('enabled', 'days_before')
        labels = {'enabled': 'Receber avisos de vencimento'}


@login_required
@require_http_methods(['GET', 'POST'])
def investment_reminder_settings(request):
    preference, _ = InvestmentReminderPreference.objects.get_or_create(user=request.user)
    form = InvestmentReminderPreferenceForm(request.POST or None, instance=preference)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Preferências de vencimento salvas.')
        return redirect('investment_reminder_settings')
    return render(request, 'investments/reminder_settings.html', {'form': form})
