# -*- coding: utf-8 -*-
from decimal import Decimal

from django.http import JsonResponse

from apps.common import err, money, reject_query
from apps.visit.models import Visit

from .models import Charge


def visit_bill(request, vid):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request)
    if e:
        return e
    try:
        visit = Visit.objects.get(id=vid)
    except Visit.DoesNotExist:
        return err("not_found", "visit_id", "visit not found", 404)
    charges = list(Charge.objects.filter(visit_id=visit.id).order_by("id"))
    zero = Decimal("0.00")
    registration_fee = zero
    rx_total = zero
    labs_total = zero
    charges_total = zero
    out = []
    for c in charges:
        charges_total += c.amount
        if c.module == "booking":
            registration_fee += c.amount
        elif c.module == "rx":
            rx_total += c.amount
        elif c.module == "labs":
            labs_total += c.amount
        out.append({"id": c.id, "module": c.module, "source_id": c.source_id, "amount": money(c.amount)})
    total = visit.legacy_fee + charges_total
    return JsonResponse({
        "visit_id": visit.id,
        "patient_id": visit.patient_id,
        "status": visit.status,
        "legacy_fee": money(visit.legacy_fee),
        "registration_fee": money(registration_fee),
        "rx_total": money(rx_total),
        "labs_total": money(labs_total),
        "charges_total": money(charges_total),
        "total": money(total),
        "charge_count": len(charges),
        "charges": out,
    })
