# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from datetime import timedelta
import logging

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from curriculum.models import AssignmentSubmission
from curriculum.tasks import evaluate_assignment_submission

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Recover a bounded batch of Pending assignments even if task dispatch or the worker failed.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=100)
        parser.add_argument('--min-age-minutes', type=int, default=5)

    def handle(self, *args, **options):
        limit = options['limit']
        min_age = options['min_age_minutes']
        if limit < 1 or min_age < 0:
            raise CommandError('Limit must be positive and minimum age must be nonnegative.')
        cutoff = timezone.now() - timedelta(minutes=min_age)
        submission_ids = list(AssignmentSubmission.objects.filter(
            status='Pending', submitted_at__lte=cutoff,
        ).order_by('submitted_at', 'pk').values_list('pk', flat=True)[:limit])

        processed = failed = 0
        for submission_id in submission_ids:
            try:
                processed += bool(evaluate_assignment_submission(submission_id))
            except Exception:
                failed += 1
                logger.exception('Recovery failed for assignment submission %s.', submission_id)
        self.stdout.write(f'Checked {len(submission_ids)}; processed {processed}; failed {failed}.')
        if failed:
            raise CommandError('One or more submissions remain Pending; see logs and retry.')
