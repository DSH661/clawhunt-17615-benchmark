# -*- coding: utf-8 -*-
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.http import JsonResponse

from apps.common import (check_keys, err, fmt_dt, is_pos_int, money, parse_body, parse_empty_body,
                         parse_pos_int, reject_query, require_role, write_audit)
from apps.core.models import Patient

from .models import Appointment

REGISTRATION_FEES = {
    "内科": Decimal("10.00"),
    "儿科": Decimal("10.00"),
    "外科": Decimal("15.00"),
    "妇产科": Decimal("15.00"),
    "骨科": Decimal("15.00"),
    "急诊科": Decimal("20.00"),
}
DEFAULT_REGISTRATION_FEE = Decimal("10.00")
ROLES = ("reception", "admin")
STATUSES = ("booked", "checked_in", "cancelled")


def registration_fee_for(department):
    return REGISTRATION_FEES.get((department or "").strip(), DEFAULT_REGISTRATION_FEE)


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
        "created_at": fmt_dt(a.created_at),
    }


def appointments(request):
    if request.method == "GET":
        return appointments_list(request)
    if request.method == "POST":
        return appointment_create(request)
    return err("method_not_allowed", None, "use GET or POST", 405)


def appointments_list(request):
    allowed = ("page", "page_size", "patient_id", "status")
    e = reject_query(request, allowed)
    if e:
        return e
    page, e = parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
    if e:
        return e
    page_size, e = parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    if e:
        return e
    qs = Appointment.objects.select_related("patient").all()
    patient_id, e = parse_pos_int(request.GET.get("patient_id"), "patient_id", None, 1, 10**12)
    if e:
        return e
    if patient_id is not None:
        qs = qs.filter(patient_id=patient_id)
    status = request.GET.get("status")
    if status is not None:
        if status not in STATUSES:
            return err("invalid_parameter", "status", "must be booked, checked_in or cancelled", 400)
        qs = qs.filter(status=status)
    total = qs.count()
    rows = list(qs.order_by("-scheduled_date", "-id")[(page - 1) * page_size: page * page_size])
    return JsonResponse({"items": [appointment_dict(a) for a in rows], "page": page,
                         "page_size": page_size, "total": total})


def appointment_create(request):
    e = require_role(request, ROLES)
    if e:
        return e
    body, e = parse_body(request)
    if e:
        return e
    e = check_keys(body, ("patient_id", "scheduled_date", "department", "doctor", "note"))
    if e:
        return e
    patient_id = body.get("patient_id")
    if not is_pos_int(patient_id):
        return err("invalid_parameter", "patient_id", "must be a positive integer", 400)
    try:
        patient = Patient.objects.get(id=patient_id)
    except Patient.DoesNotExist:
        return err("not_found", "patient_id", "patient not found", 404)
    raw_date = body.get("scheduled_date")
    try:
        if not isinstance(raw_date, str):
            raise ValueError
        scheduled_date = datetime.date.fromisoformat(raw_date)
    except (TypeError, ValueError):
        return err("invalid_parameter", "scheduled_date", "must be YYYY-MM-DD", 400)
    department = body.get("department")
    if not isinstance(department, str) or not department.strip():
        return err("invalid_parameter", "department", "required non-empty string", 400)
    doctor = body.get("doctor")
    if not isinstance(doctor, str) or not doctor.strip():
        return err("invalid_parameter", "doctor", "required non-empty string", 400)
    note = body.get("note", "")
    if not isinstance(note, str):
        return err("invalid_parameter", "note", "must be a string", 400)
    department = department.strip()
    doctor = doctor.strip()
    with transaction.atomic():
        a = Appointment.objects.create(patient=patient, scheduled_date=scheduled_date,
                                       department=department, doctor=doctor, status="booked", note=note)
        write_audit("booking", "create", "appointment", a.id, visit_id=None,
                    details={"patient_id": patient.id, "scheduled_date": scheduled_date.isoformat(),
                             "department": department, "doctor": doctor})
    return JsonResponse({"appointment": appointment_dict(a)}, status=201)


def appointment_detail(request, aid):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request)
    if e:
        return e
    try:
        a = Appointment.objects.select_related("patient").get(id=aid)
    except Appointment.DoesNotExist:
        return err("not_found", "appointment_id", "appointment not found", 404)
    return JsonResponse({"appointment": appointment_dict(a)})


def appointment_cancel(request, aid):
    if request.method != "POST":
        return err("method_not_allowed", None, "use POST", 405)
    e = require_role(request, ROLES)
    if e:
        return e
    e = parse_empty_body(request)
    if e:
        return e
    with transaction.atomic():
        try:
            a = Appointment.objects.select_for_update().select_related("patient").get(id=aid)
        except Appointment.DoesNotExist:
            return err("not_found", "appointment_id", "appointment not found", 404)
        if a.status != "booked":
            return err("conflict", "status",
                       "only booked appointments can be cancelled (current: %s)" % a.status, 409)
        a.status = "cancelled"
        a.save(update_fields=["status"])
        write_audit("booking", "cancel", "appointment", a.id, visit_id=None,
                    details={"patient_id": a.patient_id})
    return JsonResponse({"appointment": appointment_dict(a)})


def check_in(request, body):
    """POST /api/visits with appointment_id: check in an appointment -> Visit + booking Charge."""
    from apps.billing.models import Charge
    from apps.visit.models import Visit
    from apps.visit.views import visit_dict

    e = require_role(request, ROLES)
    if e:
        return e
    e = check_keys(body, ("appointment_id", "diagnosis_code", "note"))
    if e:
        return e
    appointment_id = body.get("appointment_id")
    if not is_pos_int(appointment_id):
        return err("invalid_parameter", "appointment_id", "must be a positive integer", 400)
    diagnosis_code = body.get("diagnosis_code", "")
    if not isinstance(diagnosis_code, str):
        return err("invalid_parameter", "diagnosis_code", "must be a string", 400)
    note = body.get("note", "")
    if not isinstance(note, str):
        return err("invalid_parameter", "note", "must be a string", 400)
    try:
        with transaction.atomic():
            try:
                appt = Appointment.objects.select_for_update().select_related("patient").get(id=appointment_id)
            except Appointment.DoesNotExist:
                return err("not_found", "appointment_id", "appointment not found", 404)
            if appt.status != "booked":
                return err("conflict", "status",
                           "appointment is %s and cannot be checked in" % appt.status, 409)
            fee = registration_fee_for(appt.department)
            visit = Visit.objects.create(
                patient=appt.patient, visit_date=appt.scheduled_date, department=appt.department,
                doctor=appt.doctor, diagnosis_code=diagnosis_code, note=note, legacy_fee=0,
                appointment=appt, status="open",
            )
            appt.status = "checked_in"
            appt.save(update_fields=["status"])
            Charge.objects.create(visit=visit, patient_id=visit.patient_id, module="booking",
                                  source_id=appt.id, amount=fee)
            write_audit("booking", "check_in", "appointment", appt.id, visit_id=visit.id,
                        details={"visit_id": visit.id, "registration_fee": money(fee)})
    except IntegrityError:
        return err("conflict", None, "appointment was already checked in", 409)
    return JsonResponse({"visit": visit_dict(visit), "status": "open",
                         "registration_fee": money(fee)}, status=201)
