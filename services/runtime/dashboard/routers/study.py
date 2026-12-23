"""Study domain router adapter (부교공 운전직 전용)."""


def handle(handler, method: str, path: str, query: dict) -> bool:
    if method.upper() == "GET":
        fn = getattr(handler, "route_study_get_api", None)
        if fn and fn(path, query):
            return True
    elif method.upper() == "POST":
        for name in ("route_study_post_audio", "route_study_post_app"):
            fn = getattr(handler, name, None)
            if fn and fn(path, query):
                return True
    return False
