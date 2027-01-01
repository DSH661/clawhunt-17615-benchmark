# -*- coding: utf-8 -*-
import datetime
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone

from apps.audit import audit_service
from apps.billing.models import Charge
from apps.core.access import require_role
from apps.core.models import Patient
from apps.visit.models import Visit

from .models import LabOrder, LabResult, TestCatalog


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


def _fmt_dt_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(value, field):
    try:
        dt = datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None, _err("invalid_parameter", field, "must be ISO datetime YYYY-MM-DD HH:MM:SS", 400)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc), None


def lab_dict(l):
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
        "result_at": _fmt_dt_utc(l.result_at),
    }


def labs(request):
    if request.method == "GET":
        return labs_list(request)
    if request.method == "POST":
        return lab_create(request)
    return _err("method_not_allowed", None, "use GET or POST", 405)


def labs_list(request):
    allowed = ("page", "page_size", "test_code", "flag", "visit_id", "year")
    unknown = [k for k in request.GET.keys() if k not in allowed]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
    page, err = _parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
    if err:
        return err
    page_size, err = _parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    if err:
        return err
    qs = LabResult.objects.all()
    test_code = request.GET.get("test_code")
    if test_code is not None:
        if not test_code:
            return _err("invalid_parameter", "test_code", "must not be empty", 400)
        qs = qs.filter(test_code=test_code)
    flag = request.GET.get("flag")
    if flag is not None:
        if flag not in ("N", "H", "L"):
            return _err("invalid_parameter", "flag", "must be N, H or L", 400)
        qs = qs.filter(flag=flag)
    visit_id, err = _parse_pos_int(request.GET.get("visit_id"), "visit_id", None, 1, 10**12)
    if err:
        return err
    if visit_id is not None:
        qs = qs.filter(visit_id=visit_id)
    year, err = _parse_pos_int(request.GET.get("year"), "year", None, 1, 9999)
    if err:
        return err
    if year is not None:
        qs = qs.filter(result_at__year=year)
    total = qs.count()
    rows = list(qs.order_by("-result_at", "-id")[(page - 1) * page_size: page * page_size])
    return JsonResponse({"items": [lab_dict(l) for l in rows], "page": page, "page_size": page_size, "total": total})


def lab_create(request):
    try:
        body = json.loads(request.body.decode("utf-8")) if request.body else None
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return _err("invalid_parameter", None, "body must be a JSON object", 400)
    allowed = ("visit_id", "test_code", "test_name", "value_num", "unit", "ref_low", "ref_high", "result_at")
    unknown = [k for k in body.keys() if k not in allowed]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown field", 400)
    visit_id = body.get("visit_id")
    if not isinstance(visit_id, int) or isinstance(visit_id, bool) or visit_id <= 0:
        return _err("invalid_parameter", "visit_id", "must be a positive integer", 400)
    try:
        visit = Visit.objects.select_related("patient").get(id=visit_id)
    except Visit.DoesNotExist:
        return _err("not_found", "visit_id", "visit not found", 404)
    test_code = body.get("test_code")
    if not isinstance(test_code, str) or not test_code.strip():
        return _err("invalid_parameter", "test_code", "required non-empty string", 400)
    test_name = body.get("test_name")
    if not isinstance(test_name, str) or not test_name.strip():
        return _err("invalid_parameter", "test_name", "required non-empty string", 400)
    try:
        value_num = float(body.get("value_num"))
    except (TypeError, ValueError):
        return _err("invalid_parameter", "value_num", "must be a number", 400)
    unit = body.get("unit", "")
    if not isinstance(unit, str):
        return _err("invalid_parameter", "unit", "must be a string", 400)
    ref_low = body.get("ref_low")
    ref_high = body.get("ref_high")
    for fname, v in (("ref_low", ref_low), ("ref_high", ref_high)):
        if v is not None:
            try:
                float(v)
            except (TypeError, ValueError):
                return _err("invalid_parameter", fname, "must be a number or null", 400)
    flag = "N"
    if ref_low is not None and ref_high is None:
        return _err("invalid_parameter", "ref_high", "must be provided when ref_low is set", 400)
    if ref_low is None and ref_high is not None:
        return _err("invalid_parameter", "ref_low", "must be provided when ref_high is set", 400)
    if ref_low is not None and ref_high is not None:
        lo, hi = float(ref_low), float(ref_high)
        if lo > hi:
            return _err("invalid_parameter", "ref_low", "ref_low must be <= ref_high", 400)
        if value_num < lo:
            flag = "L"
        elif value_num > hi:
            flag = "H"
        else:
            flag = "N"
    result_at, err = _parse_dt(body.get("result_at") or timezone.now().strftime("%Y-%m-%d %H:%M:%S"), "result_at")
    if err:
        return err
    lab = LabResult.objects.create(
        visit=visit, patient_id=visit.patient_id, test_code=test_code.strip(), test_name=test_name.strip(),
        value_num=value_num, unit=unit, ref_low=ref_low, ref_high=ref_high, flag=flag, result_at=result_at,
    )
    return JsonResponse({"lab": lab_dict(lab)}, status=201)


def lab_detail(request, lid):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    try:
        l = LabResult.objects.get(id=lid)
    except LabResult.DoesNotExist:
        return _err("not_found", "lab_id", "lab result not found", 404)
    return JsonResponse({"lab": lab_dict(l)})


# ============================== R3: lab catalog & orders ==============================

def _fmt(v):
    return "%.2f" % v


def _parse_json_object(request):
    try:
        body = json.loads(request.body.decode("utf-8")) if request.body else None
    except Exception:
        return None, _err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return None, _err("invalid_parameter", None, "body must be a JSON object", 400)
    return body, None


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


def catalog_dict(t):
    return {
        "code": t.code,
        "name": t.name,
        "unit_price": _fmt(t.unit_price),
        "ref_low": float(t.ref_low),
        "ref_high": float(t.ref_high),
        "unit": t.unit,
    }


def order_dict(o):
    return {
        "id": o.id,
        "visit_id": o.visit_id,
        "patient_id": o.patient_id,
        "test_code": o.test_code,
        "test_name": o.test_name,
        "unit": o.unit,
        "ref_low": float(o.ref_low),
        "ref_high": float(o.ref_high),
        "unit_price": _fmt(o.unit_price),
        "status": o.status,
        "ordered_at": _fmt_dt_utc(o.ordered_at),
        "resulted_at": _fmt_dt_utc(o.resulted_at),
        "cancelled_at": _fmt_dt_utc(o.cancelled_at),
    }


def _flag_for(value, ref_low, ref_high):
    if value < Decimal(str(ref_low)):
        return "L"
    if value > Decimal(str(ref_high)):
        return "H"
    return "N"


def lab_test_catalog(request):
    """GET /api/lab_tests — server-side lab test catalog (price + reference range)."""
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    unknown = [k for k in request.GET.keys() if k not in ("page", "page_size")]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
    qs = TestCatalog.objects.all().order_by("code")
    items = [catalog_dict(t) for t in qs]
    return JsonResponse({"items": items, "page": 1, "page_size": max(len(items), 1), "total": len(items)})


def lab_orders(request, vid):
    """GET list / POST create lab orders for a visit (POST body: {"test_code": ...} only)."""
    if request.method == "GET":
        unknown = [k for k in request.GET.keys() if k not in ("status",)]
        if unknown:
            return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
        if not Visit.objects.filter(id=vid).exists():
            return _err("not_found", "visit_id", "visit not found", 404)
        qs = LabOrder.objects.filter(visit_id=vid).order_by("id")
        status = request.GET.get("status")
        if status is not None:
            if status not in LabOrder.STATUSES:
                return _err("invalid_parameter", "status", "must be ordered, resulted or cancelled", 400)
            qs = qs.filter(status=status)
        rows = list(qs)
        return JsonResponse({"items": [order_dict(o) for o in rows], "total": len(rows), "visit_id": vid})
    if request.method != "POST":
        return _err("method_not_allowed", None, "use GET or POST", 405)
    denied = require_role(request, ("doctor", "admin"), "order a lab test")
    if denied:
        return denied
    body, err = _parse_json_object(request)
    if err:
        return err
    unknown = [k for k in body.keys() if k != "test_code"]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown field", 400)
    test_code = body.get("test_code")
    if not isinstance(test_code, str) or not test_code.strip():
        return _err("invalid_parameter", "test_code", "required non-empty string", 400)
    test_code = test_code.strip()
    try:
        test = TestCatalog.objects.get(code=test_code)
    except TestCatalog.DoesNotExist:
        return _err("not_found", "test_code", "unknown test_code %s" % test_code, 404)
    try:
        with transaction.atomic():
            try:
                visit = Visit.objects.select_for_update().get(id=vid)
            except Visit.DoesNotExist:
                return _err("not_found", "visit_id", "visit not found", 404)
            if visit.status != "open":
                return _err("conflict", "visit_status", "visit is closed; cannot order labs", 409)
            if LabOrder.objects.filter(visit=visit, test_code=test_code, status=LabOrder.STATUS_ORDERED).exists():
                return _err("conflict", "test_code", "a pending order for %s already exists" % test_code, 409)
            o = LabOrder.objects.create(
                visit=visit, patient_id=visit.patient_id, test_code=test.code, test_name=test.name,
                unit_price=test.unit_price, unit=test.unit, ref_low=test.ref_low, ref_high=test.ref_high,
                status=LabOrder.STATUS_ORDERED,
            )
            audit_service.record("labs", "order", "lab_order", o.id, {
                "visit_id": visit.id, "test_code": o.test_code, "unit_price": _fmt(o.unit_price),
            }, visit_id=visit.id)
    except IntegrityError:
        return _err("conflict", "test_code", "a pending order for %s already exists" % test_code, 409)
    return JsonResponse({"lab_order": order_dict(o)}, status=201)


def lab_order_detail(request, oid):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    try:
        o = LabOrder.objects.get(id=oid)
    except LabOrder.DoesNotExist:
        return _err("not_found", "lab_order_id", "lab order not found", 404)
    res = LabResult.objects.filter(order_id=o.id).first()
    return JsonResponse({"lab_order": order_dict(o), "result": lab_dict(res) if res else None})


def lab_order_results(request, oid):
    """POST /api/lab_orders/<oid>/results — enter a result for an ordered test.

    Body: {"value_num": number} only.  Flag is derived from the catalog range and
    the billing charge is derived from the order's catalog price snapshot."""
    if request.method != "POST":
        return _err("method_not_allowed", None, "use POST", 405)
    denied = require_role(request, ("lab", "admin"), "enter a lab result")
    if denied:
        return denied
    body, err = _parse_json_object(request)
    if err:
        return err
    unknown = [k for k in body.keys() if k != "value_num"]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown field", 400)
    raw = body.get("value_num")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return _err("invalid_parameter", "value_num", "must be a finite number", 400)
    try:
        value = Decimal(str(raw))
        if not value.is_finite():
            raise InvalidOperation
        value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return _err("invalid_parameter", "value_num", "must be a finite number", 400)
    order = LabOrder.objects.filter(id=oid).first()
    if order is None:
        return _err("not_found", "lab_order_id", "lab order not found", 404)
    with transaction.atomic():
        visit = Visit.objects.select_for_update().get(id=order.visit_id)
        if visit.status != "open":
            return _err("conflict", "visit_status", "visit is closed; cannot enter results", 409)
        order = LabOrder.objects.select_for_update().get(id=oid)
        if order.status != LabOrder.STATUS_ORDERED:
            return _err("conflict", "status", "lab order is %s" % order.status, 409)
        flag = _flag_for(value, order.ref_low, order.ref_high)
        now = timezone.now()
        lab = LabResult.objects.create(
            visit_id=order.visit_id, patient_id=order.patient_id, test_code=order.test_code,
            test_name=order.test_name, value_num=value, unit=order.unit, ref_low=order.ref_low,
            ref_high=order.ref_high, flag=flag, result_at=now, order=order,
        )
        order.status = LabOrder.STATUS_RESULTED
        order.resulted_at = now
        order.save(update_fields=["status", "resulted_at"])
        Charge.objects.create(visit_id=order.visit_id, patient_id=order.patient_id, module="labs",
                              source_id=order.id, amount=order.unit_price)
        audit_service.record("labs", "result", "lab_order", order.id, {
            "visit_id": order.visit_id, "test_code": order.test_code, "value_num": str(value),
            "flag": flag, "amount": _fmt(order.unit_price),
        }, visit_id=order.visit_id)
    return JsonResponse({"lab_order": order_dict(order), "lab": lab_dict(lab)}, status=201)


def lab_order_cancel(request, oid):
    if request.method != "POST":
        return _err("method_not_allowed", None, "use POST", 405)
    denied = require_role(request, ("doctor", "admin"), "cancel a lab order")
    if denied:
        return denied
    err = _empty_body(request)
    if err:
        return err
    order = LabOrder.objects.filter(id=oid).first()
    if order is None:
        return _err("not_found", "lab_order_id", "lab order not found", 404)
    with transaction.atomic():
        visit = Visit.objects.select_for_update().get(id=order.visit_id)
        if visit.status != "open":
            return _err("conflict", "visit_status", "visit is closed; cannot cancel orders", 409)
        order = LabOrder.objects.select_for_update().get(id=oid)
        if order.status != LabOrder.STATUS_ORDERED:
            return _err("conflict", "status", "lab order is %s" % order.status, 409)
        order.status = LabOrder.STATUS_CANCELLED
        order.cancelled_at = timezone.now()
        order.save(update_fields=["status", "cancelled_at"])
        audit_service.record("labs", "cancel", "lab_order", order.id, {
            "visit_id": order.visit_id, "test_code": order.test_code,
        }, visit_id=order.visit_id)
    return JsonResponse({"lab_order": order_dict(order)})
