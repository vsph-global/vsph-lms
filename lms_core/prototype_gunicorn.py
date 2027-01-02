# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""Optional Gunicorn hook used only by the company synthetic pilot."""
import os

# Private S3 uploads can outlast Gunicorn's default 30-second worker timeout.
timeout = 300


def on_starting(server):
    if os.environ.get("DJANGO_SETTINGS_MODULE") != "lms_core.prototype_settings":
        raise RuntimeError("Refusing pilot release hook with another settings profile")
    import django
    django.setup()
    from django.core.management import call_command
    from django.db import connections
    from lms_core.prototype_release import PilotReleaseError, check_database

    try:
        call_command("check", deploy=True, fail_level="ERROR", verbosity=0)
        check_database(server.log.info)
    except PilotReleaseError:
        raise
    except Exception:
        # Database/network exceptions can include the DSN or provider details.
        raise RuntimeError("Pilot release preflight failed; no workers started") from None
    finally:
        connections.close_all()
