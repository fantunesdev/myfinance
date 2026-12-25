import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('login', '0005_profile_enable_fuel_tracking'),
        ('statement', '0028_notification_read_severity'),
    ]

    operations = [
        migrations.CreateModel(
            name='ProductPurchase',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('source_account_key', models.CharField(max_length=64)),
                ('fingerprint', models.CharField(blank=True, max_length=64)),
                ('source_description', models.CharField(max_length=255)),
                ('source_amount', models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ('purchase_date', models.DateField()),
                ('imported_total', models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ('installment_count', models.PositiveSmallIntegerField(default=1)),
                ('first_payment_date', models.DateField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('anchor_transaction', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='anchored_product_purchase', to='statement.transaction')),
                ('card_number', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to='statement.cardnumber')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='product_purchases', to='login.user')),
            ],
        ),
        migrations.CreateModel(
            name='ProductPurchaseItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('description', models.CharField(max_length=255)),
                ('total_value', models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('purchase', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='statement.productpurchase')),
            ],
            options={'ordering': ['id']},
        ),
        migrations.AddField(
            model_name='transaction',
            name='product_purchase',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='transactions', to='statement.productpurchase'),
        ),
        migrations.AddField(
            model_name='transaction',
            name='product_item',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='transactions', to='statement.productpurchaseitem'),
        ),
    ]
