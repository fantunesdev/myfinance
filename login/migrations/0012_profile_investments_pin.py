from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('login', '0011_trustedbrowser'),
    ]

    operations = [
        migrations.AddField(
            model_name='profile',
            name='investments_pin_hash',
            field=models.CharField(blank=True, default='', max_length=128),
        ),
        migrations.AddField(
            model_name='profile',
            name='investments_pin_version',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='profile',
            name='investments_pin_failures',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='profile',
            name='investments_pin_locked_until',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
