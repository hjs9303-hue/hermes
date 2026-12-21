# 261221-MW-P0-01 (keyring_3, 2026-12-22) — 순수 함수 코어 (라이브 무변경)
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode
import re, hashlib, unicodedata

ALLOWED_RADIO_SCHEMES = ("https",)

def make_canonical_key(artist: str, title: str) -> str:
    """가수·제목 정규화 키(소문자·공백·괄호 부연·불용어 제거)."""
    def norm(x):
        x = unicodedata.normalize("NFKC", str(x or "")).lower()
        x = re.sub(r"\(.*?\)|\[.*?\]|feat\..*$|ft\..*$", " ", x)
        x = re.sub(r"[^0-9a-z가-힣]+", " ", x)
        return " ".join(x.split())
    a, t = norm(artist), norm(title)
    return (a + "|" + t).strip("|")

def strip_yt_query(url: str) -> str:
    """ytimg 썸네일 주소에서 sqp=/rs= 같은 서명 파라미터를 제거한다."""
    try:
        p = urlparse(url)
        if not (p.hostname or "").lower().endswith("ytimg.com"):
            return url
        q = [(k, v) for k, v in parse_qsl(p.query) if k not in ("sqp", "rs")]
        return urlunparse((p.scheme, p.netloc, p.path, "", urlencode(q), ""))
    except Exception:
        return url

def cover_candidates(url: str) -> list:
    """maxres → hqdefault → mqdefault 순 후보."""
    base = strip_yt_query(url)
    p = urlparse(base)
    if "ytimg.com" not in (p.hostname or "") or "/vi/" not in p.path:
        return [base]
    stem = p.path.rsplit("/", 1)[0]
    out = []
    for name in ("maxresdefault.jpg", "hqdefault.jpg", "mqdefault.jpg"):
        u = urlunparse((p.scheme, p.netloc, stem + "/" + name, "", "", ""))
        if u not in out:
            out.append(u)
    return out

def is_safe_radio_station(url: str, name: str = "") -> bool:
    """라디오 화이트리스트: 이름 비면 X, https 만, 사설/루프백 IP 차단."""
    if not str(name or "").strip():
        return False
    try:
        p = urlparse(str(url or "").strip())
    except Exception:
        return False
    if p.scheme not in ALLOWED_RADIO_SCHEMES or not p.hostname:
        return False
    h = p.hostname.lower()
    if h in ("localhost",) or h.endswith(".local"):
        return False
    if re.match(r"^(10\.|127\.|192\.168\.|169\.254\.|0\.)", h) or re.match(r"^172\.(1[6-9]|2\d|3[01])\.", h):
        return False
    if ":" in h and (h.startswith("fe80") or h == "::1"):
        return False
    return True

def uid_from_headers(headers: dict, fallback: str = "") -> str:
    """X-MW-UID 헤더에서 기기 UID. 영숫자·-·_ 32자만 허용."""
    for k, v in (headers or {}).items():
        if str(k).lower() == "x-mw-uid":
            val = str(v or "").strip()
            if re.fullmatch(r"[A-Za-z0-9_\-]{4,64}", val):
                return val
    return fallback

def cover_cache_keys(url: str):
    sha = hashlib.sha1(strip_yt_query(url).encode("utf-8")).hexdigest()
    return f"mw:cover:ok:{sha}", f"mw:cover:404:{sha}"
