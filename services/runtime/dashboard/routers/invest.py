"""Invest domain router adapter (READ_ONLY enforced)."""


def handle(handler, method: str, path: str, query: dict) -> bool:
    if method.upper() not in ("GET", "HEAD", "OPTIONS"):
        if hasattr(handler, "_send_json"):
            handler._send_json({"ok": False, "error": "invest_read_only", "path": path}, 405)
            return True
    fn = getattr(handler, "route_investment_get_get", None)
    if fn and fn(path, query):
        return True
    return False
