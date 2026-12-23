"""Watch domain router adapter (관제/헬스/상태)."""


def handle(handler, method: str, path: str, query: dict) -> bool:
    if method.upper() == "GET":
        for name in ("route_system_get_health", "route_system_get_summary"):
            fn = getattr(handler, name, None)
            if fn and fn(path, query):
                return True
    return False
