# -*- coding: utf-8 -*-
import json

from django.http import JsonResponse
from django.urls import path

from apps.core import views as core_views
from apps.labs import views as labs_views
from apps.visit import views as visit_views
from apps.booking import views as booking_views
from apps.rx import views as rx_views
from apps.audit import views as audit_views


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
    path("api/visits/<int:vid>/finalize", visit_views.finalize),
    path("api/visits/<int:vid>/bill", visit_views.bill),
    path("api/visits/<int:vid>/prescriptions", rx_views.prescriptions),
    path("api/visits/<int:vid>/lab_orders", labs_views.lab_orders),
    path("api/labs", labs_views.labs),
    path("api/labs/<int:lid>", labs_views.lab_detail),
    path("api/lab_tests", labs_views.lab_test_catalog),
    path("api/lab_orders/<int:oid>", labs_views.lab_order_detail),
    path("api/lab_orders/<int:oid>/results", labs_views.lab_order_results),
    path("api/lab_orders/<int:oid>/cancel", labs_views.lab_order_cancel),
    path("api/appointments", booking_views.appointments),
    path("api/appointments/<int:aid>", booking_views.appointment_detail),
    path("api/appointments/<int:aid>/cancel", booking_views.appointment_cancel),
    path("api/drugs", rx_views.drugs),
    path("api/drugs/<int:did>", rx_views.drug_detail),
    path("api/prescriptions/<int:pid>", rx_views.prescription_detail),
    path("api/prescriptions/<int:pid>/sign", rx_views.prescription_sign),
    path("api/prescriptions/<int:pid>/dispense", rx_views.prescription_dispense),
    path("api/audit", audit_views.audit_logs),
]

handler404 = "emr_site.urls.not_found"
handler500 = lambda request: JsonResponse({"error": {"code": "server_error", "detail": "internal error"}}, status=500)
