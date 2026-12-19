from django.core.management.base import BaseCommand

from investments.services.maturity_reminders import dispatch_due_maturity_reminders


class Command(BaseCommand):
    help = 'Gera notificações para investimentos de renda fixa próximos do vencimento ou vencidos.'

    def handle(self, *args, **options):
        created = dispatch_due_maturity_reminders()
        self.stdout.write(self.style.SUCCESS(f'{created} notificação(ões) de vencimento criada(s).'))
