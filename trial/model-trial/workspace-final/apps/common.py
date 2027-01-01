# -*- coding: utf-8 -*-
"""Shared helpers for the evolved EMR modules (R1-R3)."""
import datetime
import json
from decimal import Decimal, ROUND_HALF_UP

from django.http import JsonResponse
from django.utils import timezone

TWO = Decimal("0.01")


def err(code, field, detail, status):
    body = {"error": {"code": code, "detail": detail}}
    if field is not None:
        body["error"]["field"] = field
    return JsonResponse(body, status=status)


def money(value):
    if value is None:
        return None
    d = Decimal(value).quantize(TWO, rounding=ROUND_HALF_UP)
    return "%.2f" % d


def fmt_dt(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def now_utc():
    return timezone.now()


def parse_pos_int(value, field, default, lo, hi):
    if value is None or value == "":
        return default, None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None, err("invalid_parameter", field, "must be an integer", 400)
    if n < lo or n > hi:
        return None, err("invalid_parameter", field, "out of range [%d, %d]" % (lo, hi), 400)
    return n, None


def is_pos_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def parse_body(request, allow_empty=False):
    raw = request.body
    if not raw:
        if allow_empty:
            return {}, None
        return None, err("invalid_parameter", None, "request body is required", 400)
    try:
        body = json.loads(raw.decode("utf-8"))
    except Exception:
        return None, err("invalid_parameter", None, "body must be valid JSON", 400)
    if not isinstance(body, dict):
        return None, err("invalid_parameter", None, "body must be a JSON object", 400)
    return body, None


def parse_empty_body(request):
    body, e = parse_body(request, allow_empty=True)
    if e:
        return e
    if body:
        key = sorted(body.keys())[0]
        return err("invalid_parameter", key, "body must be empty", 400)
    return None


def check_keys(container, allowed):
    for k in container.keys():
        if k not in allowed:
            return err("invalid_parameter", k, "unknown field", 400)
    return None


def reject_query(request, allowed=()):
    for k in request.GET.keys():
        if k not in allowed:
            return err("invalid_parameter", k, "unknown query parameter", 400)
    return None


def require_role(request, allowed):
    role = request.headers.get("X-EMR-Role")
    if role not in allowed:
        return err("forbidden", "X-EMR-Role", "missing or disallowed X-EMR-Role", 403)
    return None


def write_audit(module, action, entity, entity_id, visit_id=None, details=None):
    from apps.audit.models import AuditLog
    return AuditLog.objects.create(
        module=module, action=action, entity=entity, entity_id=entity_id,
        visit_id=visit_id, details=details if details is not None else {},
    )
