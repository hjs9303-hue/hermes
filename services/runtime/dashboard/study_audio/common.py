"""study_audio.common — 공용 도우미(응답·인증·이름 정리)

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from pathlib import Path
import hashlib
import json
import re
import time
import unicodedata
import urllib.request
def _qval(query, key):
    v = (query or {}).get(key)
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    return str(v or "")


def _usable(p: Path) -> bool:
    n = p.name
    if n.startswith(".") or ".part" in n or ".cut" in n:
        return False
    try:
        return p.suffix.lower() in AUDIO_EXT and p.stat().st_size > 20000
    except OSError:
        return False


def _track_id(scope, path: Path):
    import hashlib
    h = hashlib.md5(str(path).encode("utf-8")).hexdigest()[:10]
    return "%s:%s" % (scope, h)


def _safe_name(name: str) -> str:
    name = urllib.parse.unquote(name or "").strip().replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f<>:\"|?*]", "", name).strip().lstrip(".")
    if not name:
        name = "track-%d.mp3" % int(time.time())
    if Path(name).suffix.lower() not in AUDIO_EXT:
        name += ".mp3"
    return name[:120]


def _walk_audio(root: Path, depth: int):
    """하위 폴더까지 훑되 숨김·캐시 폴더는 건너뛰어요."""
    stack = [(root, 0)]
    while stack:
        d, lv = stack.pop()
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for p in entries:
            if p.name.startswith(".") or p.name in ("cache", "_trash"):
                continue
            try:
                if p.is_dir():
                    if lv < depth:
                        stack.append((p, lv + 1))
                    continue
            except OSError:
                continue
            if _usable(p):
                yield p


def _send_json(h, obj, code=200):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    gz = False
    try:
        accept = (h.headers.get("Accept-Encoding") or "") if hasattr(h, "headers") else ""
    except Exception:
        accept = ""
    if len(data) > 1024 and "gzip" in accept:
        import gzip as _gzip
        data = _gzip.compress(data, compresslevel=6)
        gz = True
    h.send_response(code)
    h.send_header("Content-Type", "application/json; charset=utf-8")
    if gz:
        h.send_header("Content-Encoding", "gzip")
        h.send_header("Vary", "Accept-Encoding")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    h.end_headers()
    try:
        h.wfile.write(data)
    except (BrokenPipeError, ConnectionResetError):
        pass


def _same_origin(h):
    try:
        origin = urllib.parse.urlparse(h.headers.get("Origin", ""))
        return bool(origin.netloc) and origin.netloc == h.headers.get("Host") and origin.scheme in {"http", "https"}
    except Exception:  # noqa: BLE001
        return False


def _same_site(h):
    """앱 화면에서 온 요청인지 (261213-183 후속: 무인증 상태변경 GET 차단).

    쿠키·토큰이 없는 GET 도 화면에서 부르는 것과 바깥에서 부르는 것을 가른다.
    통과 조건(하나면 됨): 관리자/공부방 세션 · 같은 출처 Origin ·
    Referer 호스트 일치 · Sec-Fetch-Site: same-origin.
    """
    try:
        if _mw_admin_ok(h):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        if h._study_app_session_ok():
            return True
    except Exception:  # noqa: BLE001
        pass
    if _same_origin(h):
        return True
    try:
        host = (h.headers.get("Host") or "").strip().lower()
        ref = urllib.parse.urlparse(h.headers.get("Referer") or "")
        if host and ref.netloc and ref.netloc.lower() == host:
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        if (h.headers.get("Sec-Fetch-Site") or "").strip().lower() in ("same-origin", "same-site"):
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _authed(h):
    """공부방 세션(sa 쿠키) 또는 같은 출처 요청만 쓰기 허용."""
    try:
        if h._study_app_session_ok():
            return True
    except Exception:  # noqa: BLE001
        pass
    return _same_origin(h)


def _ytm_client():
    from ytmusicapi import YTMusic
    return YTMusic()


def _thumb_pick(thumbs):
    best = ""
    best_w = -1
    for t in (thumbs or []):
        u = t.get("url") or ""
        w = int(t.get("width") or 0)
        if u and w >= best_w:
            best, best_w = u, w
    return best


def _is_generic_avatar(url):
    return "artist_avatar" in (url or "")


def _has_hangul(s):
    return bool(re.search(r"[가-힣]", s or ""))


def _norm_name(s):
    try:
        s = "".join(c for c in unicodedata.normalize("NFKD", str(s or ""))
                    if not unicodedata.combining(c))
        s = unicodedata.normalize("NFC", s)  # 한글 자모를 다시 합쳐요.
    except Exception:
        s = str(s or "")
    return re.sub(r"[^0-9a-z가-힣]+", "", s.lower())


def _short_ko(text):
    # 소개를 350자 안으로 줄여요. (문장 끝에서 끊어요.)
    text = (text or "").strip()
    if len(text) <= 350:
        return text
    cut = text[:350]
    for mark in ("다. ", "요. ", ". ", "。"):
        idx = cut.rfind(mark)
        if idx > 120:
            return cut[:idx + len(mark)].strip()
    return cut.strip() + "…"
