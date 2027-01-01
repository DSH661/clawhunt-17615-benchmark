# -*- coding: utf-8 -*-
"""Role gate for the evolved (R1-R3) mutation endpoints (#17615).

There is no user table in this benchmark: the caller declares its role with the
`X-EMR-Role` header.  Legacy v1 endpoints stay anonymous; only the new
cross-module mutation endpoints require a recognised role.
"""
from django.http import JsonResponse

ROLE_HEADER = "X-EMR-Role"
ROLES = ("admin", "doctor", "reception", "pharmacist", "lab")


def forbidden(role, action):
    return JsonResponse(
        {
            "error": {
                "code": "forbidden",
                "field": ROLE_HEADER,
                "detail": "role '%s' is not allowed to %s" % (role or "", action),
            }
        },
        status=403,
    )


def require_role(request, allowed, action):
    """Return an error response when the caller role is missing/not allowed, else None."""
    role = (request.headers.get(ROLE_HEADER) or "").strip().lower()
    if role not in allowed:
        return forbidden(role, action)
    return None
