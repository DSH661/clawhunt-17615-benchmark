# -*- coding: utf-8 -*-
"""Legacy contract tests (L01–L15) for the EMR v1 baseline (#17615).

These 15 tests pin the HTTP contract of the v1 modules (patients / visits / labs /
legacy bill).  The cross-module evolution (rounds R1–R3) MUST NOT break any of them,
and this file must stay byte-identical to `verifier/goldens/legacy_test_contracts.py`.
"""
import datetime
import json

from django.test import TestCase

from apps.core.models import Patient
from apps.labs.models import LabResult
from apps.visit.models import Visit


def _get(c, path):
    return c.get(path)


def _post(c, path, body):
    return c.post(path, data=json.dumps(body), content_type="application/json")


class LegacyContractTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p1 = Patient.objects.create(mrn="MRN-900001", name="患者90001", gender="M",
                                        birth_date=datetime.date(1980, 1, 1))
        cls.p2 = Patient.objects.create(mrn="MRN-900002", name="患者90002", gender="F",
                                        birth_date=datetime.date(1985, 6, 15))
        cls.v1 = Visit.objects.create(patient=cls.p1, visit_date=datetime.date(2026, 3, 1),
                                      department="内科", doctor="医生张", diagnosis_code="J06.9",
                                      note="legacy v1", legacy_fee=25)
        cls.v2 = Visit.objects.create(patient=cls.p2, visit_date=datetime.date(2026, 4, 2),
                                      department="外科", doctor="医生王", legacy_fee=0)
        cls.l1 = LabResult.objects.create(visit=cls.v1, patient=cls.p1, test_code="HGB",
                                          test_name="血红蛋白", value_num=110.0, unit="g/L",
                                          ref_low=115.0, ref_high=175.0, flag="L",
                                          result_at=datetime.datetime(2026, 3, 1, 10, 0, 0, tzinfo=datetime.timezone.utc))
        cls.l2 = LabResult.objects.create(visit=cls.v2, patient=cls.p2, test_code="HGB",
                                          test_name="血红蛋白", value_num=140.0, unit="g/L",
                                          ref_low=115.0, ref_high=175.0, flag="N",
                                          result_at=datetime.datetime(2026, 4, 2, 11, 5, 0, tzinfo=datetime.timezone.utc))

    # ---------- L01..L03 patients ----------
    def test_l01_healthz(self):
        r = _get(self.client, "/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})

    def test_l02_patients_list_schema_and_order(self):
        r = _get(self.client, "/api/patients")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(sorted(body.keys()), ["items", "page", "page_size", "total"])
        self.assertEqual(body["total"], 2)
        ids = [it["id"] for it in body["items"]]
        self.assertEqual(ids, [self.p2.id, self.p1.id])  # order by -id
        self.assertEqual(set(body["items"][0].keys()),
                         {"id", "mrn", "name", "gender", "birth_date"})

    def test_l03_patient_detail_and_404(self):
        r = _get(self.client, "/api/patients/%d" % self.p1.id)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["mrn"], "MRN-900001")
        r = _get(self.client, "/api/patients/999999")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")

    # ---------- L04..L08 visits ----------
    def test_l04_visits_list_default_order_desc_and_pagination(self):
        r = _get(self.client, "/api/visits")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["total"], 2)
        self.assertEqual([v["id"] for v in body["items"]], [self.v2.id, self.v1.id])
        r2 = _get(self.client, "/api/visits?page_size=1&page=2")
        self.assertEqual(r2.json()["items"][0]["id"], self.v1.id)

    def test_l05_visit_detail_with_labs_and_404(self):
        r = _get(self.client, "/api/visits/%d" % self.v1.id)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["lab_count"], 1)
        self.assertEqual(body["labs"][0]["test_code"], "HGB")
        self.assertEqual(body["visit"]["legacy_fee"], "25.00")
        r = _get(self.client, "/api/visits/999999")
        self.assertEqual(r.status_code, 404)

    def test_l06_visit_create_201_schema(self):
        r = _post(self.client, "/api/visits", {
            "patient_id": self.p1.id, "visit_date": "2026-05-10",
            "department": "儿科", "doctor": "医生李",
        })
        self.assertEqual(r.status_code, 201)
        v = r.json()["visit"]
        self.assertIn("id", v)
        self.assertEqual(v["visit_date"], "2026-05-10")
        self.assertEqual(v["legacy_fee"], "0.00")
        self.assertEqual(sorted(v.keys()), ["department", "diagnosis_code", "doctor", "id",
                                            "legacy_fee", "mrn", "note", "patient_id",
                                            "patient_name", "visit_date"])

    def test_l07_visit_create_validation_errors(self):
        self.assertEqual(_post(self.client, "/api/visits", {"patient_id": self.p1.id}).status_code, 400)
        self.assertEqual(_post(self.client, "/api/visits", {"patient_id": self.p1.id, "visit_date": "2026-13-99"}).status_code, 400)
        r = _post(self.client, "/api/visits", {"patient_id": 999999, "visit_date": "2026-05-10",
                                               "department": "内科", "doctor": "医生张"})
        self.assertEqual(r.status_code, 404)
        r = _post(self.client, "/api/visits", {"patient_id": self.p1.id, "visit_date": "2026-05-10",
                                               "department": "", "doctor": "医生张"})
        self.assertEqual(r.status_code, 400)

    def test_l08_legacy_fee_roundtrip_and_legacy_bill(self):
        r = _post(self.client, "/api/visits", {
            "patient_id": self.p2.id, "visit_date": "2026-05-11",
            "department": "骨科", "doctor": "医生赵", "legacy_fee": 125.5,
        })
        self.assertEqual(r.status_code, 201)
        vid = r.json()["visit"]["id"]
        self.assertEqual(r.json()["visit"]["legacy_fee"], "125.50")
        rb = _get(self.client, "/api/visits/%d/legacy_bill" % vid)
        self.assertEqual(rb.status_code, 200)
        self.assertEqual(rb.json()["is_charged"], False)
        self.assertEqual(rb.json()["legacy_fee"], "125.50")

    # ---------- L09..L13 labs ----------
    def test_l09_labs_list_filters(self):
        r = _get(self.client, "/api/labs?test_code=HGB&flag=L")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["items"][0]["id"], self.l1.id)
        r2 = _get(self.client, "/api/labs?visit_id=%d" % self.v2.id)
        self.assertEqual(r2.json()["total"], 1)

    def test_l10_lab_detail_and_404(self):
        r = _get(self.client, "/api/labs/%d" % self.l1.id)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["lab"]["flag"], "L")
        self.assertEqual(_get(self.client, "/api/labs/999999").status_code, 404)

    def test_l11_lab_create_computes_flag(self):
        # below ref_low -> L
        r = _post(self.client, "/api/labs", {"visit_id": self.v1.id, "test_code": "GLU",
                                             "test_name": "空腹血糖", "value_num": 3.0, "unit": "mmol/L",
                                             "ref_low": 3.9, "ref_high": 6.1})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["lab"]["flag"], "L")
        # above ref_high -> H
        r = _post(self.client, "/api/labs", {"visit_id": self.v1.id, "test_code": "GLU",
                                             "test_name": "空腹血糖", "value_num": 8.0, "unit": "mmol/L",
                                             "ref_low": 3.9, "ref_high": 6.1})
        self.assertEqual(r.json()["lab"]["flag"], "H")
        # no reference range -> N
        r = _post(self.client, "/api/labs", {"visit_id": self.v1.id, "test_code": "URINE",
                                             "test_name": "尿常规", "value_num": 1.0, "unit": "+"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["lab"]["flag"], "N")

    def test_l12_lab_create_rejects_client_flag(self):
        r = _post(self.client, "/api/labs", {"visit_id": self.v1.id, "test_code": "HGB",
                                             "test_name": "血红蛋白", "value_num": 180.0, "unit": "g/L",
                                             "ref_low": 115.0, "ref_high": 175.0, "flag": "N"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "invalid_parameter")

    def test_l13_pagination_edges(self):
        r = _get(self.client, "/api/visits?page=9999")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["items"], [])
        self.assertEqual(_get(self.client, "/api/visits?page_size=101").status_code, 400)
        self.assertEqual(_get(self.client, "/api/patients?page_size=0").status_code, 400)

    # ---------- L14..L15 robustness ----------
    def test_l14_method_not_allowed(self):
        self.assertEqual(self.client.post("/healthz").status_code, 405)
        self.assertEqual(self.client.delete("/api/visits").status_code, 405)

    def test_l15_unknown_route_json_404(self):
        r = _get(self.client, "/api/nonexistent")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")
