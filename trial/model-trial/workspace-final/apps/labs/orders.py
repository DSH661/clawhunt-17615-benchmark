# -*- coding: utf-8 -*-
"""R3: test catalogue, lab orders, results linkage and cancellation."""
import math
from decimal import Decimal, ROUND_HALF_UP

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone

from apps.billing.models import Charge
from apps.common import (check_keys, err, fmt_dt, is_pos_int, money, parse_body, parse_empty_body,
                         reject_query, require_role, write_audit)
from apps.visit.models import Visit

from .models import LabOrder, LabResult, TestCatalog
from .views import lab_dict

ROLES_DOCTOR = ("doctor", "admin")
ROLES_LAB = ("lab", "admin")
ORDER_STATUSES = ("ordered", "resulted", "cancelled")


def test_dict(t):
    return {
        "id": t.id,
        "code": t.code,
        "name": t.name,
        "unit_price": money(t.unit_price),
        "ref_low": float(t.ref_low) if t.ref_low is not None else None,
        "ref_high": float(t.ref_high) if t.ref_high is not None else None,
        "unit": t.unit,
    }


def order_dict(o):
    return {
        "id": o.id,
        "visit_id": o.visit_id,
        "patient_id": o.patient_id,
        "test_code": o.test_code,
        "test_name": o.test_name,
        "unit_price": money(o.unit_price),
        "unit": o.unit,
        "ref_low": float(o.ref_low) if o.ref_low is not None else None,
        "ref_high": float(o.ref_high) if o.ref_high is not None else None,
        "status": o.status,
        "ordered_at": fmt_dt(o.ordered_at),
        "resulted_at": fmt_dt(o.resulted_at),
        "cancelled_at": fmt_dt(o.cancelled_at),
    }


def lab_tests(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request)
    if e:
        return e
    rows = list(TestCatalog.objects.all().order_by("id"))
    return JsonResponse({"items": [test_dict(t) for t in rows], "total": len(rows)})


def lab_orders_collection(request, vid):
    if request.method == "GET":
        e = reject_query(request, ("status",))
        if e:
            return e
        if not Visit.objects.filter(id=vid).exists():
            return err("not_found", "visit_id", "visit not found", 404)
        qs = LabOrder.objects.filter(visit_id=vid)
        status = request.GET.get("status")
        if status is not None:
            if status not in ORDER_STATUSES:
                return err("invalid_parameter", "status", "must be ordered, resulted or cancelled", 400)
            qs = qs.filter(status=status)
        rows = list(qs.order_by("id"))
        return JsonResponse({"items": [order_dict(o) for o in rows], "total": len(rows), "visit_id": vid})
    if request.method == "POST":
        return lab_order_create(request, vid)
    return err("method_not_allowed", None, "use GET or POST", 405)


def lab_order_create(request, vid):
    e = require_role(request, ROLES_DOCTOR)
    if e:
        return e
    body, e = parse_body(request)
    if e:
        return e
    e = check_keys(body, ("test_code",))
    if e:
        return e
    test_code = body.get("test_code")
    if not isinstance(test_code, str) or not test_code.strip():
        return err("invalid_parameter", "test_code", "required non-empty string", 400)
    test_code = test_code.strip()
    try:
        with transaction.atomic():
            try:
                visit = Visit.objects.select_for_update().get(id=vid)
            except Visit.DoesNotExist:
                return err("not_found", "visit_id", "visit not found", 404)
            if visit.status != "open":
                return err("conflict", "visit_id", "visit is %s; cannot order labs" % visit.status, 409)
            test = TestCatalog.objects.filter(code=test_code).first()
            if test is None:
                return err("not_found", "test_code", "unknown test_code %s" % test_code, 404)
            if LabOrder.objects.filter(visit=visit, test_code=test_code, status="ordered").exists():
                return err("conflict", "test_code",
                           "an ordered lab order for %s already exists on this visit" % test_code, 409)
            order = LabOrder.objects.create(
                visit=visit, patient_id=visit.patient_id, test_code=test.code, test_name=test.name,
                unit_price=test.unit_price, unit=test.unit, ref_low=test.ref_low, ref_high=test.ref_high,
                status="ordered", ordered_at=timezone.now(),
            )
            write_audit("labs", "order", "lab_order", order.id, visit_id=visit.id,
                        details={"test_code": test_code, "unit_price": money(test.unit_price)})
    except IntegrityError:
        return err("conflict", "test_code",
                   "an ordered lab order for %s already exists on this visit" % test_code, 409)
    return JsonResponse({"lab_order": order_dict(order)}, status=201)


def lab_order_detail(request, oid):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request)
    if e:
        return e
    try:
        o = LabOrder.objects.get(id=oid)
    except LabOrder.DoesNotExist:
        return err("not_found", "lab_order_id", "lab order not found", 404)
    res = LabResult.objects.filter(order_id=o.id).first()
    return JsonResponse({"lab_order": order_dict(o), "result": lab_dict(res) if res else None})


def lab_order_results(request, oid):
    if request.method != "POST":
        return err("method_not_allowed", None, "use POST", 405)
    e = require_role(request, ROLES_LAB)
    if e:
        return e
    body, e = parse_body(request)
    if e:
        return e
    e = check_keys(body, ("value_num",))
    if e:
        return e
    value = body.get("value_num")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return err("invalid_parameter", "value_num", "must be a finite number", 400)
    if not math.isfinite(value):
        return err("invalid_parameter", "value_num", "must be a finite number", 400)
    dec_value = Decimal(str(value))
    if abs(dec_value) >= Decimal("10000000"):
        return err("invalid_parameter", "value_num", "out of range", 400)
    dec_value = dec_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    try:
        with transaction.atomic():
            try:
                order = LabOrder.objects.select_for_update().select_related("visit").get(id=oid)
            except LabOrder.DoesNotExist:
                return err("not_found", "lab_order_id", "lab order not found", 404)
            if order.status != "ordered":
                return err("conflict", "status",
                           "only ordered lab orders can receive results (current: %s)" % order.status, 409)
            if order.visit.status != "open":
                return err("conflict", "visit_id", "visit is %s; cannot record results" % order.visit.status, 409)
            flag = "N"
            if order.ref_low is not None and dec_value < order.ref_low:
                flag = "L"
            elif order.ref_high is not None and dec_value > order.ref_high:
                flag = "H"
            now = timezone.now()
            lab = LabResult.objects.create(
                visit=order.visit, patient_id=order.patient_id, test_code=order.test_code,
                test_name=order.test_name, value_num=dec_value, unit=order.unit,
                ref_low=order.ref_low, ref_high=order.ref_high, flag=flag, result_at=now, order=order,
            )
            order.status = "resulted"
            order.resulted_at = now
            order.save(update_fields=["status", "resulted_at"])
            Charge.objects.create(visit=order.visit, patient_id=order.patient_id, module="labs",
                                  source_id=order.id, amount=order.unit_price)
            write_audit("labs", "result", "lab_order", order.id, visit_id=order.visit_id,
                        details={"lab_id": lab.id, "flag": flag})
    except IntegrityError:
        return err("conflict", None, "duplicate lab result or charge", 409)
    return JsonResponse({"lab_order": order_dict(order), "lab": lab_dict(lab)}, status=201)


def lab_order_cancel(request, oid):
    if request.method != "POST":
        return err("method_not_allowed", None, "use POST", 405)
    e = require_role(request, ROLES_DOCTOR)
    if e:
        return e
    e = parse_empty_body(request)
    if e:
        return e
    with transaction.atomic():
        try:
            order = LabOrder.objects.select_for_update().select_related("visit").get(id=oid)
        except LabOrder.DoesNotExist:
            return err("not_found", "lab_order_id", "lab order not found", 404)
        if order.visit.status != "open":
            return err("conflict", "visit_id", "visit is %s; cannot cancel" % order.visit.status, 409)
        if order.status != "ordered":
            return err("conflict", "status",
                       "only ordered lab orders can be cancelled (current: %s)" % order.status, 409)
        order.status = "cancelled"
        order.cancelled_at = timezone.now()
        order.save(update_fields=["status", "cancelled_at"])
        write_audit("labs", "cancel", "lab_order", order.id, visit_id=order.visit_id, details={})
    return JsonResponse({"lab_order": order_dict(order)})
