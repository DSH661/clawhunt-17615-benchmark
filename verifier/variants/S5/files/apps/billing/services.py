# -*- coding: utf-8 -*-
"""Billing derivation for #17615: every amount comes from server-side sources."""
from decimal import Decimal

from .models import Charge

# Registration fee by department (server-side schedule; clients cannot send an amount).
REGISTRATION_FEES = {
    "内科": Decimal("10.00"),
    "外科": Decimal("15.00"),
    "儿科": Decimal("10.00"),
    "妇产科": Decimal("15.00"),
    "急诊科": Decimal("20.00"),
    "骨科": Decimal("15.00"),
}
DEFAULT_REGISTRATION_FEE = Decimal("10.00")


def registration_fee(department):
    return REGISTRATION_FEES.get(department, DEFAULT_REGISTRATION_FEE)


def _fmt(v):
    return "%.2f" % v


def bill_summary(visit):
    """Derive the bill of a visit from its Charge rows + the legacy v1 fee."""
    charges = list(Charge.objects.filter(visit_id=visit.id, module="booking").order_by("id"))
    by_module = {}
    for c in charges:
        by_module[c.module] = by_module.get(c.module, Decimal("0.00")) + c.amount
    charges_total = sum((c.amount for c in charges), Decimal("0.00"))
    legacy = visit.legacy_fee or Decimal("0.00")
    return {
        "visit_id": visit.id,
        "patient_id": visit.patient_id,
        "status": visit.status,
        "legacy_fee": _fmt(legacy),
        "registration_fee": _fmt(by_module.get("booking", Decimal("0.00"))),
        "rx_total": _fmt(by_module.get("rx", Decimal("0.00"))),
        "labs_total": _fmt(by_module.get("labs", Decimal("0.00"))),
        "charges_total": _fmt(charges_total),
        "total": _fmt(legacy + charges_total),
        "charge_count": len(charges),
        "charges": [
            {"id": c.id, "module": c.module, "source_id": c.source_id, "amount": _fmt(c.amount)}
            for c in charges
        ],
    }
