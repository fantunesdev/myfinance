import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('investments', '0012_backfill_investment_operations'),
        ('statement', '0028_notification_read_severity'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='InvestmentReminderPreference',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('days_before', models.PositiveSmallIntegerField(
                    default=3,
                    validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(365)],
                )),
                ('enabled', models.BooleanField(default=True)),
                ('user', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='investment_reminder_preference',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
        ),
        migrations.CreateModel(
            name='InvestmentReminderDispatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('due_date', models.DateField()),
                ('phase', models.CharField(
                    choices=[('upcoming', 'Vencimento próximo'), ('overdue', 'Vencimento ocorrido')], max_length=12
                )),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('investment', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='reminder_dispatches',
                    to='investments.investment',
                )),
                ('notification', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='investment_reminder_dispatch',
                    to='statement.notification',
                )),
                ('user', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='investment_reminder_dispatches',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
        ),
        migrations.AddConstraint(
            model_name='investmentreminderdispatch',
            constraint=models.UniqueConstraint(
                fields=('investment', 'due_date', 'phase'), name='unique_investment_reminder_per_due_phase'
            ),
        ),
    ]
