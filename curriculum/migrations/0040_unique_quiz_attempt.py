# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from django.db import migrations, models
from django.db.models import Count, F, Min, Q


def repair_attempt_numbers(apps, schema_editor):
    """Renumber only groups with invalid/colliding attempts in chronological order.

    Preserve every submission (including soft-deleted attempts), primary key,
    answer, score, and timestamp. Old ambiguous display numbers cannot be
    restored on rollback; removing the constraint never deletes any attempts.
    """
    submissions = apps.get_model("curriculum", "QuizSubmission")._base_manager.using(
        schema_editor.connection.alias
    )
    groups = submissions.values("student_id", "quiz_id").annotate(
        total=Count("id"), distinct_attempts=Count("attempt_number", distinct=True),
        min_attempt=Min("attempt_number"),
    ).filter(Q(total__gt=F("distinct_attempts")) | Q(min_attempt__lt=1))
    for group in list(groups):
        ids = submissions.filter(student_id=group["student_id"], quiz_id=group["quiz_id"]).order_by(
            "submitted_at", "id",
        ).values_list("id", flat=True)
        for number, pk in enumerate(ids, start=1):
            submissions.filter(pk=pk).exclude(attempt_number=number).update(attempt_number=number)


class Migration(migrations.Migration):
    dependencies = [("curriculum", "0039_discussionthread_discussionreply")]

    operations = [
        migrations.RunPython(repair_attempt_numbers, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="quizsubmission",
            constraint=models.UniqueConstraint(
                fields=("student", "quiz", "attempt_number"),
                name="unique_quiz_attempt_per_student",
            ),
        ),
        migrations.AddConstraint(
            model_name="quizsubmission",
            constraint=models.CheckConstraint(
                condition=models.Q(attempt_number__gte=1),
                name="quiz_attempt_number_positive",
            ),
        ),
    ]
