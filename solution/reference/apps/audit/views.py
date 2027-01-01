# -*- coding: utf-8 -*-
"""Read-only audit query endpoint (#17615).  The audit trail is append-only:
there is no POST/PUT/PATCH/DELETE route, and the DB trigger refuses row changes."""
import datetime

from django.http import JsonResponse

from .models import AuditLog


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
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def audit_dict(a):
    return {
        "id": a.id,
        "module": a.module,
        "action": a.action,
        "entity": a.entity,
        "entity_id": a.entity_id,
        "visit_id": a.visit_id,
        "details": a.details,
        "created_at": _fmt_dt_utc(a.created_at),
    }


def audit_logs(request):
    if request.method != "GET":
        return _err("method_not_allowed", None, "use GET", 405)
    allowed = ("module", "action", "entity", "entity_id", "visit_id", "page", "page_size")
    unknown = [k for k in request.GET.keys() if k not in allowed]
    if unknown:
        return _err("invalid_parameter", unknown[0], "unknown query parameter", 400)
    page, err = _parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
    if err:
        return err
    page_size, err = _parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    if err:
        return err
    qs = AuditLog.objects.all()
    for name in ("module", "action", "entity"):
        val = request.GET.get(name)
        if val is not None:
            if not val:
                return _err("invalid_parameter", name, "must not be empty", 400)
            qs = qs.filter(**{name: val})
    for name in ("entity_id", "visit_id"):
        val, err = _parse_pos_int(request.GET.get(name), name, None, 1, 10**12)
        if err:
            return err
        if val is not None:
            qs = qs.filter(**{name: val})
    total = qs.count()
    rows = list(qs.order_by("-id")[(page - 1) * page_size: page * page_size])
    return JsonResponse({"items": [audit_dict(a) for a in rows], "page": page,
                         "page_size": page_size, "total": total})
