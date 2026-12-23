"""Modular domain routers and compatibility shim for Dashboard server.py (261223-CORE-067).

Rollback:
  - ENABLE_MODULAR_ROUTERS=0 disables modular dispatch and falls back to legacy DashboardHandler.
  - WS_AUTH_ENABLED=0 disables RBAC token enforcement (emergency rollback only).
"""

from __future__ import annotations

import dataclasses
import hashlib
import hmac
import json
import os
from typing import Callable, Dict, Optional, Set, Tuple

DOMAIN_PREFIXES: Tuple[Tuple[str, str], ...] = (
    ("/api/study", "study"),
    ("/api/invest", "invest"),
    ("/api/music", "music"),
    ("/api/watch", "watch"),
    ("/api/brief", "brief"),
    ("/api/admin", "admin"),
)

ADMIN_EXACT_PATHS: Set[str] = {"/api/admin/restart", "/api/system/restart", "/api/config"}
ADMIN_PREFIXES: Tuple[str, ...] = ("/api/admin/", "/api/config/")
SHARED_APPS: Set[str] = {"music", "shift"}


def mask_token(token: Optional[str]) -> str:
    if not token:
        return ""
    if len(token) <= 6:
        return "***"
    return f"{token[:2]}***{token[-2:]}"


@dataclasses.dataclass(frozen=True)
class Principal:
    subject: str
    role: str  # "shared" or "admin"
    allowed_apps: Set[str]


class AuthRBACMiddleware:
    """Fail-closed SHA-256 token authentication + shared/admin RBAC middleware."""

    def __init__(
        self,
        admin_token_digest: str = "",
        shared_token_digest: str = "",
        env_flag_name: str = "WS_AUTH_ENABLED",
    ) -> None:
        self._admin_digest = (admin_token_digest or "").strip().lower()
        self._shared_digest = (shared_token_digest or "").strip().lower()
        self.env_flag_name = env_flag_name

    @classmethod
    def from_env(cls, env_flag_name: str = "WS_AUTH_ENABLED") -> "AuthRBACMiddleware":
        admin_digest = os.environ.get("WS_ADMIN_TOKEN_SHA256", "").strip().lower()
        if not admin_digest:
            raw_admin = os.environ.get("WS_ADMIN_TOKEN", "")
            if raw_admin:
                admin_digest = cls.digest_token(raw_admin)
        shared_digest = os.environ.get("WS_SHARED_TOKEN_SHA256", "").strip().lower()
        if not shared_digest:
            raw_shared = os.environ.get("WS_SHARED_TOKEN", "")
            if raw_shared:
                shared_digest = cls.digest_token(raw_shared)
        return cls(admin_digest, shared_digest, env_flag_name=env_flag_name)

    @staticmethod
    def digest_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    def is_enabled(self) -> bool:
        return os.environ.get(self.env_flag_name, "1").strip() != "0"

    def authenticate(self, raw_token: Optional[str]) -> Optional[Principal]:
        if not raw_token:
            return None
        candidate = self.digest_token(raw_token)
        if self._admin_digest and hmac.compare_digest(candidate, self._admin_digest):
            return Principal(subject="admin", role="admin", allowed_apps={"*"})
        if self._shared_digest and hmac.compare_digest(candidate, self._shared_digest):
            return Principal(subject="shared", role="shared", allowed_apps=set(SHARED_APPS))
        return None

    def authorize_http(self, raw_token: Optional[str], method: str, path: str) -> Tuple[int, Dict[str, object]]:
        if not self.is_enabled():
            return 200, {"ok": True, "auth_bypassed": True}
        if path.startswith("/api/invest") and method.upper() not in ("GET", "HEAD", "OPTIONS"):
            return 405, {"ok": False, "error": "invest_read_only", "path": path}
        principal = self.authenticate(raw_token)
        if principal is None:
            return 401, {"ok": False, "error": "unauthorized", "path": path}
        if path in ADMIN_EXACT_PATHS or any(path.startswith(p) for p in ADMIN_PREFIXES):
            if principal.role != "admin":
                return 403, {"ok": False, "error": "forbidden_admin_only", "role": principal.role}
            return 200, {"ok": True, "role": principal.role}
        if principal.role == "admin":
            return 200, {"ok": True, "role": "admin"}
        # shared role: only music and shift
        if any(path.startswith(f"/api/{app}") or path.startswith(f"/{app}-app") for app in SHARED_APPS):
            return 200, {"ok": True, "role": "shared"}
        return 403, {"ok": False, "error": "forbidden_shared_scope", "role": principal.role}

    def authorize_ws(self, raw_token: Optional[str], channel: str = "music") -> Tuple[int, Dict[str, object]]:
        if not self.is_enabled():
            return 1000, {"ok": True, "auth_bypassed": True, "role": "bypass"}
        principal = self.authenticate(raw_token)
        if principal is None:
            return 4401, {"ok": False, "error": "unauthorized"}
        ch = (channel or "").strip().lower()
        if principal.role == "admin":
            return 1000, {"ok": True, "role": "admin", "channel": ch}
        if ch in SHARED_APPS:
            return 1000, {"ok": True, "role": "shared", "channel": ch}
        return 4403, {"ok": False, "error": "forbidden_channel", "channel": ch}


class RouterCompatShim:
    """Zero-downtime dispatcher between modular routers and legacy handler."""

    def __init__(
        self,
        legacy_handler: Optional[Callable[[str, str], Tuple[int, dict]]] = None,
        modular_handlers: Optional[Dict[str, Callable]] = None,
        env_flag_name: str = "ENABLE_MODULAR_ROUTERS",
        domain_flags: Optional[Dict[str, bool]] = None,
    ) -> None:
        self.legacy_handler = legacy_handler
        self.modular_handlers = modular_handlers or {}
        self.env_flag_name = env_flag_name
        self.domain_flags = domain_flags or {}

    def use_modular(self, domain: str) -> bool:
        if os.environ.get(self.env_flag_name, "1").strip() == "0":
            return False
        env_dom = os.environ.get(f"ENABLE_ROUTER_{domain.upper()}", "").strip()
        if env_dom == "0":
            return False
        return self.domain_flags.get(domain, True)

    def resolve_domain(self, path: str) -> Optional[str]:
        for prefix, domain in DOMAIN_PREFIXES:
            if path == prefix or path.startswith(prefix + "/"):
                return domain
        return None

    def dispatch_http(self, handler: object, method: str, path: str, query: dict) -> bool:
        """Dispatch through modular router if enabled; returns True if response was sent."""
        if path == "/api/invest" or path.startswith("/api/invest/"):
            if method.upper() not in ("GET", "HEAD", "OPTIONS"):
                if hasattr(handler, "_send_json"):
                    handler._send_json({"ok": False, "error": "invest_read_only", "path": path}, 405)
                    return True
        domain = self.resolve_domain(path)
        if domain and self.use_modular(domain) and domain in self.modular_handlers:
            try:
                if self.modular_handlers[domain](handler, method, path, query):
                    return True
            except Exception:
                # Fall back to legacy handler on unexpected modular error
                return False
        return False

    def dispatch(self, method: str, path: str) -> Tuple[int, dict]:
        """Pure-Python dispatch helper for contract/unit testing."""
        if path == "/api/invest" or path.startswith("/api/invest/"):
            if method.upper() not in ("GET", "HEAD", "OPTIONS"):
                return 405, {"ok": False, "error": "invest_read_only", "path": path}
        domain = self.resolve_domain(path)
        if domain and self.use_modular(domain) and domain in self.modular_handlers:
            return self.modular_handlers[domain](method, path)
        if self.legacy_handler is not None:
            return self.legacy_handler(method, path)
        return 404, {"ok": False, "error": "not_found", "path": path}
