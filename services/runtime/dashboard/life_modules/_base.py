"""생활앱 모듈 공통 도구 (티켓 261217-9932).

정직 원칙
- 실제 파일·DB·HTTP 에서 읽은 값만 숫자로 보여준다.
- 자료가 없으면 '없음 / 확인 필요 / 미연동'으로 적고 값을 지어내지 않는다.
- 각 모듈은 이 파일의 도우미만 쓰고 다른 모듈을 직접 부르지 않는다(모듈 하나가 죽어도 나머지는 산다).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
DASH = Path(__file__).resolve().parent.parent          # dashboard 디렉터리
DASHBOARD_URL = "http://127.0.0.1:8082"

# 실제 자료가 있는 자리 (NAS 우선, 없으면 로컬 폴백)
NAS_ROOT = Path("/mnt/nas_10tb/hermes")
APTECH_DIRS = (NAS_ROOT / "99_시스템_운영_백업" / "aptech",
               Path.home() / ".hermes" / "runtime" / "state" / "aptech")


def now():
    return datetime.now(KST)


def iso(dt=None):
    return (dt or now()).isoformat(timespec="seconds")


def read_json(path, default=None):
    """(값, 파일수정시각) 을 돌려준다. 읽지 못하면 (default, None)."""
    p = Path(path)
    try:
        raw = p.read_text(encoding="utf-8")
        val = json.loads(raw)
    except Exception:
        return default, None
    try:
        at = datetime.fromtimestamp(p.stat().st_mtime, KST)
    except OSError:
        at = None
    return val, at


def file_info(path):
    """파일 실물 확인. 없으면 None."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    if not p.is_file():
        return None
    return {"path": str(p), "bytes": st.st_size,
            "mtime": datetime.fromtimestamp(st.st_mtime, KST).isoformat(timespec="seconds")}


def human_bytes(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d%s" % (n, unit)) if unit == "B" else ("%.1f%s" % (n, unit))
        n /= 1024.0
    return "?"


def parse_dt(value):
    """'2026-12-17T10:45:58+09:00' · '2026-12-17 10:45' 같은 값을 KST datetime 으로."""
    s = str(value or "").strip()
    if not s:
        return None
    s = s.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        try:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def ago(value):
    """'3일 전' 처럼 사람 말로."""
    dt = parse_dt(value) if not isinstance(value, datetime) else value
    if dt is None:
        return "시각 모름"
    sec = (now() - dt).total_seconds()
    if sec < 0:
        return "예정"
    if sec < 90:
        return "방금"
    if sec < 3600:
        return "%d분 전" % int(sec // 60)
    if sec < 86400:
        return "%d시간 전" % int(sec // 3600)
    days = int(sec // 86400)
    if days < 31:
        return "%d일 전" % days
    return "%d개월 전" % int(days // 30)


def parse_date(value):
    dt = parse_dt(value)
    return dt.date() if dt else None


def dday(value):
    """남은 날짜(오늘=0, 지남=음수). 날짜를 못 읽으면 None."""
    d = parse_date(value)
    if d is None:
        return None
    return (d - now().date()).days


def dday_text(days):
    if days is None:
        return "날짜 미확인"
    if days == 0:
        return "오늘"
    if days > 0:
        return "D-%d" % days
    return "%d일 지남" % abs(days)


def http_status(path, timeout=1.0):
    """같은 서버(127.0.0.1:8082)에 실제로 요청해 본다. 응답 없으면 None."""
    try:
        req = urllib.request.Request(DASHBOARD_URL + path, method="GET",
                                     headers={"User-Agent": "life-modules/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def fact(label, value, state="", hint=""):
    return {"label": str(label), "value": str(value), "state": str(state or ""), "hint": str(hint or "")}


def item(text, state="", meta="", href=""):
    return {"text": str(text), "state": str(state or ""), "meta": str(meta or ""), "href": str(href or "")}


def link(label, href, hint=""):
    return {"label": str(label), "href": str(href), "hint": str(hint or "")}


def result(state, headline, facts=None, items=None, links=None, note="", source="", data_at=""):
    """모듈 collect() 반환값. 모자란 칸은 로더가 채운다."""
    return {"state": state, "headline": headline,
            "facts": facts or [], "items": items or [], "links": links or [],
            "note": note, "source": source, "data_at": data_at}
