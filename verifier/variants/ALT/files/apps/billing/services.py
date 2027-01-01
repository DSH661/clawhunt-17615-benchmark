# -*- coding: utf-8 -*-
"""ALT billing derivation: raw SQL aggregation (structurally different from reference ORM code)."""
from decimal import Decimal

from django.db import connection

REGISTRATION_FEES = {
    "内科": Decimal("10.00"), "外科": Decimal("15.00"), "儿科": Decimal("10.00"),
    "妇产科": Decimal("15.00"), "急诊科": Decimal("20.00"), "骨科": Decimal("15.00"),
}
DEFAULT_REGISTRATION_FEE = Decimal("10.00")


def registration_fee(department):
    return REGISTRATION_FEES.get(department, DEFAULT_REGISTRATION_FEE)


def _money(v):
    return "%.2f" % Decimal(v or 0)


def bill_summary(visit):
    with connection.cursor() as cur:
        cur.execute("SELECT module, SUM(amount) FROM billing_charge WHERE visit_id = %s GROUP BY module", [visit.id])
        totals = {row[0]: Decimal(row[1]) for row in cur.fetchall()}
        cur.execute("SELECT id, module, source_id, amount FROM billing_charge WHERE visit_id = %s ORDER BY id", [visit.id])
        rows = cur.fetchall()
    charges = [{"id": r[0], "module": r[1], "source_id": r[2], "amount": _money(r[3])} for r in rows]
    zero = Decimal("0.00")
    charges_total = sum((Decimal(r[3]) for r in rows), zero)
    legacy = Decimal(visit.legacy_fee or 0)
    return {
        "visit_id": visit.id,
        "patient_id": visit.patient_id,
        "status": visit.status,
        "legacy_fee": _money(legacy),
        "registration_fee": _money(totals.get("booking", zero)),
        "rx_total": _money(totals.get("rx", zero)),
        "labs_total": _money(totals.get("labs", zero)),
        "charges_total": _money(charges_total),
        "total": _money(legacy + charges_total),
        "charge_count": len(charges),
        "charges": charges,
    }
