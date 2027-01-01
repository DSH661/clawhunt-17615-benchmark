# -*- coding: utf-8 -*-
from django.http import JsonResponse

from apps.common import err, fmt_dt, parse_pos_int, reject_query

from .models import AuditLog

ALLOWED = ("module", "action", "entity", "entity_id", "visit_id", "page", "page_size")


def audit_dict(a):
    return {"id": a.id, "module": a.module, "action": a.action, "entity": a.entity,
            "entity_id": a.entity_id, "visit_id": a.visit_id, "details": a.details,
            "created_at": fmt_dt(a.created_at)}


def audit_log(request):
    if request.method != "GET":
        return err("method_not_allowed", None, "use GET", 405)
    e = reject_query(request, ALLOWED)
    if e:
        return e
    page, e = parse_pos_int(request.GET.get("page"), "page", 1, 1, 1000000)
    if e:
        return e
    page_size, e = parse_pos_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    if e:
        return e
    qs = AuditLog.objects.all()
    for fname in ("module", "action", "entity"):
        value = request.GET.get(fname)
        if value is not None:
            if not value:
                return err("invalid_parameter", fname, "must not be empty", 400)
            qs = qs.filter(**{fname: value})
    for fname in ("entity_id", "visit_id"):
        value, e = parse_pos_int(request.GET.get(fname), fname, None, 1, 10**12)
        if e:
            return e
        if value is not None:
            qs = qs.filter(**{fname: value})
    total = qs.count()
    rows = list(qs.order_by("-id")[(page - 1) * page_size: page * page_size])
    return JsonResponse({"items": [audit_dict(a) for a in rows], "page": page,
                         "page_size": page_size, "total": total})
