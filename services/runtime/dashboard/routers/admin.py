"""Admin domain router adapter (/api/admin/* RBAC protected)."""

import os
from routers import AuthRBACMiddleware, DOMAIN_PREFIXES


def _extract_bearer(handler) -> str:
    headers = getattr(handler, "headers", None)
    if not headers:
        return ""
    auth = headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return headers.get("X-Hermes-Token", "").strip()


def handle(handler, method: str, path: str, query: dict) -> bool:
    if not (path == "/api/admin" or path.startswith("/api/admin/")):
        return False

    token = _extract_bearer(handler)
    rbac = AuthRBACMiddleware.from_env()
    strict = os.environ.get("ADMIN_RBAC_STRICT", "0").strip() == "1"
    is_external = False
    try:
        is_external = bool(getattr(handler, "_dash_is_external", lambda: False)())
    except Exception:
        is_external = False

    if token or strict or is_external:
        code, payload = rbac.authorize_http(token, method, path)
        if code != 200:
            if hasattr(handler, "_send_json"):
                handler._send_json(payload, code)
                return True
            return False

    if path == "/api/admin/routers" and method.upper() == "GET":
        if hasattr(handler, "_send_json"):
            handler._send_json({
                "ok": True,
                "modular_enabled": os.environ.get("ENABLE_MODULAR_ROUTERS", "1") != "0",
                "domains": [d for _, d in DOMAIN_PREFIXES],
            }, 200)
            return True

    if path == "/api/admin/health" and method.upper() == "GET":
        if hasattr(handler, "_send_json"):
            handler._send_json({"ok": True, "role": "admin", "status": "healthy"}, 200)
            return True

    return False
