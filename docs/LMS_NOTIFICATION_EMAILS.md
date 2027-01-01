<!-- SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# LMS learning notification email contracts

Uses the existing VSPH branded HTML templates and existing text/HTML delivery
transport (including its disable flag, Resend recipient policy and configured
SES/Django behavior). No external actions, live test recipients or new mail
provider are required. Every message has one recipient obtained from committed,
current tenant data. Account setup email is separate; pending, inactive,
soft-deleted and password-change-required users do not receive these learning
notices.

| Notice | Existing event | Activation |
| --- | --- | --- |
| Batch enrollment | New enrollment (nested student/bulk enrollment or direct organization student creation/edit), or actual enrollment move | Queued after successful commit; published course list and batch dates |
| New course | Published course actually assigned, or an assigned draft published | One notice per eligible learner in a course-side change; unchanged assignment does not send |
| Batch schedule / new courses | Changed start/end dates or added published courses on a batch | One consolidated notice per enrolled learner, not unrelated edits |
| Assignment feedback | Task review whose decision, score or feedback actually changes | Generic private notice, no score/feedback content |
| Assignment result | Pending automatic assessment transitions to Graded | Generic private notice, not manual-review/error or repeated grading |
| Certificate ready | Real certificate created by existing completion/claim domain service | One notice on creation; no public certificate ID or attachment |
| Deadline digest | Currently no consent/preference or digest schedule | **Renderer only**, default off; no task, trigger or real send |

Recipients are re-read after the transaction commits: membership and user
must still be active, in the same organization; batch/course links and issued
result/certificate must still exist. Learning content is limited to current
published assignments, and learners must have current active enrollment before
assignment result mail. CTA opens ordinary LMS rather than leaking a private
score, feedback, token or deep-link certificate ID.

Old batch enrollment mail used to run inside the enrollment transaction. It is
replaced (not duplicated) by post-commit notification for newly created
records. Existing explicit enrollment bulk flow still sends one per newly
created active enrollment. New course and batch broadcast fan-out is limited
to 25 distinct recipients per logical update; if the limit is exceeded no
partial broadcast is attempted, and a generic warning is logged. Broad
broadcasts need a durable rate-limited outbox before enabling them.

Delivery is best effort: unavailable transport never rolls back a committed
learning change. Unchanged/retried business writes don't knowingly resend
notices. No durable exactly-once mailbox-delivery claim, retry queue, or
historical backfill is made. A deadline digest needs a real stored opt-in,
tenant-authorized reminder selection, frequency/deduplication policy, and
scheduler before activation.

Verification: `lms_core/tests/test_notification_emails.py` exercises real API
writes and the existing grading/certificate service on synthetic local
PostgreSQL, with the transport mocked. No real mail is sent.
