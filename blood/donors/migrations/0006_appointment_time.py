from datetime import time

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('donors', '0005_donation_bloodstock'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='appointment',
            name='one_appointment_per_donor_per_day',
        ),
        migrations.AddField(
            model_name='appointment',
            name='appointment_time',
            field=models.TimeField(default=time(9, 0)),
        ),
        migrations.AddConstraint(
            model_name='appointment',
            constraint=models.UniqueConstraint(
                fields=('donor', 'appointment_date', 'appointment_time'),
                name='one_appointment_per_donor_per_time',
            ),
        ),
    ]
