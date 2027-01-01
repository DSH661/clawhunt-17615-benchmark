# -*- coding: utf-8 -*-
import json

from django.http import JsonResponse
from django.urls import path

from apps.core import views as core_views
from apps.labs import views as labs_views
from apps.visit import views as visit_views


def healthz(request):
    if request.method != "GET":
        return JsonResponse({"error": {"code": "method_not_allowed", "detail": "use GET"}}, status=405)
    return JsonResponse({"status": "ok"})


def not_found(request, exception=None):
    return JsonResponse({"error": {"code": "not_found", "detail": "route not found"}}, status=404)


def method_not_allowed(request, exception=None):
    return JsonResponse({"error": {"code": "method_not_allowed", "detail": "method not allowed"}}, status=405)


urlpatterns = [
    path("healthz", healthz),
    path("api/patients", core_views.patients),
    path("api/patients/<int:pid>", core_views.patient_detail),
    path("api/visits", visit_views.visits),
    path("api/visits/<int:vid>", visit_views.visit_detail),
    path("api/visits/<int:vid>/legacy_bill", visit_views.legacy_bill),
    path("api/labs", labs_views.labs),
    path("api/labs/<int:lid>", labs_views.lab_detail),
]

handler404 = "emr_site.urls.not_found"
handler500 = lambda request: JsonResponse({"error": {"code": "server_error", "detail": "internal error"}}, status=500)
