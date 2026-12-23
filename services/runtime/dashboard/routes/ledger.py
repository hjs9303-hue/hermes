"""routes/ledger.py — 협업 통합 업무 장부 (261217-ORG07).

GET /api/ticket-ledger → 대기·진행·검토·완료·실패 다섯 칸의 건수와 목록,
중복 차단·회수 기록까지 한 곳에서 센다. 숫자는 모두 SQLite(state/tickets_wal.db)와
큐 폴더에서 직접 세며, 어디서 셌는지 source 를 함께 붙인다.
읽기 전용, LLM 토큰 0, 6초 캐시.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

HOME = Path.home()
QUEUE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
WAL = HOME / ".hermes" / "state" / "tickets_wal.db"
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")

_CACHE = {"ts": 0.0, "data": None}
_LOCK = threading.Lock()
TTL = 8.0
MAX_ITEMS = 40


def _fm(head: str, key: str) -> str:
    m = re.search(rf"^{key}:\s*\"?([^\"\n]*)\"?\s*$", head, re.M)
    return m.group(1).strip() if m else ""


def _title_from_file(fname: str) -> str:
    base = os.path.basename(fname)
    if base.endswith(".md"):
        base = base[:-3]
    t = re.sub(r"^(auto_)?", "", base)
    t = re.sub(r"^[0-9A-Za-z]{4,12}[-_]", "", t)
    return t.replace("_", " ")[:120]


def _count_dir(pat: str, recursive: bool = False) -> int:
    try:
        return len([p for p in glob.glob(pat, recursive=recursive) if ".bak" not in os.path.basename(p)])
    except Exception:
        return 0


def _dup_blocks():
    """입구 거름망에서 같은 제목 중복으로 막힌 건수 (제안함/근거없음_*.md)."""
    total = 0
    dup = 0
    try:
        for f in glob.glob(str(QUEUE / "제안함" / "근거없음_*.md")):
            try:
                text = Path(f).read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for m in re.finditer(r"^- 사유:\s*(.+)$", text, re.M):
                total += 1
                if "같은 제목" in m.group(1) or "중복" in m.group(1):
                    dup += 1
    except Exception:
        pass
    return dup, total


def _reaped_events():
    """events.jsonl 에서 '회수'가 적힌 이벤트 수 / 중복 언급 수 (가벼운 한 바퀴)."""
    reaped = 0
    dup = 0
    try:
        with EVENTS.open("r", encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                if "회수" in ln:
                    reaped += 1
                if "중복" in ln and ("차단" in ln or "거절" in ln or "거름망" in ln):
                    dup += 1
    except Exception:
        pass
    return reaped, dup


_DONE_CACHE_FILE = HOME / ".hermes" / "state" / "ledger_scan_cache.json"
_DONE_CACHE = {"sig": None, "data": None}


def _done_scan():
    """완료 폴더 지문이 같으면 캐시, 다르면 다시 읽는다 (파일 829개 = 4.7초)."""
    try:
        root_files = glob.glob(str(QUEUE / "완료" / "*.md"))
        sub_files = glob.glob(str(QUEUE / "완료" / "*" / "*.md"))
        files = [p for p in (root_files + sub_files) if ".bak" not in os.path.basename(p)]
        sig = [len(root_files), len(sub_files), os.path.getmtime(str(QUEUE / "완료")) if os.path.exists(str(QUEUE / "완료")) else 0]
    except Exception:
        return 0, 0, 0, []
    if _DONE_CACHE.get("sig") == sig and _DONE_CACHE.get("data") is not None:
        d = _DONE_CACHE["data"]
        return d["done_total"], d["final_done"], d["review_count"], d["review_pool"]
    if _DONE_CACHE.get("data") is None:
        try:
            saved = json.loads(_DONE_CACHE_FILE.read_text(encoding="utf-8"))
            if saved.get("sig") == sig:
                _DONE_CACHE.update(sig=sig, data=saved)
                d = saved
                return d["done_total"], d["final_done"], d["review_count"], d["review_pool"]
        except Exception:
            pass
    done_total = final_done = review_count = 0
    pool = []
    for f in files:
        done_total += 1
        head = ""
        try:
            with open(f, "rb") as fh:
                head = fh.read(420).decode("utf-8", "replace")
        except Exception:
            pass
        st = _fm(head, "status")
        vr = _fm(head, "verify_result")
        if st == "최종완료" or vr == "통과":
            final_done += 1
        else:
            review_count += 1
            if len(pool) < MAX_ITEMS:
                pool.append({"id": _fm(head, "id") or os.path.basename(f)[:60],
                             "title": _fm(head, "title") or _title_from_file(f),
                             "status": st or "(비어 있음)", "verify_result": vr,
                             "who": _fm(head, "claimed_by") or _fm(head, "owner")})
    data = {"sig": sig, "done_total": done_total, "final_done": final_done,
            "review_count": review_count, "review_pool": pool}
    _DONE_CACHE.update(sig=sig, data=data)
    try:
        _DONE_CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return done_total, final_done, review_count, pool


def payload():
    out = {
        "ok": True,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "tickets_wal.db + 큐 폴더 직접 세기",
        "columns": [],
    }
    cols = {c["key"]: c for c in [
        {"key": "wait", "title": "대기", "hint": "아직 아무도 잡지 않은 일", "items": []},
        {"key": "doing", "title": "진행", "hint": "지금 누가 쥐고 있는 일", "items": []},
        {"key": "review", "title": "검토", "hint": "완료 폴더에 있지만 최종완료·검증통과 표시가 없는 일", "items": []},
        {"key": "done", "title": "완료", "hint": "검증까지 끝난 일", "items": []},
        {"key": "fail", "title": "실패", "hint": "취소·3회 반납 초과로 멈춘 일", "items": []},
    ]}
    rows = []
    try:
        con = sqlite3.connect(str(WAL), timeout=15)
        rows = con.execute(
            "SELECT id, folder, status, owner, claimed_by, lease_until, resume_after, filename FROM tickets"
        ).fetchall()
        con.close()
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"tickets_wal.db 읽기 실패: {exc}"

    review_pool = []
    for tid, folder, status, owner, claimed_by, lease, resume, fname in rows:
        item = {"id": tid, "title": _title_from_file(fname or ""), "owner": owner or "",
                "who": claimed_by or "", "lease": lease or "", "status": status or ""}
        if folder == "대기":
            cols["wait"]["items"].append(item)
        elif folder == "진행중":
            cols["doing"]["items"].append(item)
        elif folder == "보류":
            cols["fail"]["items"].append(item)
    # 완료 폴더는 따로 센다 (WAL 미러에는 없다). 829개 파일을 NAS 에서 매번 읽으면 4.7초라
    # 폴더 지문(mtime+파일 수)이 그대로면 로컬 캐시를 쓴다.
    done_total, final_done, review_count, review_pool = _done_scan()
    cols["review"]["items"] = review_pool
    cols["done"]["count"] = final_done
    cols["review"]["count"] = review_count
    cols["done"]["items"] = []

    # 실패 = 취소 + 보류(3회 반납 초과)
    cancel_n = _count_dir(str(QUEUE / "취소" / "*.md"))
    escalated = 0
    try:
        for f in glob.glob(str(QUEUE / "보류" / "**" / "*.md"), recursive=True):
            try:
                with open(f, "rb") as fh:
                    if "3회 반납 초과" in fh.read(700).decode("utf-8", "replace"):
                        escalated += 1
            except Exception:
                pass
    except Exception:
        pass
    cols["fail"]["count"] = cancel_n + escalated
    cols["fail"]["detail"] = {"취소": cancel_n, "3회 반납 초과": escalated}

    dup_blocks, intake_total = _dup_blocks()
    reaped, dup_events = _reaped_events()
    out["dup"] = {
        "intake_blocked": dup_blocks,
        "intake_total_rejects": intake_total,
        "events_dup_mentions": dup_events,
        "reaped": reaped,
        "note": "중복 차단 건수는 입구 거름망(제안함/근거없음_*.md)에서 같은 제목으로 막힌 수",
    }
    counts = {}
    for k in ("wait", "doing", "review", "done", "fail"):
        c = cols[k]
        n = c.get("count")
        if n is None:
            n = len(c.get("items") or [])
        counts[k] = n
        c["count"] = n
        c["items"] = (c.get("items") or [])[:MAX_ITEMS]
    out["counts"] = counts
    out["columns"] = [cols[k] for k in ("wait", "doing", "review", "done", "fail")]
    out["folders"] = {
        "대기": _count_dir(str(QUEUE / "대기" / "*.md")),
        "진행중": len(glob.glob(str(QUEUE / "진행중" / "*.md"))) + len(glob.glob(str(QUEUE / "진행중" / "*" / "*.md"))),
        "보류": _count_dir(str(QUEUE / "보류" / "**" / "*.md"), recursive=True),
        "완료": done_total,
        "취소": cancel_n,
    }
    return out


def _refresh():
    """백그라운드 갱신. NAS glob 이 1~2초라 응답을 붙잡지 않는다."""
    try:
        data = payload()
    except Exception as exc:  # noqa: BLE001
        data = {"ok": False, "error": str(exc)[:200], "columns": [], "counts": {}}
    with _LOCK:
        _CACHE["data"] = data
        _CACHE["ts"] = time.time()
        _CACHE["busy"] = False


def serve(handler):
    stale = False
    with _LOCK:
        data = _CACHE["data"]
        stale = data is None or (time.time() - _CACHE["ts"] > TTL)
        if stale and not _CACHE.get("busy"):
            _CACHE["busy"] = True
            t = threading.Thread(target=_refresh, daemon=True)
            t.start()
        elif not stale:
            pass
    if data is None:
        # 첫 요청만 기다린다 (최대 8초)
        deadline = time.time() + 8
        while time.time() < deadline:
            with _LOCK:
                if _CACHE["data"] is not None:
                    data = _CACHE["data"]
                    break
            time.sleep(0.05)
        if data is None:
            data = {"ok": True, "warming": True, "counts": {}, "columns": [], "dup": {}}
    try:
        from routes import standardize_api_envelope as _std_env
        data = _std_env(data, 200)
    except Exception:
        pass
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)
    except Exception:
        pass
    return True


if __name__ == "__main__":
    print(json.dumps(payload(), ensure_ascii=False, indent=1)[:2000])
