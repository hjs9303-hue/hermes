"""Music domain router adapter (공용앱)."""


def handle(handler, method: str, path: str, query: dict) -> bool:
    if method.upper() == "GET":
        fn = getattr(handler, "route_music_get_get", None)
        if fn and fn(path, query):
            return True
    elif method.upper() == "POST":
        fn = getattr(handler, "route_music_post_post", None)
        if fn and fn(path, query):
            return True
    return False
