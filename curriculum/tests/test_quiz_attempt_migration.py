# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
def test_attempt_number_migration_preserves_history_and_repairs_only_duplicate_groups():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [(app, migration) for app, migration in latest if app != "curriculum"]
    old.append(("curriculum", "0039_discussionthread_discussionreply"))
    executor.migrate(old)
    try:
        apps = executor.loader.project_state(old).apps
        User = apps.get_model("accounts", "User")
        Org = apps.get_model("organizations", "Organization")
        Member = apps.get_model("organizations", "OrganizationMember")
        Role = apps.get_model("rbac", "Role")
        Course = apps.get_model("curriculum", "Course")
        Module = apps.get_model("curriculum", "Module")
        Node = apps.get_model("curriculum", "Node")
        Quiz = apps.get_model("curriculum", "Quiz")
        Submission = apps.get_model("curriculum", "QuizSubmission")
        Question = apps.get_model("curriculum", "QuizQuestion")
        Option = apps.get_model("curriculum", "QuizOption")
        Answer = apps.get_model("curriculum", "QuizAnswer")

        user = User.objects.create(email="history@example.test")
        org = Org.objects.create(name="History", slug="history", contact_email="history@example.test")
        role, _ = Role.objects.get_or_create(name="student")
        member = Member.objects.create(user=user, organization=org, role=role)
        course = Course.objects.create(organization=org, title="History")
        module = Module.objects.create(course=course, title="Module")
        node = Node.objects.create(module=module, title="Node")
        quiz = Quiz.objects.create(node=node, name="Old")
        other = Quiz.objects.create(node=node, name="Unchanged")
        question = Question.objects.create(quiz=quiz, question_text="Original question")
        option = Option.objects.create(question=question, option_text="Answer")
        first = Submission.objects.create(student=member, quiz=quiz, attempt_number=1, score=25)
        second = Submission.objects.create(student=member, quiz=quiz, attempt_number=1, score=50, is_deleted=True)
        third = Submission.objects.create(student=member, quiz=quiz, attempt_number=0, score=100)
        unaffected = Submission.objects.create(student=member, quiz=other, attempt_number=7, score=10)
        linked_answer = Answer.objects.create(submission=second, question=question, selected_option=option)
        # Equal timestamps must be consistently broken by primary key.
        Submission.objects.filter(quiz=quiz).update(submitted_at=first.submitted_at)

        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        migrated = executor.loader.project_state(latest).apps
        Submission = migrated.get_model("curriculum", "QuizSubmission")
        Answer = migrated.get_model("curriculum", "QuizAnswer")
        attempts = list(Submission._base_manager.filter(quiz_id=quiz.pk).order_by("pk").values_list(
            "pk", "attempt_number", "score", "is_deleted",
        ))
        assert attempts == [(first.pk, 1, 25, False), (second.pk, 2, 50, True), (third.pk, 3, 100, False)]
        assert Submission._base_manager.get(pk=unaffected.pk).attempt_number == 7
        assert Answer._base_manager.get(pk=linked_answer.pk).submission_id == second.pk
    finally:
        MigrationExecutor(connection).migrate(latest)
