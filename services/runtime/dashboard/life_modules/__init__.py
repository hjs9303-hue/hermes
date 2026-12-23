"""생활앱 모듈 자동 로더 (티켓 261217-9932).

왜 이렇게 만들었나
- 지우님 지시(#37180): 기능별 카드를 `life_modules/*.py` 로 나누고, 코어(server.py·collab.html)는
  '탭 껍데기 + 자동 로더'만 둔다. 새 생활·운동 기능은 **파일 하나 추가**로 끝나야 한다.
- 그래서 이 폴더의 `*.py`(밑줄로 시작하는 파일 제외)를 자동으로 찾아 import 하고,
  각 모듈의 META(dict)와 collect() -> dict 결과를 카드로 묶어 돌려준다.
- 모듈 하나가 늦거나 터져도 나머지 카드는 그대로 뜬다(4초 제한 + 모듈별 격리).

모듈 파일이 지켜야 할 약속
    META = {"id": "attendance_money", "title": "오늘 적립·출석", "icon": "💰",
            "order": 10, "desc": "출석체크·적립금·만료 알림"}
    def collect() -> dict:
        return _base.result("ok|warn|unknown", "한 줄 제목",
                            facts=[_base.fact("라벨", "값", "ok|warn|unknown|error")],
                            items=[_base.item("할 일", "warn", "설명")],
                            links=[_base.link("화면 열기", "/aptech.html")],
                            note="자료 기준·한계", source="읽은 파일", data_at="2026-12-17T21:00:00+09:00")
"""
from __future__ import annotations

import importlib.util
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from pathlib import Path

from . import _base

PKG_DIR = Path(__file__).resolve().parent
PKG_NAME = __name__
CACHE_TTL = 20.0
MODULE_TIMEOUT = 4.0

_LOCK = threading.Lock()
_CACHE = {"ts": 0.0, "data": None}
_MTIME = {}          # 모듈 이름 → 마지막으로 읽은 파일 시각(고친 파일은 다시 읽는다)


def _discover():
    """[(모듈이름, 파일경로)] — 이름순."""
    out = []
    for p in sorted(PKG_DIR.glob("*.py")):
        if p.name.startswith("_") or p.name == "__init__.py":
            continue
        out.append((p.stem, p))
    return out


def _load(name, path):
    modname = "%s.%s" % (PKG_NAME, name)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    mod = sys.modules.get(modname)
    if mod is not None:
        if _MTIME.get(modname, 0.0) >= mtime:
            return mod
        # 파일을 고쳤으면 서버를 다시 켜지 않아도 새 코드로 읽는다
        try:
            mod = importlib.reload(mod)
            _MTIME[modname] = mtime
            return mod
        except Exception:  # noqa: BLE001
            sys.modules.pop(modname, None)
    spec = importlib.util.spec_from_file_location(modname, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError("모듈을 열지 못했어요: %s" % path.name)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(modname, None)
        raise
    _MTIME[modname] = mtime
    return mod


def _error_card(name, path, err):
    reason = str(err).strip().splitlines()[0][:160] if str(err).strip() else err.__class__.__name__
    return {"id": name, "title": name, "icon": "⚠️", "order": 99, "desc": "",
            "state": "error", "headline": "이 모듈을 읽지 못했어요",
            "facts": [], "items": [_base.item(reason, "error", path.name)],
            "links": [], "note": "고친 뒤 새로고침하면 다시 읽습니다.", "source": "", "data_at": ""}


def _collect_one(name, path):
    try:
        mod = _load(name, path)
        meta = dict(getattr(mod, "META", {}) or {})
        fn = getattr(mod, "collect", None)
        if not callable(fn):
            raise RuntimeError("collect() 함수가 없어요")
        card = dict(fn() or {})
        out = {"id": str(meta.get("id") or name),
               "title": str(meta.get("title") or name),
               "icon": str(meta.get("icon") or "•"),
               "desc": str(meta.get("desc") or ""),
               "order": meta.get("order", 50)}
        out.update(card)
        out.setdefault("state", "ok")
        for key in ("facts", "items", "links"):
            if not isinstance(out.get(key), list):
                out[key] = []
        for key in ("headline", "note", "source", "data_at"):
            if out.get(key) is None:
                out[key] = ""
        return out
    except Exception as e:  # noqa: BLE001 — 모듈 격리
        return _error_card(name, path, e)


def catalog():
    """지금 자동으로 잡히는 모듈 파일 목록."""
    return [{"id": n, "file": p.name} for n, p in _discover()]


def collect_all(fresh=False):
    with _LOCK:
        data = _CACHE["data"]
        if not fresh and data is not None and (time.time() - _CACHE["ts"]) < CACHE_TTL:
            return data
    pairs = _discover()
    cards = []
    if pairs:
        ex = ThreadPoolExecutor(max_workers=min(6, len(pairs)))
        try:
            futs = [(ex.submit(_collect_one, n, p), n, p) for n, p in pairs]
            for fut, n, p in futs:
                try:
                    cards.append(fut.result(timeout=MODULE_TIMEOUT))
                except FuturesTimeout:
                    cards.append(_error_card(n, p, RuntimeError("4초 안에 답이 없어요(자료가 느려요)")))
                except Exception as e:  # noqa: BLE001
                    cards.append(_error_card(n, p, e))
        finally:
            # 느린 모듈이 남아 있어도 화면을 붙잡지 않는다(기다리지 않음)
            ex.shutdown(wait=False)
    cards.sort(key=lambda c: (c.get("order", 50), str(c.get("title") or "")))
    payload = {"ok": True, "generated_at": _base.iso(), "ttl_seconds": CACHE_TTL,
               "count": len(cards), "modules": cards,
               "more": "life_modules 폴더에 파일 하나를 더 넣으면 이 화면에 카드가 함께 뜹니다."}
    with _LOCK:
        _CACHE["ts"] = time.time()
        _CACHE["data"] = payload
    return payload


def collect_one(mid, fresh=False):
    want = str(mid or "").strip()
    if not want:
        return None
    data = collect_all(fresh=fresh)
    for card in data.get("modules") or []:
        if str(card.get("id")) == want:
            return card
    return None


__all__ = ["catalog", "collect_all", "collect_one", "CACHE_TTL"]
