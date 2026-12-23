"""출퇴근용 '오늘의 3분 AI·투자·가족 요약' 한 장 뷰(/brief) API 모듈 (261223-BRIEF-001).

- 0토큰 로컬 파일·DB 읽기 전용 집계 (외부 LLM 호출 없음, 기존 파일 수정·삭제 없음: delete=0).
- 개별 섹션 실패 시 해당 섹션만 '미확인'으로 격리해 전체 응답이 죽지 않도록 한다.
- 15초 메모리 캐시로 반복 새로고침에도 빠르게 응답한다.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
DASHBOARD_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = DASHBOARD_DIR / "data"
ZERO_DIR = HOME / ".hermes" / "data" / "zero_reports"
RESEARCH_DB = HOME / ".hermes" / "data" / "research.db"
YT_INDEX_FILE = HOME / "news-pipe" / "yt_index.json"
YT_ARCHIVE_INDEX = HOME / ".hermes" / "data" / "youtube_archive" / "00_INDEX.json"

_LOCK = threading.Lock()
_CACHE = {"ts": 0.0, "data": None}
_CACHE_TTL = 15.0


def _read_json(path: Path) -> dict | list | None:
    try:
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


def _read_text(path: Path, limit: int = 16000) -> str:
    try:
        if not path.is_file():
            return ""
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except Exception:
        return ""


def _load_shift() -> dict:
    raw = _read_json(DATA_DIR / "shift_morning.json")
    if not isinstance(raw, dict):
        return {"ok": False, "status": "미확인", "offices": {}}
    offices = raw.get("offices") or {}
    out_offices = {}
    for key in ("gwangan", "nopo"):
        off = offices.get(key)
        if not isinstance(off, dict):
            continue
        today = off.get("today") or {}
        nxt = off.get("next_work") or {}
        out_offices[key] = {
            "name": off.get("name") or key,
            "text": today.get("text") or "미확인",
            "badge": today.get("badge") or "",
            "type": today.get("type") or "",
            "next_work": f"{nxt.get('date', '')} ({nxt.get('dow', '')}) {nxt.get('label', '')}".strip() if nxt else "미확인",
        }
    return {
        "ok": bool(out_offices),
        "generated_at": raw.get("generated_at") or "미확인",
        "offices": out_offices,
    }


def _calc_dday(date_str: str, today_str: str) -> str:
    if not date_str or len(date_str) < 10:
        return ""
    try:
        t = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
        base = datetime.strptime(today_str[:10], "%Y-%m-%d").date()
        diff = (t - base).days
        if diff == 0:
            return "D-Day"
        return f"D-{diff}" if diff > 0 else f"D+{abs(diff)}"
    except Exception:
        return ""


def _load_google_family_events(today_str: str) -> tuple[bool, str, list[dict]]:
    token_path = HOME / ".hermes" / "google_token.json"
    if not token_path.is_file():
        return False, "미연결 (OAuth 토큰 없음)", []
    try:
        import sys
        hermes_mod_dir = str(HOME / ".hermes" / "scripts" / "hermes")
        if hermes_mod_dir not in sys.path:
            sys.path.insert(0, hermes_mod_dir)
        from calendar_feature import GoogleCalendarClient

        base_dt = datetime.strptime(today_str[:10], "%Y-%m-%d").replace(tzinfo=KST)
        end_dt = base_dt + timedelta(days=90)
        events = GoogleCalendarClient(token_path=token_path).list_events(base_dt, end_dt)
        out = []
        for ev in events:
            if not isinstance(ev, dict):
                continue
            start = ev.get("start") or {}
            raw_date = str(start.get("date") or start.get("dateTime") or "")[:10]
            if not raw_date:
                continue
            summary = str(ev.get("summary") or "(제목 없음)")[:60]
            out.append({
                "tab": "gcal",
                "title": summary,
                "date": raw_date,
                "dday": _calc_dday(raw_date, today_str),
                "source": "google_calendar",
            })
        return True, "연결됨", out
    except Exception:
        return False, "연결 확인 필요", []


def _load_family(today_str: str) -> dict:
    raw = _read_json(DATA_DIR / "life_items.json")
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        items = []
    upcoming = []
    for it in items:
        if not isinstance(it, dict):
            continue
        if it.get("done"):
            continue
        d = str(it.get("date") or "")
        if not d or d >= today_str:
            upcoming.append({
                "tab": it.get("tab") or "family",
                "title": str(it.get("title") or it.get("text") or "일정")[:60],
                "date": d or "상시",
                "dday": _calc_dday(d, today_str),
                "source": "life_items",
            })

    gcal_ok, gcal_status, gcal_items = _load_google_family_events(today_str)
    upcoming.extend(gcal_items)
    upcoming.sort(key=lambda x: x["date"])
    return {
        "ok": True,
        "calendar_connected": gcal_ok,
        "calendar_status": gcal_status,
        "count": len(upcoming),
        "items": upcoming[:5],
        "updated": (raw.get("updated") if isinstance(raw, dict) else None) or "미확인",
    }


def _load_invest() -> dict:
    brief_data = None
    try:
        from routes.investment import _invest_today_brief
        brief_data = _invest_today_brief()
    except Exception:
        brief_data = None

    guide = _read_json(DATA_DIR / "invest_daily_guide.json")
    if not isinstance(guide, dict):
        guide = {}

    morning = (brief_data or {}).get("morning") or (brief_data or {}).get("premarket") or {}
    inf = guide.get("infinite_buy") if isinstance(guide.get("infinite_buy"), dict) else {}
    vr = guide.get("vr") if isinstance(guide.get("vr"), dict) else {}

    tqqq_close = guide.get("close")
    tqqq_chg = guide.get("change_pct")
    tqqq_line = "미확인"
    if tqqq_close is not None:
        chg_txt = f"{tqqq_chg:+.2f}%" if isinstance(tqqq_chg, (int, float)) else ""
        tqqq_line = f"TQQQ ${tqqq_close} ({chg_txt})".strip()

    return {
        "ok": bool(morning or guide),
        "title": morning.get("title") or "투자 1분 브리프",
        "date": morning.get("date") or guide.get("data_as_of") or "미확인",
        "summary": (morning.get("summary") or [])[:3],
        "tqqq_line": tqqq_line,
        "infinite_action": inf.get("action") or "미확인",
        "infinite_reason": str(inf.get("reason") or "")[:80],
        "vr_action": vr.get("action") or "미확인",
        "rows_count": len(morning.get("rows") or []),
    }


def _load_channels() -> dict:
    # 1) 유튜브 색인
    yt_raw = _read_json(YT_INDEX_FILE)
    yt_items = (yt_raw.get("items") if isinstance(yt_raw, dict) else None) or []
    yt_live = [i for i in yt_items if isinstance(i, dict) and not i.get("archived")]
    yt_latest = [
        {
            "title": str(i.get("title") or "")[:55],
            "channel": str(i.get("channel") or "")[:24],
            "created_at": str(i.get("created_at") or "")[:10],
        }
        for i in yt_live[:3]
    ]

    # 2) 소셜·네이버 카페·텔레그램 39채널 합의충돌 요약
    social_md = _read_text(ZERO_DIR / "social_compound" / "00_신규글_교과서_합의충돌_요약.md")
    social_sources = ""
    social_rows = []
    for ln in social_md.splitlines():
        s = ln.strip()
        if s.startswith("- 수집 소스:"):
            social_sources = s.replace("- 수집 소스:", "").strip()
        elif s.startswith("|") and not s.startswith("| 키워드") and not set(s.replace("|", "").strip()) <= set("-: "):
            cols = [c.strip() for c in s.strip("|").split("|")]
            if len(cols) >= 6:
                social_rows.append({
                    "keyword": cols[0],
                    "tg_count": cols[2].split("·")[0].strip() if "·" in cols[2] else cols[2][:20],
                    "verdict": cols[5],
                })

    # 3) 텔레그램/뉴스 일일 요약 파일
    tg39_awake = (ZERO_DIR / "tg39" / "02_AWAKE_신고가_TOP20.md").is_file()
    tg39_bareun = (ZERO_DIR / "tg39" / "01_바른투자_매매성적표.md").is_file()

    return {
        "ok": True,
        "youtube_count": len(yt_live),
        "youtube_total": len(yt_items),
        "youtube_latest": yt_latest,
        "social_sources": social_sources or "미확인",
        "social_keywords": social_rows[:5],
        "tg39_ready": tg39_awake or tg39_bareun,
    }


def _load_research(today_str: str) -> dict:
    if not RESEARCH_DB.is_file():
        return {"ok": False, "total": 0, "confirmed": 0, "today": 0, "recent": []}
    conn = None
    try:
        conn = sqlite3.connect(f"file:{RESEARCH_DB}?mode=ro", uri=True, timeout=2.0)
        cur = conn.cursor()
        total = cur.execute("SELECT COUNT(*) FROM observation").fetchone()[0]
        confirmed = cur.execute("SELECT COUNT(*) FROM observation WHERE verdict='confirmed'").fetchone()[0]
        today_cnt = cur.execute(
            "SELECT COUNT(*) FROM observation WHERE substr(ts, 1, 10) = ?", (today_str,)
        ).fetchone()[0]
        rows = cur.execute(
            "SELECT o.ts, COALESCE(o.agent, 'unknown'), s.key, o.claim "
            "FROM observation o JOIN subject s ON s.id = o.subject_id "
            "ORDER BY o.id DESC LIMIT 4"
        ).fetchall()
        recent = []
        for ts, agent, key, claim in rows:
            clean_claim = re.sub(r"\s+", " ", str(claim or "")).strip()
            recent.append({
                "ts": str(ts or "")[:16].replace("T", " "),
                "agent": str(agent or "unknown")[:16],
                "key": str(key or "")[:40],
                "claim": clean_claim[:90] + ("…" if len(clean_claim) > 90 else ""),
            })
        return {
            "ok": True,
            "total": int(total),
            "confirmed": int(confirmed),
            "today": int(today_cnt),
            "recent": recent,
        }
    except Exception:
        return {"ok": False, "total": 0, "confirmed": 0, "today": 0, "recent": []}
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _load_life_combo() -> dict:
    md = _read_text(ZERO_DIR / "00_아침_생활합본_최신.md", limit=2000)
    lines = []
    for ln in md.splitlines():
        s = ln.strip()
        if s.startswith("- "):
            lines.append(s[2:].replace("**", ""))
    return {
        "ok": bool(lines),
        "lines": lines[:4],
    }


def build_brief_summary(force_refresh: bool = False) -> dict:
    now = datetime.now(KST)
    now_ts = time.time()
    with _LOCK:
        cached = _CACHE.get("data")
        if not force_refresh and cached and (now_ts - float(_CACHE.get("ts") or 0.0)) < _CACHE_TTL:
            return cached

    today_str = now.strftime("%Y-%m-%d")
    payload = {
        "ok": True,
        "today": today_str,
        "weekday": ["월", "화", "수", "목", "금", "토", "일"][now.weekday()],
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "shift": _load_shift(),
        "family": _load_family(today_str),
        "invest": _load_invest(),
        "channels": _load_channels(),
        "research": _load_research(today_str),
        "life_combo": _load_life_combo(),
    }
    with _LOCK:
        _CACHE["ts"] = now_ts
        _CACHE["data"] = payload
    return payload
