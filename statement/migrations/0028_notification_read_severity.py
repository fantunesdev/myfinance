from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('statement', '0027_retire_legacy_portfolio')]

    operations = [
        migrations.AddField(
            model_name='notification',
            name='is_read',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='notification',
            name='severity',
            field=models.CharField(
                choices=[('normal', 'Normal'), ('urgent', 'Urgente')], default='normal', max_length=12
            ),
        ),
    ]
