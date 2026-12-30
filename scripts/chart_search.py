"""Canonical chart search and persistent UI state for every Hermes bot."""
from __future__ import annotations
import fcntl
import time
import json, os, re
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "data" / "master_ticker_map.json"
# 261227 슬롯3 연비2차: 같은 내용의 슬림본(-40%)이 있으면 그것을 읽는다. 롤백: INVEST_SLIM_JSON_V1=0.
_SLIM_MAP = ROOT / "data" / "master_ticker_map_slim.json"
try:
    if (os.environ.get("INVEST_SLIM_JSON_V1", "1").strip().lower() not in ("0", "false", "off", "no", "")
            and _SLIM_MAP.is_file() and _SLIM_MAP.stat().st_mtime >= MAP.stat().st_mtime):
        MAP = _SLIM_MAP
except OSError:
    pass
STATE = ROOT / "data" / "chart_state.json"
CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_index = None
_LOCK = Lock()


def scope_key(profile: str, platform: str, chat_id: str | int) -> str:
    profile_name = str(profile or "").strip()
    platform_name = str(platform or "").strip().casefold()
    chat = str(chat_id or "").strip()
    if not profile_name or not platform_name or not chat:
        raise ValueError("chart state scope requires profile, platform, and chat_id")
    return f"chart:v2:{profile_name}:{platform_name}:{chat}"


@contextmanager
def _state_lock() -> Iterator[None]:
    lock_path = STATE.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

def _norm(v: str) -> str: return re.sub(r"[\s\-_.(),]", "", v).casefold()
def _cho(v: str) -> str: return "".join(CHO[(ord(c)-0xAC00)//588] if 0xAC00 <= ord(c) <= 0xD7A3 else c for c in v)
def _load_state() -> dict[str, Any]:
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {"version": 1, "search_chats": [], "recent_searches": [], "recent_analysis": [], "favorites": []}
def _save(s: dict[str, Any]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True); tmp=STATE.with_suffix(f'.{os.getpid()}.tmp'); tmp.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(STATE)
def set_search_pending(chat: str, enabled: bool) -> None:
    with _state_lock():
        s=_load_state(); rows=set(map(str,s.get("search_chats",[]))); (rows.add(str(chat)) if enabled else rows.discard(str(chat))); s["search_chats"]=sorted(rows); _save(s)
def search_pending(chat: str) -> bool: return str(chat) in set(map(str,_load_state().get("search_chats",[])))
def record_search(query: str) -> None:
    with _state_lock():
        s=_load_state(); q=query.strip(); s["recent_searches"]=[q]+[x for x in s.get("recent_searches",[]) if x!=q]; s["recent_searches"]=s["recent_searches"][:10]; _save(s)

def recent_searches() -> list[str]:
    return [str(item) for item in _load_state().get("recent_searches", [])][:10]

def recent_analysis() -> list[tuple[str, str]]:
    return _pairs(_load_state().get("recent_analysis", []))

def record_analysis(name: str, ticker: str) -> None:
    with _state_lock():
        s = _load_state(); symbol = ticker.upper()
        rows = [(saved_name, saved_ticker) for saved_name, saved_ticker in _pairs(s.get("recent_analysis", [])) if saved_ticker.upper() != symbol]
        s["recent_analysis"] = [[name, symbol], *[[saved_name, saved_ticker] for saved_name, saved_ticker in rows]][:10]
        _save(s)

def favorites() -> list[tuple[str, str]]:
    return _pairs(_load_state().get("favorites", []))

def toggle_favorite(ticker: str, name: str | None = None) -> bool:
    with _state_lock():
        s = _load_state(); symbol = ticker.upper(); rows = _pairs(s.get("favorites", []))
        if any(saved_ticker.upper() == symbol for _, saved_ticker in rows):
            s["favorites"] = [[saved_name, saved_ticker] for saved_name, saved_ticker in rows if saved_ticker.upper() != symbol]
            _save(s); return False
        s["favorites"] = [[name or symbol, symbol], *[[saved_name, saved_ticker] for saved_name, saved_ticker in rows]][:20]
        _save(s); return True

def _pairs(value: Any) -> list[tuple[str, str]]:
    return [(str(row[0]), str(row[1])) for row in value if isinstance(row, (list, tuple)) and len(row) == 2]


def _has_hangul(value: str) -> bool:
    return any("가" <= char <= "힣" for char in value)


class LookupResult(list):
    """List-compatible result. Inspect .status before interpreting an empty list."""

    def __init__(self, rows=(), *, status=None):
        super().__init__(rows)
        self.status = status or ("FOUND" if self else "NOT_FOUND")


_index_version = None
_index_lock = Lock()


def _build_index():
    d=json.loads(MAP.read_text(encoding='utf-8'))
    if not isinstance(d, dict) or not any(k in d for k in ("alias_to_ticker", "ticker_to_english")):
        raise ValueError("missing search map")
    names=d.get('ticker_to_korean', {})
    english_names=d.get('ticker_to_english', {})
    index=[(_norm(str(a)), str(a), str(names.get(str(t).upper()) or a), str(t).upper())
            for a, t in d.get('alias_to_ticker', {}).items()]
    # The alias map contains tickers and selected short aliases. Add
    # every downloaded full English company name as a search key.
    # A verified Korean name stays as the result label when present.
    for ticker, english_name in english_names.items():
        symbol=str(ticker).upper()
        english=str(english_name).strip()
        korean=str(names.get(symbol, "")).strip()
        label=korean if _has_hangul(korean) else english
        if english and symbol:
            index.append((_norm(english), english, label, symbol))
    return index


def candidates(query: str, limit: int=8, *, max_age_s=None) -> list[tuple[str,str]]:
    """Optional caller freshness budget in seconds. Failed loads are retryable."""
    global _index, _index_version
    enabled = os.getenv("CHART_SEARCH_STATUS_V1", "1") != "0"
    try:
        with _index_lock:
            info = MAP.stat()
            version = (MAP, info.st_ino, info.st_mtime_ns, info.st_size)
            if enabled and max_age_s is not None and time.time() - info.st_mtime > max_age_s:
                return LookupResult(status="STALE")
            if _index is None or version != _index_version:
                index = _build_index()
                _index, _index_version = index, version
            index = _index
    except (OSError, ValueError, TypeError, AttributeError):
        return LookupResult(status="ERROR") if enabled else []
    n=_norm(query); found={}
    for alias,raw,label,ticker in index:
        label_norm = _norm(label); initials = _cho(label_norm)
        if n == ticker.casefold(): score = 0
        elif ticker.casefold().startswith(n): score = 1
        elif n == label_norm: score = 2
        elif label_norm.startswith(n) or alias.startswith(n): score = 3
        elif all(c in CHO for c in n) and initials.startswith(n): score = 4
        elif n in label_norm or n in alias or n in ticker.casefold() or (all(c in CHO for c in n) and n in initials): score = 5
        else: continue
        chosen = label if score == 4 or n in label_norm else raw
        prior = found.get(ticker)
        if prior is None or (score, _norm(chosen)) < (prior[0], _norm(prior[1])):
            found[ticker] = (score, chosen)
    rows = [(name, ticker) for ticker, (_, name) in sorted(found.items(), key=lambda item: (item[1][0], _norm(item[1][1]), item[0]))[:limit]]
    return LookupResult(rows) if enabled else rows
