# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from collections import defaultdict

from celery import shared_task
from django.db import transaction
from django.db.models import Count, Sum, Q
from django.utils import timezone

from analytics.models import DailyOrgMetrics, DailyBatchMetrics
from organizations.models import Organization, Batch, BatchStudent, OrganizationMember
from curriculum.models import Course, Node, StudentNodeProgress, AssignmentSubmission, TaskSubmission, QuizSubmission
from gamification.models import Certificate

AT_RISK_SCORE_THRESHOLD = 50


def completable_nodes(org_id):
    """Published, non-deleted nodes with at least one non-deleted content item."""
    return Node.objects.filter(
        module__course__organization_id=org_id,
        module__course__status='Published',
        module__course__is_deleted=False,
        module__is_deleted=False,
    ).filter(
        Q(chapter__isnull=True) | Q(chapter__is_deleted=False)
    ).filter(
        Q(learning_material__is_deleted=False)
        | Q(task__is_deleted=False)
        | Q(assessment__is_deleted=False)
        | Q(quizzes__is_deleted=False)
    ).distinct()


def _batch_learners(org_id, batches):
    """Return batch -> course -> active enrollment membership UUIDs.

    Both explicitly assigned courses and those assigned to the batch grant
    course access; sets deduplicate any overlap in these relationships.
    """
    courses = Course.objects.filter(organization_id=org_id, status='Published')
    published_ids = set(courses.values_list('id', flat=True))
    batch_courses = defaultdict(set)
    for batch_id, course_id in courses.filter(batches__id__in=batches).values_list('batches__id', 'id'):
        batch_courses[batch_id].add(course_id)

    by_batch = defaultdict(lambda: defaultdict(set))
    enrollments = BatchStudent.objects.filter(
        batch_id__in=batches,
        student__organization__id=org_id,
        student__is_active=True,
        student__is_deleted=False,
        student__user__is_active=True,
        student__user__is_deleted=False,
        is_active=True,
    ).values_list('batch_id', 'student_id', 'course_id')
    for batch_id, student_id, direct_course_id in enrollments:
        assigned = batch_courses[batch_id] | ({direct_course_id} & published_ids)
        for course_id in assigned:
            by_batch[batch_id][course_id].add(student_id)
    return by_batch


def _progress_rows(learners, nodes):
    student_ids = set().union(*learners.values())
    if not student_ids or not nodes:
        return []
    return list(StudentNodeProgress.objects.filter(
        student__uuid__in=student_ids, node_id__in=nodes,
        status__in=['Completed', 'In_Progress'],
    ).values_list('student_id', 'node_id', 'status'))


def _student_score_totals(learners, nodes):
    """Aggregate valid scored attempts on courses assigned to each learner."""
    student_ids = set().union(*learners.values())
    if not student_ids or not nodes:
        return {}
    sources = (
        (AssignmentSubmission.objects.filter(status='Graded', assessment__is_deleted=False), 'awarded_score', 'assessment'),
        (TaskSubmission.objects.filter(status__in=['Approved', 'Graded'], task__is_deleted=False), 'awarded_score', 'task'),
        (QuizSubmission.objects.filter(quiz__is_deleted=False), 'score', 'quiz'),
    )
    totals = defaultdict(lambda: [0.0, 0])
    for queryset, field, relation in sources:
        node_field = f'{relation}__node_id'
        rows = queryset.filter(
            student__uuid__in=student_ids,
            **{f'{node_field}__in': nodes, f'{field}__gte': 0, f'{field}__lte': 100},
        ).values('student_id', node_field).annotate(score_sum=Sum(field), score_count=Count('id')).order_by()
        for row in rows:
            if row['student_id'] not in learners.get(nodes[row[node_field]], ()):
                continue
            entry = totals[row['student_id']]
            entry[0] += float(row['score_sum'])
            entry[1] += row['score_count']
    return totals


@shared_task
def calculate_daily_analytics():
    """Observe today's live state; a rerun replaces today's snapshot.

    Historical membership/content states cannot be reconstructed, so do not
    label today's observations as yesterday or use this task for backfills.
    """
    today = timezone.localdate()
    for org in Organization.objects.filter(is_active=True):
        batches = list(Batch.objects.filter(
            organization=org, is_active=True,
            start_date__lte=today, end_date__gte=today,
        ).values_list('id', flat=True))
        batch_learners = _batch_learners(org.id, batches)

        # The same learner/course may appear in several batches. Count it once
        # in the org denominator, while retaining the individual batch scopes.
        org_learners = defaultdict(set)
        for learners in batch_learners.values():
            for course_id, students in learners.items():
                org_learners[course_id].update(students)
        nodes = dict(completable_nodes(org.id).filter(
            module__course_id__in=org_learners,
        ).values_list('id', 'module__course_id').order_by())
        progress = _progress_rows(org_learners, nodes)
        total_nodes = sum(len(org_learners[course_id]) for course_id in nodes.values())
        completed = sum(
            status == 'Completed' and student_id in org_learners[nodes[node_id]]
            for student_id, node_id, status in progress
        )

        memberships = OrganizationMember.objects.filter(organization=org, user__is_deleted=False)
        active = memberships.filter(is_active=True, user__is_active=True).count()
        inactive = memberships.count() - active
        certificates = Certificate.objects.filter(organization=org, course__organization=org).count()

        with transaction.atomic():
            DailyOrgMetrics.objects.update_or_create(
                organization=org,
                date=today,
                defaults={
                    'total_active_users': active,
                    'total_inactive_users': inactive,
                    'avg_course_completion_rate': round(completed / total_nodes * 100, 2) if total_nodes else 0.0,
                    'total_certificates_issued': certificates,
                },
            )
            for batch_id in batches:
                learners = batch_learners[batch_id]
                batch_nodes = {node_id: course_id for node_id, course_id in nodes.items() if course_id in learners}
                score_totals = _student_score_totals(learners, batch_nodes)
                total_sum = sum(entry[0] for entry in score_totals.values())
                total_count = sum(entry[1] for entry in score_totals.values())
                avg_score = round(total_sum / total_count, 2) if total_count else 0.0

                drop_off = defaultdict(int)
                for student_id, node_id, status in progress:
                    if status == 'In_Progress' and student_id in learners.get(batch_nodes.get(node_id), ()):
                        drop_off[node_id] += 1
                top_drop_node_id = min(drop_off, key=lambda node_id: (-drop_off[node_id], node_id), default=None)
                at_risk_students = sum(
                    1 for score_sum, score_count in score_totals.values()
                    if score_sum / score_count < AT_RISK_SCORE_THRESHOLD
                )
                DailyBatchMetrics.objects.update_or_create(
                    batch_id=batch_id,
                    date=today,
                    defaults={
                        'avg_assignment_score': avg_score,
                        'top_drop_off_node_id': top_drop_node_id,
                        'students_at_risk_count': at_risk_students,
                    },
                )
