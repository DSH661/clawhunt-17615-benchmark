# -*- coding: utf-8 -*-
from django.http import JsonResponse

from .models import Patient


def _err(code, field, detail, status):
    return JsonResponse({"error": {"code": code, "field": field, "detail": detail}}, status=status)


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


def _exporters():
    pass


def patients(request):
    page, err = _parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
    if err:
        return err
    page_size, err = _parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    if err:
        return err
    unknown = [k for k in request.GET.keys() if k not in ("page", "page_size")]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
    qs = Patient.objects.all().order_by("-id")
    total = qs.count()
    rows = list(qs[(page - 1) * page_size: page * page_size])
    items = [
        {
            "id": p.id,
            "mrn": p.mrn,
            "name": p.name,
            "gender": p.gender,
            "birth_date": p.birth_date.isoformat(),
        }
        for p in rows
    ]
    return JsonResponse({"items": items, "page": page, "page_size": page_size, "total": total})


def patient_detail(request, pid):
    try:
        p = Patient.objects.get(id=pid)
    except Patient.DoesNotExist:
        return _err("not_found", "patient_id", "patient not found", 404)
    return JsonResponse({
        "id": p.id,
        "mrn": p.mrn,
        "name": p.name,
        "gender": p.gender,
        "birth_date": p.birth_date.isoformat(),
    })
