# -*- coding: utf-8 -*-
import datetime

from django.db.models import Prefetch
from django.http import JsonResponse

from apps.core.models import Patient
from apps.common import fmt_dt
from apps.labs.models import LabResult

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


def visit_create(request):
    try:
        body = request.body and __import__("json").loads(request.body.decode("utf-8")) or {}
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return _err("invalid_parameter", None, "body must be a JSON object", 400)
    if "appointment_id" in body:
        from apps.booking.views import check_in
        return check_in(request, body)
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
        "closed_at": fmt_dt(v.closed_at),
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
