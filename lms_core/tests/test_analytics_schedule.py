# SPDX-FileCopyrightText: 2026 Open Source Contributors
# SPDX-License-Identifier: Apache-2.0

from celery.schedules import crontab

from lms_core.celery import app


def test_daily_analytics_has_one_schedule():
    entries = [
        entry for entry in app.conf.beat_schedule.values()
        if entry["task"] == "analytics.tasks.calculate_daily_analytics"
    ]
    assert len(entries) == 1
    assert entries[0]["schedule"] == crontab(hour=0, minute=5)
    assert app.conf.timezone == "UTC"
