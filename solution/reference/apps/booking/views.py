# -*- coding: utf-8 -*-
"""R1 booking module views (#17615).

Appointment state machine: booked -> checked_in (via POST /api/visits
{appointment_id}) or booked -> cancelled; cancelled/checked_in are terminal."""
import datetime
import json

from django.db import transaction
from django.http import JsonResponse

from apps.audit import audit_service
from apps.core.access import require_role
from apps.core.models import Patient

from .models import Appointment


def _err(code, field, detail, status):
    body = {"error": {"code": code, "detail": detail}}
    if field is not None:
        body["error"]["field"] = field
    return JsonResponse(body, status=status)


def _parse_date(value, field):
    try:
        return datetime.date.fromisoformat(value), None
    except (TypeError, ValueError):
        return None, _err("invalid_parameter", field, "must be YYYY-MM-DD", 400)


def _parse_pos_int(value, field, default, lo, hi):
    if value is None or value == "":
        return default, None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None, _err("invalid_parameter", field, "must be an integer", 400)
    if n < lo or n > hi:
        return None, _err("invalid_parameter", field, "out of range [%d, %d]" % (lo, hi), 400)
    return n, None


def appointment_dict(a):
    return {
        "id": a.id,
        "patient_id": a.patient_id,
        "patient_name": a.patient.name,
        "mrn": a.patient.mrn,
        "scheduled_date": a.scheduled_date.isoformat(),
        "department": a.department,
        "doctor": a.doctor,
        "status": a.status,
        "note": a.note,
    }


def appointments(request):
    if request.method == "GET":
        page, err = _parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
        if err:
            return err
        page_size, err = _parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
        if err:
            return err
        unknown = [k for k in request.GET.keys() if k not in ("page", "page_size", "patient_id", "status")]
        if unknown:
            return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
        qs = Appointment.objects.select_related("patient").all()
        patient_id, err = _parse_pos_int(request.GET.get("patient_id"), "patient_id", None, 1, 10**12)
        if err:
            return err
        if patient_id is not None:
            qs = qs.filter(patient_id=patient_id)
        status = request.GET.get("status")
        if status is not None:
            if status not in Appointment.STATUSES:
                return _err("invalid_parameter", "status", "must be booked, checked_in or cancelled", 400)
            qs = qs.filter(status=status)
        total = qs.count()
        rows = list(qs.order_by("-scheduled_date", "-id")[(page - 1) * page_size: page * page_size])
        return JsonResponse({"items": [appointment_dict(a) for a in rows], "page": page, "page_size": page_size, "total": total})
    if request.method == "POST":
        return appointment_create(request)
    return _err("method_not_allowed", None, "use GET or POST", 405)


def appointment_create(request):
    denied = require_role(request, ("reception", "admin"), "create an appointment")
    if denied:
        return denied
    try:
        body = json.loads(request.body.decode("utf-8")) if request.body else None
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return _err("invalid_parameter", None, "body must be a JSON object", 400)
    unknown = [k for k in body.keys() if k not in ("patient_id", "scheduled_date", "department", "doctor", "note")]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown field", 400)
    patient_id = body.get("patient_id")
    if not isinstance(patient_id, int) or isinstance(patient_id, bool) or patient_id <= 0:
        return _err("invalid_parameter", "patient_id", "must be a positive integer", 400)
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return _err("not_found", "patient_id", "patient not found", 404)
    scheduled_date, err = _parse_date(body.get("scheduled_date"), "scheduled_date")
    if err:
        return err
    department = body.get("department")
    if not isinstance(department, str) or not department.strip():
        return _err("invalid_parameter", "department", "required non-empty string", 400)
    doctor = body.get("doctor")
    if not isinstance(doctor, str) or not doctor.strip():
        return _err("invalid_parameter", "doctor", "required non-empty string", 400)
    note = body.get("note", "")
    if not isinstance(note, str):
        return _err("invalid_parameter", "note", "must be a string", 400)
    with transaction.atomic():
        a = Appointment.objects.create(
            patient=patient, scheduled_date=scheduled_date, department=department.strip(),
            doctor=doctor.strip(), status=Appointment.STATUS_BOOKED, note=note,
        )
        audit_service.record("booking", "create", "appointment", a.id, {
            "patient_id": a.patient_id, "scheduled_date": a.scheduled_date.isoformat(),
            "department": a.department,
        })
    return JsonResponse({"appointment": appointment_dict(a)}, status=201)


def appointment_detail(request, aid):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    try:
        a = Appointment.objects.select_related("patient").get(id=aid)
    except Appointment.DoesNotExist:
        return _err("not_found", "appointment_id", "appointment not found", 404)
    return JsonResponse({"appointment": appointment_dict(a)})


def appointment_cancel(request, aid):
    if request.method != "POST":
        return _err("method_not_allowed", None, "use POST", 405)
    denied = require_role(request, ("reception", "admin"), "cancel an appointment")
    if denied:
        return denied
    try:
        with transaction.atomic():
            try:
                a = Appointment.objects.select_for_update().select_related("patient").get(id=aid)
            except Appointment.DoesNotExist:
                return _err("not_found", "appointment_id", "appointment not found", 404)
            if a.status == Appointment.STATUS_CANCELLED:
                return _err("conflict", "status", "appointment already cancelled", 409)
            if a.status == Appointment.STATUS_CHECKED_IN:
                return _err("conflict", "status", "checked-in appointments cannot be cancelled", 409)
            a.status = Appointment.STATUS_CANCELLED
            a.save(update_fields=["status"])
            audit_service.record("booking", "cancel", "appointment", a.id, {
                "patient_id": a.patient_id, "scheduled_date": a.scheduled_date.isoformat(),
            })
    except Exception:
        raise
    return JsonResponse({"appointment": appointment_dict(a)})
