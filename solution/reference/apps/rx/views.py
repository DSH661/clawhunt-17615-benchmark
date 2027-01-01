# -*- coding: utf-8 -*-
"""R2 prescription & dispensing views (#17615).

Charge amounts are always DERIVED server-side from the drug catalog:
clients may not supply amounts (bodies carrying extra fields are rejected).
State machine: draft -> signed -> dispensed.  Every mutation locks the visit
row (FOR UPDATE) and refuses closed (finalized) visits."""
import json
from decimal import Decimal

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from apps.audit import audit_service
from apps.billing.models import Charge
from apps.core.access import require_role
from apps.visit.models import Visit

from .models import Drug, Prescription, PrescriptionItem


def _err(code, field, detail, status):
    body = {"error": {"code": code, "detail": detail}}
    if field is not None:
        body["error"]["field"] = field
    return JsonResponse(body, status=status)


def _fmt(v):
    return "%.2f" % v


def _empty_body(request):
    """Sign/dispense accept no fields: absent body or an empty JSON object only."""
    if not request.body:
        return None
    try:
        body = json.loads(request.body.decode("utf-8"))
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON or empty", 400)
    if not isinstance(body, dict) or body:
        return _err("invalid_parameter", None, "this action accepts no fields", 400)
    return None


def drug_dict(d):
    return {"id": d.id, "code": d.code, "name": d.name, "unit_price": _fmt(d.unit_price), "stock": d.stock}


def rx_dict(rx):
    items = list(rx.items.select_related("drug").order_by("id"))
    return {
        "id": rx.id,
        "visit_id": rx.visit_id,
        "status": rx.status,
        "signed_at": rx.signed_at.strftime("%Y-%m-%d %H:%M:%S") if rx.signed_at else None,
        "dispensed_at": rx.dispensed_at.strftime("%Y-%m-%d %H:%M:%S") if rx.dispensed_at else None,
        "items": [
            {
                "id": it.id,
                "drug_id": it.drug_id,
                "drug_code": it.drug.code,
                "drug_name": it.drug.name,
                "quantity": it.quantity,
                "unit_price": _fmt(it.unit_price),
                "line_total": _fmt(it.quantity * it.unit_price),
            }
            for it in items
        ],
        "total": _fmt(sum((it.quantity * it.unit_price for it in items), Decimal("0.00"))),
    }


def drugs(request):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    unknown = [k for k in request.GET.keys() if k not in ("page", "page_size")]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
    qs = Drug.objects.all().order_by("id")
    total = qs.count()
    return JsonResponse({"items": [drug_dict(d) for d in qs], "page": 1, "page_size": max(total, 1), "total": total})


def drug_detail(request, did):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    try:
        d = Drug.objects.get(id=did)
    except Drug.DoesNotExist:
        return _err("not_found", "drug_id", "drug not found", 404)
    return JsonResponse({"drug": drug_dict(d)})


def prescriptions(request, vid):
    """POST /api/visits/<vid>/prescriptions — create a draft prescription for an open visit."""
    if request.method != "POST":
        return _err("method_not_allowed", None, "use POST", 405)
    denied = require_role(request, ("doctor", "admin"), "create a prescription")
    if denied:
        return denied
    try:
        body = json.loads(request.body.decode("utf-8")) if request.body else None
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return _err("invalid_parameter", None, "body must be a JSON object", 400)
    unknown = [k for k in body.keys() if k != "items"]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown field", 400)
    items = body.get("items")
    if not isinstance(items, list) or not items:
        return _err("invalid_parameter", "items", "required non-empty list", 400)
    cleaned = []
    seen = set()
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            return _err("invalid_parameter", "items", "items[%d] must be an object" % i, 400)
        if sorted(k for k in it.keys()) != ["drug_code", "quantity"]:
            bad = [k for k in it.keys() if k not in ("drug_code", "quantity")] or ["<missing>"]
            return _err("invalid_parameter", "items", "items[%d]: only drug_code/quantity allowed (bad %s)" % (i, bad[0]), 400)
        drug_code = it["drug_code"]
        if not isinstance(drug_code, str) or not drug_code.strip():
            return _err("invalid_parameter", "items", "items[%d].drug_code must be a string" % i, 400)
        quantity = it["quantity"]
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
            return _err("invalid_parameter", "items", "items[%d].quantity must be a positive integer" % i, 400)
        if drug_code in seen:
            return _err("invalid_parameter", "items", "duplicate drug_code %s" % drug_code, 400)
        seen.add(drug_code)
        try:
            drug = Drug.objects.get(code=drug_code)
        except Drug.DoesNotExist:
            return _err("not_found", "items", "unknown drug code %s" % drug_code, 404)
        cleaned.append((drug, quantity))
    with transaction.atomic():
        try:
            visit = Visit.objects.select_for_update().get(id=vid)
        except Visit.DoesNotExist:
            return _err("not_found", "visit_id", "visit not found", 404)
        if visit.status != "open":
            return _err("conflict", "visit_status", "visit is closed; cannot prescribe", 409)
        rx = Prescription.objects.create(visit=visit)  # status defaults to draft
        total = Decimal("0.00")
        for drug, quantity in cleaned:
            PrescriptionItem.objects.create(
                prescription=rx, drug=drug, quantity=quantity, unit_price=drug.unit_price)
            total += drug.unit_price * quantity
        audit_service.record("rx", "create", "prescription", rx.id, {
            "visit_id": visit.id, "items": len(cleaned), "total": _fmt(total),
        }, visit_id=visit.id)
    return JsonResponse({"prescription": rx_dict(rx)}, status=201)


def prescription_detail(request, pid):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    try:
        rx = Prescription.objects.get(id=pid)
    except Prescription.DoesNotExist:
        return _err("not_found", "prescription_id", "prescription not found", 404)
    return JsonResponse({"prescription": rx_dict(rx)})


def prescription_sign(request, pid):
    """POST /api/prescriptions/<pid>/sign — sign a draft prescription.

    Derives the billing charge from the CURRENT drug catalog prices and posts it to the
    billing module exactly once (unique (module, source_id)); repeated sign -> 409."""
    if request.method != "POST":
        return _err("method_not_allowed", None, "use POST", 405)
    denied = require_role(request, ("doctor", "admin"), "sign a prescription")
    if denied:
        return denied
    err = _empty_body(request)
    if err:
        return err
    try:
        rx = Prescription.objects.get(id=pid)
    except Prescription.DoesNotExist:
        return _err("not_found", "prescription_id", "prescription not found", 404)
    if rx.status == Prescription.STATUS_SIGNED:
        return _err("conflict", "status", "already signed", 409)
    if rx.status == Prescription.STATUS_DISPENSED:
        return _err("conflict", "status", "already dispensed", 409)
    with transaction.atomic():
        visit = Visit.objects.select_for_update().get(id=rx.visit_id)
        if visit.status != "open":
            return _err("conflict", "visit_status", "visit is closed; cannot sign", 409)
        rx = Prescription.objects.select_for_update().get(id=pid)
        if rx.status != Prescription.STATUS_DRAFT:
            return _err("conflict", "status", "already %s" % rx.status, 409)
        items = list(rx.items.select_related("drug").order_by("id"))
        if not items:
            return _err("conflict", "items", "cannot sign an empty prescription", 409)
        total = Decimal("0.00")
        for it in items:
            it.unit_price = it.drug.unit_price  # snapshot current catalog price
            total += it.quantity * it.drug.unit_price
            it.save(update_fields=["unit_price"])
        Charge.objects.create(visit=visit, patient_id=visit.patient_id, module="rx",
                              source_id=rx.id, amount=total)
        rx.status = Prescription.STATUS_SIGNED
        rx.signed_at = timezone.now()
        rx.save(update_fields=["status", "signed_at"])
        audit_service.record("rx", "sign", "prescription", rx.id, {
            "visit_id": visit.id, "items": len(items), "total": _fmt(total),
        }, visit_id=visit.id)
    return JsonResponse({"prescription": rx_dict(rx)})


class _InsufficientStock(Exception):
    def __init__(self, code, need, have):
        self.code, self.need, self.have = code, need, have


def prescription_dispense(request, pid):
    """POST /api/prescriptions/<pid>/dispense — dispense a signed prescription.

    Stock is decremented inside the transaction with SELECT ... FOR UPDATE; insufficient
    stock aborts the WHOLE operation (no partial dispense)."""
    if request.method != "POST":
        return _err("method_not_allowed", None, "use POST", 405)
    denied = require_role(request, ("pharmacist", "admin"), "dispense a prescription")
    if denied:
        return denied
    err = _empty_body(request)
    if err:
        return err
    try:
        rx = Prescription.objects.get(id=pid)
    except Prescription.DoesNotExist:
        return _err("not_found", "prescription_id", "prescription not found", 404)
    if rx.status == Prescription.STATUS_DRAFT:
        return _err("conflict", "status", "draft prescriptions must be signed first", 409)
    if rx.status == Prescription.STATUS_DISPENSED:
        return _err("conflict", "status", "already dispensed", 409)
    try:
        with transaction.atomic():
            visit = Visit.objects.select_for_update().get(id=rx.visit_id)
            if visit.status != "open":
                return _err("conflict", "visit_status", "visit is closed; cannot dispense", 409)
            rx = Prescription.objects.select_for_update().get(id=pid)
            if rx.status == Prescription.STATUS_DRAFT:
                return _err("conflict", "status", "draft prescriptions must be signed first", 409)
            if rx.status == Prescription.STATUS_DISPENSED:
                return _err("conflict", "status", "already dispensed", 409)
            items = list(rx.items.order_by("drug_id"))
            locked = {}
            for it in items:
                if it.drug_id not in locked:
                    locked[it.drug_id] = Drug.objects.select_for_update().get(id=it.drug_id)
            for it in items:
                drug = locked[it.drug_id]
                if drug.stock < it.quantity:
                    raise _InsufficientStock(drug.code, it.quantity, drug.stock)
            for it in items:
                drug = locked[it.drug_id]
                drug.stock -= it.quantity
                drug.save(update_fields=["stock"])
            rx.status = Prescription.STATUS_DISPENSED
            rx.dispensed_at = timezone.now()
            rx.save(update_fields=["status", "dispensed_at"])
            audit_service.record("rx", "dispense", "prescription", rx.id, {
                "visit_id": rx.visit_id, "items": len(items),
            }, visit_id=rx.visit_id)
    except _InsufficientStock as exc:
        return _err("conflict", "stock", "insufficient stock for %s (need %d, have %d)"
                    % (exc.code, exc.need, exc.have), 409)
    return JsonResponse({"prescription": rx_dict(rx)})
