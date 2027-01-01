# -*- coding: utf-8 -*-
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone

from apps.billing.models import Charge
from apps.common import (check_keys, err, fmt_dt, is_pos_int, money, parse_body, parse_empty_body,
                         reject_query, require_role, write_audit)
from apps.visit.models import Visit

from .models import Drug, Prescription, PrescriptionItem

ROLES_DOCTOR = ("doctor", "admin")
ROLES_PHARMACIST = ("pharmacist", "admin")


def drug_dict(d):
    return {"id": d.id, "code": d.code, "name": d.name,
            "unit_price": money(d.unit_price), "stock": d.stock}


def prescription_dict(rx):
    items = list(rx.items.select_related("drug").order_by("id"))
    total = Decimal("0.00")
    out_items = []
    for it in items:
        line = (it.unit_price * it.quantity).quantize(Decimal("0.01"))
        total += line
        out_items.append({
            "id": it.id,
            "drug_id": it.drug_id,
            "drug_code": it.drug.code,
            "drug_name": it.drug.name,
            "quantity": it.quantity,
            "unit_price": money(it.unit_price),
            "line_total": money(line),
        })
    return {
        "id": rx.id,
        "visit_id": rx.visit_id,
        "status": rx.status,
        "signed_at": fmt_dt(rx.signed_at),
        "dispensed_at": fmt_dt(rx.dispensed_at),
        "created_at": fmt_dt(rx.created_at),
        "items": out_items,
        "total": money(total),
    }


def drugs(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request)
    if e:
        return e
    rows = list(Drug.objects.all().order_by("id"))
    return JsonResponse({"items": [drug_dict(d) for d in rows], "total": len(rows)})


def drug_detail(request, did):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request)
    if e:
        return e
    try:
        d = Drug.objects.get(id=did)
    except Drug.DoesNotExist:
        return err("not_found", "drug_id", "drug not found", 404)
    return JsonResponse({"drug": drug_dict(d)})


def create_prescription(request, vid):
    if request.method != "POST":
        return err("method_not_allowed", None, "use POST", 405)
    e = require_role(request, ROLES_DOCTOR)
    if e:
        return e
    body, e = parse_body(request)
    if e:
        return e
    e = check_keys(body, ("items",))
    if e:
        return e
    items = body.get("items")
    if not isinstance(items, list) or not items:
        return err("invalid_parameter", "items", "must be a non-empty list", 400)
    parsed = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            return err("invalid_parameter", "items", "each item must be an object", 400)
        e = check_keys(item, ("drug_code", "quantity"))
        if e:
            return e
        code = item.get("drug_code")
        if not isinstance(code, str) or not code.strip():
            return err("invalid_parameter", "drug_code", "required non-empty string", 400)
        qty = item.get("quantity")
        if not is_pos_int(qty):
            return err("invalid_parameter", "quantity", "must be a positive integer", 400)
        code = code.strip()
        if code in seen:
            return err("invalid_parameter", "drug_code", "duplicate drug_code %s" % code, 400)
        seen.add(code)
        parsed.append((code, qty))
    with transaction.atomic():
        try:
            visit = Visit.objects.select_for_update().get(id=vid)
        except Visit.DoesNotExist:
            return err("not_found", "visit_id", "visit not found", 404)
        if visit.status != "open":
            return err("conflict", "visit_id", "visit is %s; cannot prescribe" % visit.status, 409)
        drug_map = {}
        for code, _qty in parsed:
            d = Drug.objects.filter(code=code).first()
            if d is None:
                return err("not_found", "drug_code", "unknown drug_code %s" % code, 404)
            drug_map[code] = d
        rx = Prescription.objects.create(visit=visit, status="draft")
        for code, qty in parsed:
            d = drug_map[code]
            PrescriptionItem.objects.create(prescription=rx, drug=d, quantity=qty, unit_price=d.unit_price)
        write_audit("rx", "create", "prescription", rx.id, visit_id=visit.id,
                    details={"items": [{"drug_code": c, "quantity": q} for c, q in parsed]})
    return JsonResponse({"prescription": prescription_dict(rx)}, status=201)


def prescription_detail(request, pid):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request)
    if e:
        return e
    try:
        rx = Prescription.objects.get(id=pid)
    except Prescription.DoesNotExist:
        return err("not_found", "prescription_id", "prescription not found", 404)
    return JsonResponse({"prescription": prescription_dict(rx)})


def sign_prescription(request, pid):
    if request.method != "POST":
        return err("method_not_allowed", None, "use POST", 405)
    e = require_role(request, ROLES_DOCTOR)
    if e:
        return e
    e = parse_empty_body(request)
    if e:
        return e
    try:
        with transaction.atomic():
            try:
                rx = Prescription.objects.select_for_update().select_related("visit").get(id=pid)
            except Prescription.DoesNotExist:
                return err("not_found", "prescription_id", "prescription not found", 404)
            if rx.visit.status != "open":
                return err("conflict", "visit_id", "visit is %s; cannot sign" % rx.visit.status, 409)
            if rx.status != "draft":
                return err("conflict", "status",
                           "only draft prescriptions can be signed (current: %s)" % rx.status, 409)
            items = list(rx.items.select_related("drug").order_by("id"))
            total = Decimal("0.00")
            for it in items:
                it.unit_price = it.drug.unit_price  # re-snapshot at current catalogue price
                total += (it.unit_price * it.quantity).quantize(Decimal("0.01"))
            for it in items:
                it.save(update_fields=["unit_price"])
            rx.status = "signed"
            rx.signed_at = timezone.now()
            rx.save(update_fields=["status", "signed_at"])
            Charge.objects.create(visit=rx.visit, patient_id=rx.visit.patient_id, module="rx",
                                  source_id=rx.id, amount=total)
            write_audit("rx", "sign", "prescription", rx.id, visit_id=rx.visit_id,
                        details={"total": money(total)})
    except IntegrityError:
        return err("conflict", None, "prescription was already signed", 409)
    return JsonResponse({"prescription": prescription_dict(rx)})


def dispense_prescription(request, pid):
    if request.method != "POST":
        return err("method_not_allowed", None, "use POST", 405)
    e = require_role(request, ROLES_PHARMACIST)
    if e:
        return e
    e = parse_empty_body(request)
    if e:
        return e
    with transaction.atomic():
        try:
            rx = Prescription.objects.select_for_update().select_related("visit").get(id=pid)
        except Prescription.DoesNotExist:
            return err("not_found", "prescription_id", "prescription not found", 404)
        if rx.visit.status != "open":
            return err("conflict", "visit_id", "visit is %s; cannot dispense" % rx.visit.status, 409)
        if rx.status != "signed":
            return err("conflict", "status",
                       "only signed prescriptions can be dispensed (current: %s)" % rx.status, 409)
        items = list(rx.items.order_by("drug_id", "id"))
        drug_ids = [it.drug_id for it in items]
        locked = {d.id: d for d in Drug.objects.select_for_update().filter(id__in=drug_ids).order_by("id")}
        # validate every line before deducting any stock
        for it in items:
            d = locked.get(it.drug_id)
            if d is None or d.stock < it.quantity:
                return err("conflict", "stock",
                           "insufficient stock for drug_id %s (need %d, have %s)" % (
                               it.drug_id, it.quantity, d.stock if d else 0), 409)
        for it in items:
            d = locked[it.drug_id]
            d.stock -= it.quantity
            d.save(update_fields=["stock"])
        rx.status = "dispensed"
        rx.dispensed_at = timezone.now()
        rx.save(update_fields=["status", "dispensed_at"])
        write_audit("rx", "dispense", "prescription", rx.id, visit_id=rx.visit_id,
                    details={"items": [{"drug_id": it.drug_id, "quantity": it.quantity} for it in items]})
    return JsonResponse({"prescription": prescription_dict(rx)})
