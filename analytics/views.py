# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.db import models
from rest_framework import views, response, status, permissions
from analytics.models import DailyOrgMetrics, DailyBatchMetrics
from organizations.models import Batch, BatchStudent, Organization, OrganizationMember
from analytics.tasks import completable_nodes
from gamification.models import GamificationProfile
from curriculum.models import StudentNodeProgress, Course
from drf_spectacular.utils import extend_schema


def _members_with_role(user, org_id, role):
    return OrganizationMember.objects.filter(
        user=user, organization_id=org_id,
        is_active=True, user__is_active=True, user__is_deleted=False,
        organization__is_active=True, organization__is_deleted=False,
    ).filter(
        models.Q(role__name=role, role__is_deleted=False)
        | models.Q(roles__name=role, roles__is_deleted=False)
    ).distinct()


def _active_user(user):
    return user.is_authenticated and user.is_active and not user.is_deleted


def _can_read_batch_metrics(user, batch):
    if not _active_user(user):
        return False
    if user.is_superuser or _members_with_role(user, batch.organization_id, 'org_admin').exists():
        return True
    teachers = _members_with_role(user, batch.organization_id, 'teacher')
    teacher = teachers.first()
    if teacher is None:
        return False
    if teachers.filter(batches__id=batch.id).exists():
        return True
    return Course.objects.filter(
        organization_id=batch.organization_id, batches__id=batch.id,
    ).filter(
        models.Q(teachers__uuid=teacher.uuid) | models.Q(id=teacher.course_id)
    ).exists()


class AdminDashboardView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(summary="Admin Dashboard Analytics Overview")
    def get(self, request, org_id):
        if not _active_user(request.user) or not (
            request.user.is_superuser or _members_with_role(request.user, org_id, 'org_admin').exists()
        ):
            return response.Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        get_object_or_404(Organization, id=org_id, is_active=True)
        metrics = DailyOrgMetrics.objects.filter(organization_id=org_id).first()
        if not metrics:
            return response.Response({"detail": "No metrics available yet."}, status=status.HTTP_404_NOT_FOUND)

        return response.Response({
            "total_active_users": metrics.total_active_users,
            "total_inactive_users": metrics.total_inactive_users,
            "avg_course_completion_rate": metrics.avg_course_completion_rate,
            "total_certificates_issued": metrics.total_certificates_issued,
            "date_calculated": metrics.date,
        })


class TeacherDashboardView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(summary="Teacher Dashboard Batch Analytics")
    def get(self, request, org_id, batch_id):
        batch = get_object_or_404(
            Batch, id=batch_id, organization_id=org_id,
            is_active=True, organization__is_active=True, organization__is_deleted=False,
        )
        if not _can_read_batch_metrics(request.user, batch):
            return response.Response({"detail": "Permission denied."}, status=status.HTTP_403_FORBIDDEN)
        metrics = DailyBatchMetrics.objects.filter(batch=batch).first()
        if not metrics:
            return response.Response({"detail": "No metrics available yet."}, status=status.HTTP_404_NOT_FOUND)

        return response.Response({
            "avg_assignment_score": metrics.avg_assignment_score,
            "top_drop_off_node_id": metrics.top_drop_off_node_id,
            "students_at_risk_count": metrics.students_at_risk_count,
            "date_calculated": metrics.date,
        })


class StudentDashboardView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(summary="Student Gamified Dashboard")
    def get(self, request, org_id):
        user = request.user
        today = timezone.localdate()

        membership = OrganizationMember.objects.filter(
            user=user,
            organization_id=org_id,
            organization__is_active=True,
            organization__is_deleted=False,
            is_active=True,
            user__is_active=True,
            user__is_deleted=False,
        ).first()

        if not membership:
            return response.Response({
                "cards": {
                    "enrolled_courses": 0,
                    "upcoming_mandatory_due_dates": 0,
                    "overall_completion_percentage": 0,
                    "pending_assessments": 0,
                    "certificates_earned": 0,
                    "learning_hours_this_month": None,
                },
                "upcoming_mandatory_due_dates": [],
                "progress": [],
                "resume_learning_node_id": None,
                "gamification": {
                    "points": 0,
                    "level": "Beginner",
                    "badges": [],
                },
                "certificates": [],
            })

        # 1. Enrolled Courses and per-course progress
        enrollment_qs = BatchStudent.objects.filter(
            student=membership,
            is_active=True,
            is_deleted=False,
            batch__organization_id=org_id,
            batch__is_active=True,
            batch__is_deleted=False,
            batch__start_date__lte=today,
            batch__end_date__gte=today,
        ).select_related("batch")
        enrolled_course_ids = self._get_enrolled_course_ids(org_id, enrollment_qs)
        courses = Course.objects.filter(id__in=enrolled_course_ids, organization_id=org_id, status='Published').distinct()

        nodes = completable_nodes(org_id).filter(module__course_id__in=courses.values('id'))
        node_course_field = 'module__course_id'
        total_by_course = dict(
            nodes.order_by().values(node_course_field).annotate(
                count=models.Count('id', distinct=True),
            ).values_list(node_course_field, 'count')
        )
        progress_qs = StudentNodeProgress.objects.filter(
            student=membership, node__in=nodes,
        )
        completed_by_course = dict(
            progress_qs.filter(status='Completed').values('node__module__course_id').annotate(
                count=models.Count('id'),
            ).order_by().values_list('node__module__course_id', 'count')
        )

        progress_data = []
        for course in courses.order_by('id'):
            total = total_by_course.get(course.id, 0)
            completed = completed_by_course.get(course.id, 0)
            progress_data.append({
                "course_id": course.id,
                "course_title": course.title,
                "completion_percentage": round(completed / total * 100) if total else 0,
            })

        total_nodes_all_courses = sum(total_by_course.values())
        overall_completion_percentage = (
            round(sum(completed_by_course.values()) / total_nodes_all_courses * 100)
            if total_nodes_all_courses
            else 0
        )

        # 2. Last accessed assigned node (Resume Learning)
        last_accessed = progress_qs.order_by("-last_accessed", "-id").first()

        # 3. Points and rank
        profile = GamificationProfile.objects.filter(
            organization_member=membership
        ).order_by('-total_points').first()

        pts = profile.total_points if profile else 0
        lvl = profile.current_level if profile else "Beginner"

        from gamification.models import Certificate
        from gamification.serializers import CertificateSerializer

        certs_qs = Certificate.objects.filter(
            student=user,
            organization_id=org_id,
            course__organization_id=org_id,
            is_deleted=False
        ).select_related('course', 'organization', 'template', 'student').order_by('-issued_at')

        cards = {
            "enrolled_courses": len(progress_data),
            "upcoming_mandatory_due_dates": 0,
            "overall_completion_percentage": overall_completion_percentage,
            "pending_assessments": 0,
            "certificates_earned": certs_qs.count(),
            "learning_hours_this_month": None,
        }

        return response.Response({
            "cards": cards,
            "upcoming_mandatory_due_dates": [],
            "progress": progress_data,
            "resume_learning_node_id": last_accessed.node_id if last_accessed else None,
            "gamification": {
                "points": pts,
                "level": lvl,
                "badges": [],
            },
            "certificates": CertificateSerializer(certs_qs, many=True, context={'request': request}).data,
        })

    def _get_enrolled_course_ids(self, org_id, enrollment_qs):
        direct_course_ids = set(
            enrollment_qs.exclude(course_id__isnull=True).values_list("course_id", flat=True)
        )
        batch_ids = enrollment_qs.values_list("batch_id", flat=True)
        batch_course_ids = set(
            Course.objects.filter(
                organization_id=org_id,
                batches__id__in=batch_ids,
            ).values_list("id", flat=True)
        )
        return direct_course_ids | batch_course_ids
