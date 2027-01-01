# -*- coding: utf-8 -*-
"""ALT role gate: reads the WSGI META header directly and builds the refusal via a compact map."""
from django.http import JsonResponse

ROLE_HEADER = "X-EMR-Role"
ROLES = ("admin", "doctor", "reception", "pharmacist", "lab")


def require_role(request, allowed, action):
    raw = request.META.get("HTTP_X_EMR_ROLE", "")
    role = (raw or "").strip().lower()
    allowed_set = frozenset(allowed)
    if role in allowed_set:
        return None
    return JsonResponse({"error": {"code": "forbidden", "field": ROLE_HEADER,
                                   "detail": "role '%s' is not allowed to %s" % (role, action)}}, status=403)
