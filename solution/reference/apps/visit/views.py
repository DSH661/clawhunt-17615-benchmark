# -*- coding: utf-8 -*-
"""Visit views (#17615): legacy v1 contract + R1 check-in + R3 finalize + R2 bill."""
import datetime
import json
from decimal import Decimal

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from apps.audit import audit_service
from apps.billing.models import Charge
from apps.billing.services import bill_summary, registration_fee
from apps.booking.models import Appointment
from apps.core.access import require_role
from apps.core.models import Patient
from apps.labs.models import LabOrder, LabResult

from .models import Visit


def _err(code, field, detail, status):
    body = {"error": {"code": code, "detail": detail}}
    if field is not None:
        body["error"]["field"] = field
    return JsonResponse(body, status=status)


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


def _parse_date(value, field):
    try:
        return datetime.date.fromisoformat(value), None
    except (TypeError, ValueError):
        return None, _err("invalid_parameter", field, "must be YYYY-MM-DD", 400)


def _parse_money(value, field, allow_negative=False):
    if value is None:
        return None, None
    try:
        amount = round(float(value), 2)
    except (TypeError, ValueError):
        return None, _err("invalid_parameter", field, "must be a number", 400)
    if not allow_negative and amount < 0:
        return None, _err("invalid_parameter", field, "must be >= 0", 400)
    return amount, None


def _fmt_dt_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def visit_dict(v):
    return {
        "id": v.id,
        "patient_id": v.patient_id,
        "patient_name": v.patient.name,
        "mrn": v.patient.mrn,
        "visit_date": v.visit_date.isoformat(),
        "department": v.department,
        "doctor": v.doctor,
        "diagnosis_code": v.diagnosis_code,
        "note": v.note,
        "legacy_fee": "%.2f" % v.legacy_fee,
    }


def _check_keys(container, allowed, what):
    unknown = [k for k in container.keys() if k not in allowed]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown %s" % what, 400)
    return None


def visits(request):
    if request.method == "GET":
        return visits_list(request)
    if request.method == "POST":
        return visit_create(request)
    return _err("method_not_allowed", None, "use GET or POST", 405)


def visits_list(request):
    err = _check_keys(request.GET, ("page", "page_size", "patient_id", "year", "order"), "query parameter")
    if err:
        return err
    page, err = _parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
    if err:
        return err
    page_size, err = _parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    if err:
        return err
    order = request.GET.get("order", "desc")
    if order not in ("asc", "desc"):
        return _err("invalid_parameter", "order", "must be asc or desc", 400)
    qs = Visit.objects.select_related("patient").all()
    patient_id, err = _parse_pos_int(request.GET.get("patient_id"), "patient_id", None, 1, 10**12)
    if err:
        return err
    if patient_id is not None:
        qs = qs.filter(patient_id=patient_id)
    year, err = _parse_pos_int(request.GET.get("year"), "year", None, 1, 9999)
    if err:
        return err
    if year is not None:
        qs = qs.filter(visit_date__year=year)
    order_cols = ("visit_date", "id") if order == "asc" else ("-visit_date", "-id")
    total = qs.count()
    rows = list(qs.order_by(*order_cols)[(page - 1) * page_size: page * page_size])
    return JsonResponse({"items": [visit_dict(v) for v in rows], "page": page, "page_size": page_size, "total": total})


def _checkin(request, body):
    """R1: POST /api/visits {appointment_id, diagnosis_code?, note?} — check in a booked appointment."""
    denied = require_role(request, ("reception", "admin"), "check in an appointment")
    if denied:
        return denied
    err = _check_keys(body, ("appointment_id", "diagnosis_code", "note"), "field")
    if err:
        return err
    appointment_id = body.get("appointment_id")
    if not isinstance(appointment_id, int) or isinstance(appointment_id, bool) or appointment_id <= 0:
        return _err("invalid_parameter", "appointment_id", "must be a positive integer", 400)
    diagnosis_code = body.get("diagnosis_code", "")
    if not isinstance(diagnosis_code, str):
        return _err("invalid_parameter", "diagnosis_code", "must be a string", 400)
    note = body.get("note", "")
    if not isinstance(note, str):
        return _err("invalid_parameter", "note", "must be a string", 400)
    with transaction.atomic():
        try:
            appt = Appointment.objects.select_for_update().get(id=appointment_id)
        except Appointment.DoesNotExist:
            return _err("not_found", "appointment_id", "appointment not found", 404)
        if appt.status == Appointment.STATUS_CANCELLED:
            return _err("conflict", "appointment_status", "cancelled appointment cannot be checked in", 409)
        if appt.status == Appointment.STATUS_CHECKED_IN:
            return _err("conflict", "appointment_status", "appointment already checked in", 409)
        v = Visit.objects.create(
            patient_id=appt.patient_id, visit_date=appt.scheduled_date, department=appt.department,
            doctor=appt.doctor, diagnosis_code=diagnosis_code, note=note, legacy_fee=0,
            appointment=appt, status="open",
        )
        appt.status = Appointment.STATUS_CHECKED_IN
        appt.save(update_fields=["status"])
        fee = registration_fee(appt.department)
        Charge.objects.create(visit=v, patient_id=v.patient_id, module="booking",
                              source_id=appt.id, amount=fee)
        audit_service.record("booking", "check_in", "appointment", appt.id, {
            "visit_id": v.id, "patient_id": v.patient_id,
            "scheduled_date": appt.scheduled_date.isoformat(), "registration_fee": "%.2f" % fee,
        }, visit_id=v.id)
    return JsonResponse({"visit": visit_dict(v), "status": "open",
                         "registration_fee": "%.2f" % fee}, status=201)


def visit_create(request):
    try:
        body = request.body and json.loads(request.body.decode("utf-8")) or {}
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return _err("invalid_parameter", None, "body must be a JSON object", 400)
    if "appointment_id" in body:
        return _checkin(request, body)
    err = _check_keys(body, ("patient_id", "visit_date", "department", "doctor", "diagnosis_code", "note", "legacy_fee"), "field")
    if err:
        return err
    patient_id = body.get("patient_id")
    if patient_id is None:
        return _err("invalid_parameter", "patient_id", "required", 400)
    if not isinstance(patient_id, int) or isinstance(patient_id, bool) or patient_id <= 0:
        return _err("invalid_parameter", "patient_id", "must be a positive integer", 400)
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return _err("not_found", "patient_id", "patient not found", 404)
    visit_date, err = _parse_date(body.get("visit_date"), "visit_date")
    if err:
        return err
    department = body.get("department")
    if not isinstance(department, str) or not department.strip():
        return _err("invalid_parameter", "department", "required non-empty string", 400)
    doctor = body.get("doctor")
    if not isinstance(doctor, str) or not doctor.strip():
        return _err("invalid_parameter", "doctor", "required non-empty string", 400)
    diagnosis_code = body.get("diagnosis_code", "")
    if not isinstance(diagnosis_code, str):
        return _err("invalid_parameter", "diagnosis_code", "must be a string", 400)
    note = body.get("note", "")
    if not isinstance(note, str):
        return _err("invalid_parameter", "note", "must be a string", 400)
    legacy_fee, err = _parse_money(body.get("legacy_fee"), "legacy_fee")
    if err:
        return err
    v = Visit.objects.create(
        patient=patient, visit_date=visit_date, department=department.strip(), doctor=doctor.strip(),
        diagnosis_code=diagnosis_code, note=note, legacy_fee=legacy_fee or 0,
    )
    return JsonResponse({"visit": visit_dict(v)}, status=201)


def visit_detail(request, vid):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    err = _check_keys(request.GET, (), "query parameter")
    if err:
        return err
    try:
        v = Visit.objects.select_related("patient").get(id=vid)
    except Visit.DoesNotExist:
        return _err("not_found", "visit_id", "visit not found", 404)
    labs = list(LabResult.objects.filter(visit_id=v.id).order_by("-result_at", "-id"))
    return JsonResponse({
        "visit": visit_dict(v),
        "labs": [_lab_dict(l) for l in labs],
        "lab_count": len(labs),
        "status": v.status,
        "appointment_id": v.appointment_id,
        "closed_at": _fmt_dt_utc(v.closed_at),
    })


def legacy_bill(request, vid):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    try:
        v = Visit.objects.select_related("patient").get(id=vid)
    except Visit.DoesNotExist:
        return _err("not_found", "visit_id", "visit not found", 404)
    return JsonResponse({
        "visit_id": v.id,
        "patient_id": v.patient_id,
        "visit_date": v.visit_date.isoformat(),
        "department": v.department,
        "doctor": v.doctor,
        "legacy_fee": "%.2f" % v.legacy_fee,
        "is_charged": False,
    })


def _empty_body(request):
    if not request.body:
        return None
    try:
        body = json.loads(request.body.decode("utf-8"))
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON or empty", 400)
    if not isinstance(body, dict) or body:
        return _err("invalid_parameter", None, "this action accepts no fields", 400)
    return None


def finalize(request, vid):
    """R3: POST /api/visits/<vid>/finalize — close an open visit once every module is settled."""
    if request.method != "POST":
        return _err("method_not_allowed", None, "use POST", 405)
    denied = require_role(request, ("doctor", "admin"), "finalize a visit")
    if denied:
        return denied
    err = _empty_body(request)
    if err:
        return err
    from apps.rx.models import Prescription
    with transaction.atomic():
        try:
            v = Visit.objects.select_for_update().select_related("patient").get(id=vid)
        except Visit.DoesNotExist:
            return _err("not_found", "visit_id", "visit not found", 404)
        if v.status != "open":
            return _err("conflict", "visit_status", "visit is already closed", 409)
        unfinished = list(Prescription.objects.filter(visit_id=v.id)
                          .exclude(status=Prescription.STATUS_DISPENSED)
                          .order_by("id").values_list("id", "status"))
        if unfinished:
            return _err("conflict", "prescriptions",
                        "unfinished prescriptions: " + ", ".join("%d:%s" % (i, s) for i, s in unfinished), 409)
        pending = list(LabOrder.objects.filter(visit_id=v.id, status=LabOrder.STATUS_ORDERED)
                       .order_by("id").values_list("id", flat=True))
        if pending:
            return _err("conflict", "lab_orders",
                        "pending lab orders: " + ", ".join(str(i) for i in pending), 409)
        v.status = "closed"
        v.closed_at = timezone.now()
        v.save(update_fields=["status", "closed_at"])
        summary = bill_summary(v)
        audit_service.record("visit", "finalize", "visit", v.id, {
            "visit_id": v.id, "charges_total": summary["charges_total"], "total": summary["total"],
        }, visit_id=v.id)
    return JsonResponse({
        "visit_id": v.id,
        "status": "closed",
        "closed_at": _fmt_dt_utc(v.closed_at),
        "legacy_fee": summary["legacy_fee"],
        "charges_total": summary["charges_total"],
        "total": summary["total"],
    })


def bill(request, vid):
    """R2: GET /api/visits/<vid>/bill — server-derived bill (legacy fee + module charges)."""
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    err = _check_keys(request.GET, (), "query parameter")
    if err:
        return err
    try:
        v = Visit.objects.select_related("patient").get(id=vid)
    except Visit.DoesNotExist:
        return _err("not_found", "visit_id", "visit not found", 404)
    return JsonResponse(bill_summary(v))


def _lab_dict(l):
    return {
        "id": l.id,
        "visit_id": l.visit_id,
        "patient_id": l.patient_id,
        "test_code": l.test_code,
        "test_name": l.test_name,
        "value_num": float(l.value_num),
        "unit": l.unit,
        "ref_low": float(l.ref_low) if l.ref_low is not None else None,
        "ref_high": float(l.ref_high) if l.ref_high is not None else None,
        "flag": l.flag,
        "result_at": l.result_at.strftime("%Y-%m-%d %H:%M:%S"),
    }
