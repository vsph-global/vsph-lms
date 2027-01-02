# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from curriculum.models import Course, LearningMaterial, Module, Node
from organizations.models import Organization


@pytest.fixture
def setup(db):
    admin = User.objects.create_superuser(email="admin@files.test", password="password123")
    org = Organization.objects.create(name="Files Org", slug="files-org")
    course = Course.objects.create(organization=org, title="Course")
    module = Module.objects.create(course=course, title="Module")
    client = APIClient()
    client.force_authenticate(user=admin)
    return client, org, course, module


@pytest.mark.django_db
def test_node_create_stores_uploaded_file_and_clears_url(setup):
    client, org, course, module = setup
    response = client.post(
        reverse("node-create", kwargs={
            "org_id": org.id, "course_id": course.id, "module_id": module.id,
        }),
        {
            "title": "Uploaded video",
            "learning_material_content_type": "Video",
            "learning_material_content_url": "https://example.com/old.mp4",
            "learning_material_content_file": SimpleUploadedFile(
                "lesson.mp4", b"video-bytes", content_type="video/mp4",
            ),
        },
        format="multipart",
    )

    assert response.status_code == status.HTTP_201_CREATED
    material = LearningMaterial.objects.get(node__title="Uploaded video")
    assert material.content_file.name.endswith(".mp4")
    assert material.content_url is None


@pytest.mark.django_db
def test_node_content_update_stores_uploaded_file(setup):
    client, org, course, module = setup
    node = Node.objects.create(module=module, title="Video node")
    material = LearningMaterial.objects.create(
        node=node, content_type="Video", content_url="https://example.com/old.mp4",
    )

    response = client.put(
        reverse("node-content-update", kwargs={"org_id": org.id, "node_id": node.id}),
        {
            "content_type": "LearningMaterial",
            "learning_material_content_type": "Video",
            "learning_material_content_file": SimpleUploadedFile(
                "new.mp4", b"new-video-bytes", content_type="video/mp4",
            ),
        },
        format="multipart",
    )

    assert response.status_code == status.HTTP_200_OK, response.data
    material.refresh_from_db()
    assert material.content_file.name.endswith(".mp4")
    assert material.content_url is None
