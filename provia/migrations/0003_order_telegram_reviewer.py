from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("provia", "0002_catalog")]

    operations = [
        migrations.AddField(
            model_name="order",
            name="reviewed_by_telegram_id",
            field=models.BigIntegerField(blank=True, null=True),
        ),
    ]
