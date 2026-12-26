# SPDX-FileCopyrightText: 2026 Pace Wisdom Solutions Pvt. Ltd.
# SPDX-License-Identifier: Apache-2.0

"""
URL configuration for lms_core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings               
from django.conf.urls.static import static
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

API_ORG_PREFIX = "lms/api/organizations/"

urlpatterns = [
    path("admin/", admin.site.urls),
    # ── API ───────────────────────────────────────────────────────────────────
    # All LMS API endpoints are namespaced under /lms/api/ so they can be
    # reverse-proxied alongside CRM (/crm/api/) and the portal (/).
    path("lms/api/", include([
        path("", include("accounts.urls")),
        path("", include("rbac.urls")),
        path("organizations/", include("organizations.urls")),
        path("admin/", include("organizations.platform_urls")),
        path("organizations/", include("analytics.urls")),
        path("", include("curriculum.urls")),
        path("", include("gamification.urls")),
        path("schema/", SpectacularAPIView.as_view(), name="schema"),
        path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
        path("redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    ])),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)