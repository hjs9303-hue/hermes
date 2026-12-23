"""Brief domain router adapter (브리핑)."""


def handle(handler, method: str, path: str, query: dict) -> bool:
    if method.upper() == "GET":
        fn = getattr(handler, "route_legacy_get_get", None)
        if fn and fn(path, query):
            return True
    return False
