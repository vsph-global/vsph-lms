# Analytics

## Daily snapshots

The Celery task `analytics.tasks.calculate_daily_analytics` calculates metrics
for active organizations and active batches whose date window includes the
observation date. The date is the Django local date at task start (UTC under
the default configuration). These are observations of live records, not
historical event reconstruction. Reruns replace the same date's snapshot;
earlier records are retained. Old snapshots computed before this change may
use the previous definition and should not be compared without that caveat.

* Active users: non-deleted memberships of non-deleted users, with both the
  membership and user active. Inactive users: remaining such memberships.
* Completion rate: completed learner/node pairs divided by all assigned
  completable learner/node pairs, including learners with no progress rows.
  A learner needs an active membership, account and enrollment in an
  in-window active batch. Courses are the union of directly assigned and
  batch-assigned published courses. Nodes must be non-deleted, structurally
  active and contain at least one non-deleted learning material, assessment,
  task or quiz. A learner assigned the same course in multiple batches counts
  only once in organization metrics. No eligible nodes yields 0%.
* Certificates: total non-deleted issued certificate records for the
  organization, not just certificates issued that day. This refers to the
  gamification certificate records used by the public certificate API.
* Batch score: arithmetic mean of valid 0–100 scored graded assignment,
  approved/graded task and quiz attempts within each learner's assigned
  courses. Students at risk have at least one eligible score and an
  individual mean below 50%; learners with no scored attempts are not
  classified as at risk by this measure. With no scores, the API retains
  its existing numeric 0.0 sentinel (not evidence of an actual scored zero).
* Top drop-off node: node with the largest number of eligible learners
  whose persisted status is `In_Progress`. Ties favor the lowest node ID;
  no such progress gives null. This is a progress-state signal, not a
  prediction of abandonment.

The task makes grouped/set-based queries rather than one query per learner.

## API and permissions

* `GET /api/organizations/analytics/{org_id}/daily-metrics/`:
  latest snapshot for an active organization; active organization admins
  or active platform superusers.
* `GET /api/organizations/{org_id}/batches/{batch_id}/analytics/`:
  latest snapshot for an active batch in its active organization; active
  platform superusers, active organization admins, and active teachers with
  an explicit batch assignment or a teacher/course assignment to one of the
  batch's courses. Learners use their personal dashboard instead. Both
  primary and secondary active membership roles are recognized.
* `GET /api/organizations/{org_id}/students/me/dashboard/`:
  personal dashboard. Only currently assigned courses and their completable
  nodes contribute to completion or resume-learning. The signed-in learner
  with no active membership receives the existing empty payload.

Snapshot endpoints expose the actual `date_calculated` (observation date),
and return 404 when no visible snapshot exists. An older snapshot may still
be visible for an active batch whose enrollment window has since ended.

## Testing

```bash
poetry run pytest analytics/tests -p no:cacheprovider --no-cov -q
```

Tests cover URL resolution, tenant/role policy, enrollment boundaries,
completion and scores, certificate totals, rerun idempotency and bounded
query count as the learner count grows.
