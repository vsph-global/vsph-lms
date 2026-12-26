# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import User


@pytest.mark.django_db
@pytest.mark.parametrize("soft_delete", [True, False], ids=["soft-deleted", "missing"])
def test_refresh_rejects_deleted_account(soft_delete):
    user = User.objects.create_user(email="refresh-deleted@lms.com")
    refresh = RefreshToken.for_user(user)
    if soft_delete:
        user.delete()
        assert User.all_objects.filter(pk=user.pk).exists()
    else:
        User.all_objects.filter(pk=user.pk).delete()
        assert not User.all_objects.filter(pk=user.pk).exists()
    assert not User.objects.filter(pk=user.pk).exists()

    response = APIClient().post(
        reverse("token_refresh"), {"refresh": str(refresh)}, format="json"
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.data["code"] == "token_not_valid"
    assert "access" not in response.data
    assert "refresh" not in response.data


@pytest.mark.django_db
def test_refresh_keeps_rotation_and_blacklist():
    user = User.objects.create_user(email="refresh-current@lms.com")
    original = RefreshToken.for_user(user)
    original["organizations"] = [{"org_id": 17, "roles": ["student"]}]
    original_jti = original[api_settings.JTI_CLAIM]
    client = APIClient()
    url = reverse("token_refresh")

    response = client.post(url, {"refresh": str(original)}, format="json")

    assert response.status_code == status.HTTP_200_OK
    rotated = RefreshToken(response.data["refresh"])
    access = AccessToken(response.data["access"])
    assert rotated[api_settings.JTI_CLAIM] != original_jti
    for token in (rotated, access):
        assert token[api_settings.USER_ID_CLAIM] == str(user.pk)
        assert token["organizations"] == original["organizations"]
    assert rotated["exp"] - rotated["iat"] == api_settings.REFRESH_TOKEN_LIFETIME.total_seconds()
    assert access["exp"] - rotated["iat"] == api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()
    assert BlacklistedToken.objects.filter(token__jti=original_jti).exists()
    assert OutstandingToken.objects.filter(jti=rotated[api_settings.JTI_CLAIM], user=user).exists()

    replay = client.post(url, {"refresh": str(original)}, format="json")
    assert replay.status_code == status.HTTP_401_UNAUTHORIZED
    assert replay.data["code"] == "token_not_valid"


@pytest.mark.django_db
def test_refresh_keeps_inactive_account_rejection():
    user = User.objects.create_user(email="refresh-inactive@lms.com")
    refresh = RefreshToken.for_user(user)
    User.objects.filter(pk=user.pk).update(is_active=False)

    response = APIClient().post(
        reverse("token_refresh"), {"refresh": str(refresh)}, format="json"
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert "access" not in response.data
    assert "refresh" not in response.data
