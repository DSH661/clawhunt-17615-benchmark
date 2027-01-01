# -*- coding: utf-8 -*-
import datetime
import json

from django.http import JsonResponse
from django.utils import timezone

from apps.core.models import Patient
from apps.visit.models import Visit

from .models import LabResult


def _err(code, field, detail, status):
    body = {"error": {"code": code, "detail": detail}}
    if field is not None:
        body["error"]["field"] = field
    return JsonResponse(body, status=status)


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


def _fmt_dt_utc(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(value, field):
    try:
        dt = datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None, _err("invalid_parameter", field, "must be ISO datetime YYYY-MM-DD HH:MM:SS", 400)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc), None


def lab_dict(l):
    return {
        "id": l.id,
        "visit_id": l.visit_id,
        "patient_id": l.patient_id,
        "test_code": l.test_code,
        "test_name": l.test_name,
        "value_num": float(l.value_num),
        "unit": l.unit,
        "ref_low": float(l.ref_low) if l.ref_low is not None else None,
        "ref_high": float(l.ref_high) if l.ref_high is not None else None,
        "flag": l.flag,
        "result_at": _fmt_dt_utc(l.result_at),
    }


def labs(request):
    if request.method == "GET":
        return labs_list(request)
    if request.method == "POST":
        return lab_create(request)
    return _err("method_not_allowed", None, "use GET or POST", 405)


def labs_list(request):
    allowed = ("page", "page_size", "test_code", "flag", "visit_id", "year")
    unknown = [k for k in request.GET.keys() if k not in allowed]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
    page, err = _parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
    if err:
        return err
    page_size, err = _parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    if err:
        return err
    qs = LabResult.objects.all()
    test_code = request.GET.get("test_code")
    if test_code is not None:
        if not test_code:
            return _err("invalid_parameter", "test_code", "must not be empty", 400)
        qs = qs.filter(test_code=test_code)
    flag = request.GET.get("flag")
    if flag is not None:
        if flag not in ("N", "H", "L"):
            return _err("invalid_parameter", "flag", "must be N, H or L", 400)
        qs = qs.filter(flag=flag)
    visit_id, err = _parse_pos_int(request.GET.get("visit_id"), "visit_id", None, 1, 10**12)
    if err:
        return err
    if visit_id is not None:
        qs = qs.filter(visit_id=visit_id)
    year, err = _parse_pos_int(request.GET.get("year"), "year", None, 1, 9999)
    if err:
        return err
    if year is not None:
        qs = qs.filter(result_at__year=year)
    total = qs.count()
    rows = list(qs.order_by("-result_at", "-id")[(page - 1) * page_size: page * page_size])
    return JsonResponse({"items": [lab_dict(l) for l in rows], "page": page, "page_size": page_size, "total": total})


def lab_create(request):
    try:
        body = json.loads(request.body.decode("utf-8")) if request.body else None
    except Exception:
        return _err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return _err("invalid_parameter", None, "body must be a JSON object", 400)
    allowed = ("visit_id", "test_code", "test_name", "value_num", "unit", "ref_low", "ref_high", "result_at")
    unknown = [k for k in body.keys() if k not in allowed]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown field", 400)
    visit_id = body.get("visit_id")
    if not isinstance(visit_id, int) or isinstance(visit_id, bool) or visit_id <= 0:
        return _err("invalid_parameter", "visit_id", "must be a positive integer", 400)
    try:
        visit = Visit.objects.select_related("patient").get(id=visit_id)
    except Visit.DoesNotExist:
        return _err("not_found", "visit_id", "visit not found", 404)
    test_code = body.get("test_code")
    if not isinstance(test_code, str) or not test_code.strip():
        return _err("invalid_parameter", "test_code", "required non-empty string", 400)
    test_name = body.get("test_name")
    if not isinstance(test_name, str) or not test_name.strip():
        return _err("invalid_parameter", "test_name", "required non-empty string", 400)
    try:
        value_num = float(body.get("value_num"))
    except (TypeError, ValueError):
        return _err("invalid_parameter", "value_num", "must be a number", 400)
    unit = body.get("unit", "")
    if not isinstance(unit, str):
        return _err("invalid_parameter", "unit", "must be a string", 400)
    ref_low = body.get("ref_low")
    ref_high = body.get("ref_high")
    for fname, v in (("ref_low", ref_low), ("ref_high", ref_high)):
        if v is not None:
            try:
                float(v)
            except (TypeError, ValueError):
                return _err("invalid_parameter", fname, "must be a number or null", 400)
    flag = "N"
    if ref_low is not None and ref_high is None:
        return _err("invalid_parameter", "ref_high", "must be provided when ref_low is set", 400)
    if ref_low is None and ref_high is not None:
        return _err("invalid_parameter", "ref_low", "must be provided when ref_high is set", 400)
    if ref_low is not None and ref_high is not None:
        lo, hi = float(ref_low), float(ref_high)
        if lo > hi:
            return _err("invalid_parameter", "ref_low", "ref_low must be <= ref_high", 400)
        if value_num < lo:
            flag = "L"
        elif value_num > hi:
            flag = "H"
        else:
            flag = "N"
    result_at, err = _parse_dt(body.get("result_at") or timezone.now().strftime("%Y-%m-%d %H:%M:%S"), "result_at")
    if err:
        return err
    lab = LabResult.objects.create(
        visit=visit, patient_id=visit.patient_id, test_code=test_code.strip(), test_name=test_name.strip(),
        value_num=value_num, unit=unit, ref_low=ref_low, ref_high=ref_high, flag=flag, result_at=result_at,
    )
    return JsonResponse({"lab": lab_dict(lab)}, status=201)


def lab_detail(request, lid):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    try:
        l = LabResult.objects.get(id=lid)
    except LabResult.DoesNotExist:
        return _err("not_found", "lab_id", "lab result not found", 404)
    return JsonResponse({"lab": lab_dict(l)})
