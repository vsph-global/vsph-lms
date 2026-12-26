# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from curriculum.models import StudentNodeProgress
from curriculum.completion import node_requirements
from gamification.models import GamificationProfile, NodeCompletionReward
from organizations.models import OrganizationMember


logger = logging.getLogger(__name__)
NODE_COMPLETION_POINTS = 10


def _level_for_points(points):
    if points >= 500:
        return "Expert"
    if points >= 250:
        return "Intermediate"
    if points >= 100:
        return "Novice"
    return None


@receiver(post_save, sender=StudentNodeProgress)
def update_gamification_on_completion(sender, instance, created, **kwargs):
    if instance.status != "Completed" or instance.is_deleted or kwargs.get("raw"):
        return

    # The progress FK points to a membership, not a global user. Check
    # requirements even for a legacy/admin-created Completed row.
    with transaction.atomic():
        member = OrganizationMember.objects.select_for_update().filter(pk=instance.student.pk).first()
        if not member:
            return
        _, unmet = node_requirements(member, instance.node)
        if unmet:
            return

        _, reward_created = NodeCompletionReward.objects.get_or_create(
            organization_member=member,
            node=instance.node,
            defaults={'points': NODE_COMPLETION_POINTS},
        )
        if reward_created:
            profile, _ = GamificationProfile.objects.get_or_create(organization_member=member)
            profile = GamificationProfile.objects.select_for_update().get(pk=profile.pk)
            profile.total_points += NODE_COMPLETION_POINTS
            level = _level_for_points(profile.total_points)
            if level:
                profile.current_level = level
            profile.save()

        # Recheck certificate eligibility even when the once-only reward was
        # already recorded (such as after a transient issuance failure).
        try:
            from gamification.utils import get_or_create_course_certificate
            get_or_create_course_certificate(
                user=member.user,
                course=instance.node.module.course,
            )
        except Exception:
            logger.exception("Certificate issuance failed after completing node %s", instance.node_id)
