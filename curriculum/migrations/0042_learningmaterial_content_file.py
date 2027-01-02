# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import lms_core.utils_storage
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('curriculum', '0041_videoprogress'),
    ]

    operations = [
        migrations.AddField(
            model_name='learningmaterial',
            name='content_file',
            field=models.FileField(blank=True, max_length=500, null=True, upload_to=lms_core.utils_storage.organization_directory_path),
        ),
    ]
