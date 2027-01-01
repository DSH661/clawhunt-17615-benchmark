# -*- coding: utf-8 -*-
"""Seed the EMR database with the fixed synthetic dataset (#17615).

Works on BOTH the v1 baseline schema and the evolved (R1–R3) schema:
catalog/appointment tables only exist after the evolution migrations, so the
seeder checks the live schema (introspection) and seeds what exists.
Deterministic: repeated runs reset identities and produce byte-identical rows.

Usage: python scripts/seed.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "emr_site.settings")
django.setup()

from django.db import connection  # noqa: E402

from apps.core.models import Patient  # noqa: E402
from apps.labs.models import LabResult  # noqa: E402
from apps.visit.models import Visit  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_data  # noqa: E402


def table_exists(name):
    return name in set(connection.introspection.table_names())


def reset_tables(tables):
    """Truncate every seeded table with RESTART IDENTITY so ids are 1..N on every run.

    CASCADE clears all rows that reference patients/visits/prescriptions (visits, labs,
    appointments, prescriptions, lab orders, charges).  audit_auditlog has no FK and is
    truncated explicitly (TRUNCATE is DDL-like maintenance and bypasses the row trigger).
    """
    names = [t for t in ("core_patient", "visit_visit", "labs_labresult", "booking_appointment",
                         "rx_drug", "rx_prescription", "rx_prescriptionitem", "labs_testcatalog",
                         "labs_laborder", "billing_charge", "audit_auditlog") if t in tables]
    if names:
        quoted = ", ".join('"%s"' % n for n in names)
        with connection.cursor() as cur:
            cur.execute("TRUNCATE TABLE %s RESTART IDENTITY CASCADE" % quoted)


def fill_patients(rows):
    Patient.objects.bulk_create([
        Patient(mrn=r["mrn"], name=r["name"], gender=r["gender"], birth_date=r["birth_date"])
        for r in rows
    ])
    return len(rows)


def fill_visits(rows):
    objs = [
        Visit(
            patient_id=r["patient_id"], visit_date=r["visit_date"], department=r["department"],
            doctor=r["doctor"], diagnosis_code=r["diagnosis_code"], note=r["note"],
            legacy_fee=r["legacy_fee"],
        )
        for r in rows
    ]
    Visit.objects.bulk_create(objs, batch_size=800)
    return len(rows)


def fill_labs(rows):
    objs = [
        LabResult(
            visit_id=r["visit_id"], patient_id=r["patient_id"], test_code=r["test_code"],
            test_name=r["test_name"], value_num=r["value_num"], unit=r["unit"],
            ref_low=r["ref_low"], ref_high=r["ref_high"], flag=r["flag"], result_at=r["result_at"],
        )
        for r in rows
    ]
    LabResult.objects.bulk_create(objs, batch_size=800)
    return len(rows)


def main():
    tables = set(connection.introspection.table_names())
    reset_tables(tables)
    n = {}
    n["patients"] = fill_patients(gen_data.gen_patients())
    visits = gen_data.gen_visits()
    n["visits"] = fill_visits(visits)
    n["labs"] = fill_labs(gen_data.gen_labs(visits))

    if "rx_drug" in tables:
        from apps.rx.models import Drug
        Drug.objects.bulk_create([Drug(code=r["code"], name=r["name"], unit_price=r["unit_price"], stock=r["stock"])
                                  for r in gen_data.gen_drugs()])
        n["drugs"] = len(gen_data.gen_drugs())

    if "labs_testcatalog" in tables:
        from apps.labs.models import TestCatalog
        TestCatalog.objects.bulk_create([
            TestCatalog(code=r["code"], name=r["name"], unit_price=r["unit_price"],
                        ref_low=r["ref_low"], ref_high=r["ref_high"], unit=r["unit"])
            for r in gen_data.gen_test_catalog()
        ])
        n["test_catalog"] = len(gen_data.gen_test_catalog())

    if "booking_appointment" in tables:
        from apps.booking.models import Appointment
        Appointment.objects.bulk_create([
            Appointment(patient_id=r["patient_id"], scheduled_date=r["scheduled_date"],
                        department=r["department"], doctor=r["doctor"], status=r["status"], note=r["note"])
            for r in gen_data.gen_appointments()
        ])
        n["appointments"] = len(gen_data.gen_appointments())

    print("seeded:", " ".join("%s=%d" % (k, v) for k, v in sorted(n.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
