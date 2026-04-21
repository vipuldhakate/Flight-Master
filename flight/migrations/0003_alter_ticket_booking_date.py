import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("flight", "0002_ticket_payment_fields"),
    ]

    operations = [
        migrations.AlterField(
            model_name="ticket",
            name="booking_date",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
    ]
