from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("flight", "0003_alter_ticket_booking_date"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="ticket",
            name="payment_method",
        ),
        migrations.RemoveField(
            model_name="ticket",
            name="payment_provider_order_id",
        ),
        migrations.RemoveField(
            model_name="ticket",
            name="payment_provider_payment_id",
        ),
    ]
