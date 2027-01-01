# -*- coding: utf-8 -*-
"""R3: finalize (close) an open visit once all prescriptions/lab orders are complete."""
from decimal import Decimal

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from apps.common import err, fmt_dt, money, parse_empty_body, require_role, write_audit

ROLES_DOCTOR = ("doctor", "admin")


def finalize_visit(request, vid):
    if request.method != "POST":
        return err("method_not_allowed", None, "use POST", 405)
    e = require_role(request, ROLES_DOCTOR)
    if e:
        return e
    e = parse_empty_body(request)
    if e:
        return e
    from apps.billing.models import Charge
    from apps.labs.models import LabOrder
    from apps.rx.models import Prescription
    from .models import Visit
    with transaction.atomic():
        try:
            visit = Visit.objects.select_for_update().get(id=vid)
        except Visit.DoesNotExist:
            return err("not_found", "visit_id", "visit not found", 404)
        if visit.status != "open":
            return err("conflict", "status",
                       "only open visits can be finalized (current: %s)" % visit.status, 409)
        pending_rx = list(Prescription.objects.filter(visit=visit).exclude(status="dispensed")
                          .order_by("id").values_list("id", flat=True))
        if pending_rx:
            return err("conflict", "prescriptions",
                       "unfinished prescriptions: %s" % ", ".join(str(i) for i in pending_rx), 409)
        pending_labs = list(LabOrder.objects.filter(visit=visit, status="ordered")
                            .order_by("id").values_list("id", flat=True))
        if pending_labs:
            return err("conflict", "lab_orders",
                       "unfinished lab orders: %s" % ", ".join(str(i) for i in pending_labs), 409)
        visit.status = "closed"
        visit.closed_at = timezone.now()
        visit.save(update_fields=["status", "closed_at"])
        write_audit("visit", "finalize", "visit", visit.id, visit_id=visit.id, details={})
        charges_total = sum((c.amount for c in Charge.objects.filter(visit=visit)), Decimal("0.00"))
        total = visit.legacy_fee + charges_total
    return JsonResponse({
        "visit_id": visit.id, "status": "closed", "closed_at": fmt_dt(visit.closed_at),
        "legacy_fee": money(visit.legacy_fee), "charges_total": money(charges_total), "total": money(total),
    })
