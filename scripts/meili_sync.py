#!/usr/bin/env python3
"""Meilisearch(:7700) 증분/전체 색인 동기화 (261216-224 확대·고속화).

대상 인덱스:
  - tickets: 백로그_큐 대기/보류/진행중/완료 하위 모든 .md (완료 1,000+건 포함)
  - nas_docs: 운전직 공부자료·산출물 공부자료·투자자료 .md
  - investigation: 조사지도(.hermes/governance/investigation) .md
파일 탐색은 fd 우선(미설치 시 os.walk 가지치기 폴백) + 앞 2KB 부분 읽기로 NAS I/O 최소화.

261228 MEILI_SYNC_BUDGET_V1 (기본 ON · 롤백 MEILI_SYNC_BUDGET_V1=0 → 예전 전체 재색인 그대로):
  - 안정 키 `_stable_key(경로 해시)`: 예전 `_safe_key(prefix, stem, idx)` 는 파일 순서가 바뀌면 키가
    전부 밀려 매 회차 중복 문서가 쌓였다(investigation 34,748건 = 실제 1,134건의 30배).
  - 증분 캐시 state/meili_sync_state.json: 로컬은 머리말 내용 해시, NAS 는 mtime_ns:size 지문.
    바뀐 문서만 POST · 사라진 문서는 delete-batch · 첫 회차엔 구 키(중복) 재대조 정리(_schema=2).
  - 시간예산(기본 45s, MEILI_SYNC_BUDGET_SEC): 로컬(tickets·조사지도) 먼저, NAS 단계는 daemon 스레드로
    격리해 예산 안에서만 join. 초과 시 rc=2 로 우아한 이어하기(다음 회차가 남은 것부터 계속).
    (11:55 CIFS 장애 때 NAS 읽기가 300s 서브프로세스 타임아웃까지 묶여 r06 이 240s 예산의 125%를 먹었다.)
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from hermes_secrets import read as _hs_read  # 비밀 단일 입구

MEILI_URL = "http://127.0.0.1:7700"
HDR = {
    "Content-Type": "application/json",
    "Authorization": "Bearer " + _hs_read("shared_a7a71514"),
}
SKIP_PARTS = {"backups", "_티켓백업", "아카이브", "원본보관", "99_아카이브", "공부_PDF", "도해그림"}
FD_BIN = shutil.which("fd") or shutil.which("fdfind") or (
    "/home/fred9303/.local/bin/fd" if os.path.exists("/home/fred9303/.local/bin/fd") else None
)


def _find_md(root: pathlib.Path, max_depth: int = 3) -> list[pathlib.Path]:
    if not root.exists():
        return []
    if FD_BIN:
        cmd = [FD_BIN, "-t", "f", "-e", "md", "-d", str(max_depth)]
        for sk in SKIP_PARTS:
            cmd += ["-E", sk]
        cmd += ["-E", "*.bak*", ".", str(root)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
            if r.returncode == 0:
                return [pathlib.Path(line) for line in sorted(r.stdout.splitlines()) if line.strip()]
        except Exception:
            pass
    out = []
    base_depth = len(root.parts)
    for cur, dirs, files in os.walk(root):
        cp = pathlib.Path(cur)
        if len(cp.parts) - base_depth >= max_depth:
            dirs[:] = []
        else:
            dirs[:] = [d for d in dirs if d not in SKIP_PARTS]
        for fn in sorted(files):
            if fn.endswith(".md") and ".bak" not in fn:
                out.append(cp / fn)
    return out


def _read_head(p: pathlib.Path, max_chars: int = 2048) -> str:
    with open(p, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read(max_chars)


def _post_chunks(index_name: str, docs: list, chunk_size: int = 300) -> int:
    if not docs:
        return 0
    url = f"{MEILI_URL}/indexes/{index_name}/documents?primaryKey=key"
    sent = 0
    for i in range(0, len(docs), chunk_size):
        batch = docs[i : i + chunk_size]
        req = urllib.request.Request(
            url,
            data=json.dumps(batch, ensure_ascii=False).encode("utf-8"),
            headers=HDR,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            _body = r.read()
        try:
            _tu = json.loads(_body.decode("utf-8")).get("taskUid")
        except Exception:
            _tu = None
        if _tu is not None:
            _RECEIPT_TASKS.append((index_name, _tu, "post"))
        sent += len(batch)
    return sent


def _safe_key(prefix: str, stem: str, idx: int) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]", "_", stem)[:70]
    return f"{prefix}_{clean}_{idx}"


def sync_tickets() -> int:
    base = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
    items = []
    for folder in ("대기", "보류", "진행중", "완료"):
        for f in _find_md(base / folder, max_depth=3):
            items.append((folder, f))

    def _load(pair):
        folder, f = pair
        try:
            txt = _read_head(f, 1500)
        except Exception:
            return None
        m_t = re.search(r'(?m)^title:\s*"?([^"\n]+)"?', txt)
        m_id = re.search(r'(?m)^id:\s*"?([^"\s]+)"?', txt)
        return (
            f.stem,
            m_id.group(1) if m_id else f.stem[:16],
            folder,
            str(f.relative_to(base)),
            m_t.group(1) if m_t else f.stem,
            txt[:500],
        )

    docs = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for row in pool.map(_load, items):
            if not row:
                continue
            stem, tid, folder, rel, title, snip = row
            docs.append(
                {
                    "key": _safe_key("tk", stem, len(docs)),
                    "id": tid,
                    "folder": folder,
                    "path": rel,
                    "title": title,
                    "snippet": snip,
                }
            )
    return _post_chunks("tickets", docs)


def sync_nas_docs() -> int:
    nas_root = pathlib.Path("/mnt/nas_10tb/hermes")
    scan_dirs = [
        ("운전직", nas_root / "01_부산교통공사_운전직"),
        ("공부자료", nas_root / "04_에이전트_협업" / "02_산출물_공부자료"),
        ("투자", nas_root / "02_투자_자산"),
    ]
    nas_docs = []
    seen = set()
    for area, root in scan_dirs:
        for f in _find_md(root, max_depth=3):
            if len(nas_docs) >= 1000:
                break
            sf = str(f)
            if sf in seen:
                continue
            seen.add(sf)
            try:
                txt = _read_head(f, 1200)
                nas_docs.append(
                    {
                        "key": _safe_key("nas", f.stem, len(nas_docs)),
                        "area": area,
                        "title": f.stem,
                        "path": str(f.relative_to(nas_root)),
                        "snippet": txt[:600],
                    }
                )
            except Exception:
                pass
    return _post_chunks("nas_docs", nas_docs)


def sync_investigation() -> int:
    inv_roots = [
        ("조사지도", pathlib.Path("/home/fred9303/.hermes/governance/investigation"), False),
        ("공유조사지도", pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도"), True),
    ]
    inv_docs = []
    for area, inv_root, skip_index in inv_roots:
        for f in _find_md(inv_root, max_depth=3):
            if skip_index and f.name == "INDEX.md":
                continue
            try:
                txt = _read_head(f, 1200)
                m_h = re.search(r"(?m)^#\s+(.+)$", txt)
                inv_docs.append(
                    {
                        "key": _safe_key("inv", f.stem, len(inv_docs)),
                        "area": area,
                        "title": m_h.group(1).strip() if m_h else f.stem,
                        "path": str(f.relative_to(inv_root)),
                        "snippet": txt[:600],
                    }
                )
            except Exception:
                pass
    return _post_chunks("investigation", inv_docs)


def main() -> None:
    i_cnt = sync_investigation()
    n_cnt = sync_nas_docs()
    t_cnt = sync_tickets()
    c_cnt = 0
    try:
        from topic_cards_sync import sync_topic_cards
        c_cnt = sync_topic_cards()
    except Exception:
        c_cnt = 0
    print(f"MEILI_SYNCED tickets={t_cnt} nas_docs={n_cnt} investigation={i_cnt} topic_cards={c_cnt}")


# =============================================================================
# 261228 MEILI_SYNC_BUDGET_V1: 안정 키 · mtime/내용 증분 캐시 · 시간예산(45s) rc=2 이어하기 · NAS 스레드 격리
#   롤백(1초): MEILI_SYNC_BUDGET_V1=0 → 위 legacy main() 그대로.
# =============================================================================
_HERMES_HOME = pathlib.Path(os.environ.get("HERMES_HOME") or (pathlib.Path.home() / ".hermes"))
BUDGET_DEFAULT_SEC = 45.0
_STATE_LOCK = threading.Lock()


def _budget_on() -> bool:
    return os.environ.get("MEILI_SYNC_BUDGET_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _budget_sec() -> float:
    try:
        return max(5.0, float(os.environ.get("MEILI_SYNC_BUDGET_SEC", "") or BUDGET_DEFAULT_SEC))
    except (TypeError, ValueError):
        return BUDGET_DEFAULT_SEC


def _state_path() -> str:
    return os.environ.get("MEILI_SYNC_STATE") or str(_HERMES_HOME / "state" / "meili_sync_state.json")


def _stable_key(prefix: str, ident: str, stem: str = "") -> str:
    """경로 기반 안정 키 — 파일 순서/개수가 바뀌어도 같은 파일은 같은 키(중복 누적 방지)."""
    h = hashlib.sha1(str(ident).encode("utf-8")).hexdigest()[:10]
    clean = re.sub(r"[^A-Za-z0-9_-]", "_", str(stem or ""))[:48]
    return f"{prefix}_{clean}_{h}" if clean else f"{prefix}_{h}"


def _doc_hash(doc: dict) -> str:
    return hashlib.sha1(json.dumps(doc, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _state_load() -> dict:
    try:
        with open(_state_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict) and isinstance(d.get("indexes"), dict):
            return d
    except Exception:
        pass
    return {"v": 2, "indexes": {}}


def _state_save(st: dict) -> None:
    p = _state_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with _STATE_LOCK:
            tmp = p + ".tmp.%d" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(st, fh, ensure_ascii=False)
            os.replace(tmp, p)
    except OSError:
        pass


def _fetch_all_keys(index_name: str) -> set:
    keys = set()
    off = 0
    while True:
        url = f"{MEILI_URL}/indexes/{index_name}/documents?limit=1000&offset={off}&fields=key"
        req = urllib.request.Request(url, headers=HDR)
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))
        res = d.get("results") or []
        if not res:
            break
        for x in res:
            k = x.get("key")
            if k:
                keys.add(k)
        off += len(res)
        if len(res) < 1000:
            break
    return keys


def _delete_keys(index_name: str, keys: list, deadline=None) -> tuple:
    """delete-batch 로 키 삭제. 반환 (보낸 수, 완료 여부). deadline 넘으면 중간에 멈춘다."""
    keys = [k for k in keys if k]
    if not keys:
        return 0, True
    url = f"{MEILI_URL}/indexes/{index_name}/documents/delete-batch"
    sent = 0
    for i in range(0, len(keys), 1000):
        if deadline is not None and time.monotonic() >= deadline:
            return sent, False
        batch = keys[i : i + 1000]
        req = urllib.request.Request(
            url,
            data=json.dumps(batch, ensure_ascii=False).encode("utf-8"),
            headers=HDR,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            _body = r.read()
        try:
            _tu = json.loads(_body.decode("utf-8")).get("taskUid")
        except Exception:
            _tu = None
        if _tu is not None:
            _RECEIPT_TASKS.append((index_name, _tu, "delete"))
        sent += len(batch)
    return sent, True


# ---------- 경로 설정(테스트에서 env 로 격리 가능) ----------
def _roots() -> dict:
    return {
        "queue": pathlib.Path(os.environ.get("MEILI_SYNC_QUEUE_DIR") or "/home/fred9303/.hermes/local_queue/백로그_큐"),
        "inv_local": pathlib.Path(os.environ.get("MEILI_SYNC_INV_LOCAL") or "/home/fred9303/.hermes/governance/investigation"),
        "nas_root": pathlib.Path(os.environ.get("MEILI_SYNC_NAS_ROOT") or "/mnt/nas_10tb/hermes"),
    }


# ---------- 항목 수집(collector) & 문서 빌더 ----------
def _ticket_items(base: pathlib.Path) -> list:
    items = []
    for folder in ("대기", "보류", "진행중", "완료"):
        for f in _find_md(base / folder, max_depth=3):
            try:
                rel = str(f.relative_to(base))
            except ValueError:
                rel = str(f)
            items.append((rel, folder, f))
    return items


def _ticket_local_entry(item):
    rel, folder, f = item
    try:
        txt = _read_head(f, 1500)
    except Exception:
        return None
    fp = hashlib.sha1(txt.encode("utf-8", "ignore")).hexdigest()[:16]
    key = _stable_key("tk", rel, f.stem)
    m_t = re.search(r'(?m)^title:\s*"?([^"\n]+)"?', txt)
    m_id = re.search(r'(?m)^id:\s*"?([^"\s]+)"?', txt)
    doc = {
        "key": key,
        "id": m_id.group(1) if m_id else f.stem[:16],
        "folder": folder,
        "path": rel,
        "title": m_t.group(1) if m_t else f.stem,
        "snippet": txt[:500],
    }
    return {"ident": rel, "key": key, "fp": fp, "doc": doc}


def _inv_local_items(inv_local: pathlib.Path) -> list:
    items = []
    for f in _find_md(inv_local, max_depth=3):
        try:
            rel = str(f.relative_to(inv_local))
        except ValueError:
            rel = str(f)
        items.append((f, "조사지도", rel))
    return items


def _inv_local_entry(item):
    f, area, rel = item
    try:
        txt = _read_head(f, 1200)
    except Exception:
        return None
    fp = hashlib.sha1(txt.encode("utf-8", "ignore")).hexdigest()[:16]
    ident = f"{area}|{rel}"
    key = _stable_key("inv", ident, f.stem)
    m_h = re.search(r"(?m)^#\s+(.+)$", txt)
    doc = {
        "key": key,
        "area": area,
        "title": m_h.group(1).strip() if m_h else f.stem,
        "path": rel,
        "snippet": txt[:600],
    }
    return {"ident": ident, "key": key, "fp": fp, "doc": doc}


def _inv_nas_items(inv_nas: pathlib.Path) -> list:
    items = []
    for f in _find_md(inv_nas, max_depth=3):
        if f.name == "INDEX.md":
            continue
        try:
            rel = str(f.relative_to(inv_nas))
        except ValueError:
            rel = str(f)
        items.append((f, "공유조사지도", rel))
    return items


def _nas_docs_items(nas_root: pathlib.Path) -> list:
    scan_dirs = [
        ("운전직", nas_root / "01_부산교통공사_운전직"),
        ("공부자료", nas_root / "04_에이전트_협업" / "02_산출물_공부자료"),
        ("투자", nas_root / "02_투자_자산"),
    ]
    items = []
    seen = set()
    for area, root in scan_dirs:
        for f in _find_md(root, max_depth=3):
            if len(items) >= 1000:
                break
            sf = str(f)
            if sf in seen:
                continue
            seen.add(sf)
            try:
                rel = str(f.relative_to(nas_root))
            except ValueError:
                rel = str(f)
            items.append((f, area, rel))
    return items


def _stat_entry_builder(prefix: str):
    """NAS 항목: 내용 읽기 전에 mtime_ns:size 로 먼저 지문 비교(읽기 0회 스킵 가능)."""

    def _b(item):
        f, area, rel = item
        try:
            stt = os.stat(f)
        except OSError:
            return None
        ident = f"{area}|{rel}"
        return {
            "ident": ident,
            "key": _stable_key(prefix, ident, f.stem),
            "fp": f"{stt.st_mtime_ns}:{stt.st_size}",
            "path": str(f),
            "stem": f.stem,
            "area": area,
            "rel": rel,
        }

    return _b


def _nas_doc_rebuild(e: dict):
    txt = _read_head(pathlib.Path(e["path"]), 1200)
    if e.get("area") in ("조사지도", "공유조사지도"):
        m_h = re.search(r"(?m)^#\s+(.+)$", txt)
        title = m_h.group(1).strip() if m_h else e["stem"]
    else:
        title = e["stem"]
    return {
        "key": e["key"],
        "area": e["area"],
        "title": title,
        "path": e["rel"],
        "snippet": txt[:600],
    }


def _collect_entries(items: list, builder, deadline: float, abandoned, chunk: int = 300, use_pool: bool = True):
    """builder(item) → entry|None. 로컬은 ThreadPool(12) 청크 단위, 청크 사이에 시간예산 확인.

    use_pool=False(NAS daemon 스레드 전용): ThreadPoolExecutor 워커는 비-daemon 이라
    CIFS D-state 에서 버려진 daemon 스레드가 인터프리터 종료(atexit join)를 붙잡는다.
    예산 초과 시 프로세스가 즉시 rc=2 로 끝나도록 NAS 쪽은 풀 없이 순차 + 매 항목 예산 확인.
    """
    out = []
    deferred = False
    if not items:
        return out, deferred
    if not use_pool:
        for it in items:
            if abandoned is not None and abandoned.is_set():
                deferred = True
                break
            if time.monotonic() >= deadline:
                deferred = True
                break
            try:
                r = builder(it)
            except Exception:
                r = None
            if r is not None:
                out.append(r)
        return out, deferred
    with ThreadPoolExecutor(max_workers=12) as pool:
        for i in range(0, len(items), chunk):
            if abandoned is not None and abandoned.is_set():
                deferred = True
                break
            if time.monotonic() >= deadline:
                deferred = True
                break
            for r in pool.map(builder, items[i : i + chunk]):
                if r is not None:
                    out.append(r)
    return out, deferred


def _sync_entries(index_name: str, entries: list, state_entry: dict, deadline: float,
                  rebuild_fn=None, abandoned=None) -> dict:
    """증분 반영: fp 같은 항목은 스킵, 바뀐/새 문서만 POST. 반환 dict(posted, unchanged, fp_only, deferred, seen, keys)."""
    res = {"index": index_name, "total": len(entries), "unchanged": 0, "posted": 0, "fp_only": 0,
           "deferred": False, "seen": set(), "keys": set(), "posted_keys": []}
    to_post = []
    for e in entries:
        if abandoned is not None and abandoned.is_set():
            res["deferred"] = True
            break
        ident = e["ident"]
        key = e["key"]
        fp = e["fp"]
        res["seen"].add(ident)
        res["keys"].add(key)
        prev = state_entry.get(ident) if isinstance(state_entry.get(ident), dict) else None
        if prev and prev.get("fp") == fp and prev.get("k") == key:
            res["unchanged"] += 1
            continue
        doc = e.get("doc")
        if doc is None:
            if time.monotonic() >= deadline:
                res["deferred"] = True
                break
            if rebuild_fn is None:
                continue
            try:
                doc = rebuild_fn(e)
            except Exception:
                doc = None
            if doc is None:
                res["seen"].discard(ident)
                res["keys"].discard(key)
                continue
        dh = _doc_hash(doc)
        if prev and prev.get("dh") == dh and prev.get("k") == key:
            with _STATE_LOCK:
                state_entry[ident] = {"k": key, "fp": fp, "dh": dh}
            res["fp_only"] += 1
            continue
        to_post.append((ident, key, fp, dh, doc))
    for i in range(0, len(to_post), 300):
        if abandoned is not None and abandoned.is_set():
            res["deferred"] = True
            break
        if time.monotonic() >= deadline:
            res["deferred"] = True
            break
        batch = to_post[i : i + 300]
        _post_chunks(index_name, [b[4] for b in batch], chunk_size=300)
        with _STATE_LOCK:
            for ident, key, fp, dh, _doc in batch:
                state_entry[ident] = {"k": key, "fp": fp, "dh": dh}
        res["posted_keys"].extend(b[1] for b in batch)
        res["posted"] += len(batch)
    return res


def _prune_missing(index_name: str, state_entry: dict, seen: set, deadline: float) -> int:
    """지금 스캔에서 사라진 문서(이동/삭제/제외)는 Meili 에서도 지운다(전체 스캔이 완료된 회차에만)."""
    missing = [k for k, v in list(state_entry.items())
               if not str(k).startswith("_") and k not in seen and isinstance(v, dict) and v.get("k")]
    if not missing:
        return 0
    if time.monotonic() >= deadline:
        return 0
    keys = [state_entry[m]["k"] for m in missing]
    try:
        sent, complete = _delete_keys(index_name, keys, deadline=deadline)
    except Exception:
        return 0
    if complete:
        with _STATE_LOCK:
            for m in missing:
                state_entry.pop(m, None)
        _RECEIPT_DELETED.setdefault(index_name, set()).update(keys)
    return sent


def _reconcile_index(index_name: str, desired_keys: set, state_entry: dict, deadline: float) -> dict:
    """첫 1회(스키마 2): 예전 위치기반 키(done_/hold_/wait_/run_/inv_.._0 중복)를 전수 대조해 정리."""
    if state_entry.get("_schema") == 2:
        return {"done": True, "stale": 0}
    if time.monotonic() >= deadline:
        return {"done": False, "stale": 0}
    try:
        all_keys = _fetch_all_keys(index_name)
    except Exception:
        return {"done": False, "stale": 0}
    stale = [k for k in all_keys if k not in desired_keys]
    complete = True
    if stale:
        try:
            _sent, complete = _delete_keys(index_name, stale, deadline=deadline)
        except Exception:
            complete = False
    if complete:
        with _STATE_LOCK:
            state_entry["_schema"] = 2
        if stale:
            _RECEIPT_DELETED.setdefault(index_name, set()).update(stale)
    return {"done": complete, "stale": len(stale)}


def _run_topic_cards() -> int:
    try:
        from topic_cards_sync import sync_topic_cards
        return int(sync_topic_cards() or 0)
    except Exception:
        return 0


# =============================================================================
# 261228 DELTA_INDEX_RECEIPT_V1: 변경분 색인 영수증 · async task 종료 대기 · 정확 readback
#   - POST/delete 응답의 taskUid 를 모아 GET /tasks/{uid} 로 종료(succeeded/failed)까지 확인
#   - 이번 회차에 보낸 변경 키가 인덱스에 실제로 있는지 전수 readback(누락 0 확인)
#   - 지운 키가 인덱스에 남아 있지 않은지 확인
#   - 결과를 state/meili_sync_receipt.json 에 남기고 MEILI_SYNC_RECEIPT 한 줄 출력
#   롤백(1초): DELTA_INDEX_RECEIPT_V1=0 → taskUid 무시·영수증 없음(예전 동작).
# =============================================================================
_RECEIPT_TASKS = []    # [(index_name, task_uid, kind)]
_RECEIPT_DELETED = {}  # index_name -> set(keys) 이번 회차에 삭제 요청한 키


def _receipt_on() -> bool:
    return os.environ.get("DELTA_INDEX_RECEIPT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _receipt_grace_sec() -> float:
    try:
        return max(0.0, float(os.environ.get("MEILI_RECEIPT_GRACE_SEC", "") or 8.0))
    except (TypeError, ValueError):
        return 8.0


def _receipt_path() -> str:
    return os.environ.get("MEILI_SYNC_RECEIPT") or str(_HERMES_HOME / "state" / "meili_sync_receipt.json")


def _meili_get_json(path: str, timeout: float = 8.0):
    req = urllib.request.Request(MEILI_URL + path, headers=HDR)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _wait_tasks(tasks, deadline: float, poll: float = 0.2) -> dict:
    """taskUid 들이 종료(succeeded/failed/canceled)될 때까지 deadline 안에서 폴링."""
    out = {"total": len(tasks), "succeeded": 0, "failed": 0, "pending": 0, "failed_uids": []}
    pending = {}
    for t in tasks:
        try:
            pending[int(t[1])] = t[0]
        except (TypeError, ValueError):
            pass
    done = {}
    while pending:
        for uid in list(pending):
            try:
                d = _meili_get_json("/tasks/%d" % uid, timeout=5)
            except Exception:
                continue
            st = str(d.get("status") or "")
            if st in ("succeeded", "failed", "canceled"):
                done[uid] = st
                pending.pop(uid, None)
        if not pending or time.monotonic() >= deadline:
            break
        time.sleep(poll)
    for uid, st in done.items():
        if st == "succeeded":
            out["succeeded"] += 1
        else:
            out["failed"] += 1
            out["failed_uids"].append(uid)
    out["pending"] = len(pending)
    return out


def _unfinished_index_tasks(index_names) -> int:
    """이 인덱스들에 아직 enqueued/processing 인 task 수(종료 확인). 오류 시 -1."""
    try:
        d = _meili_get_json(
            "/tasks?indexUids=%s&statuses=enqueued,processing&limit=20" % ",".join(sorted(set(index_names))),
            timeout=6,
        )
        return len(d.get("results") or [])
    except Exception:
        return -1


def _readback_keys(index_name: str, expected: set, deleted: set) -> dict:
    """인덱스 전체 키를 읽어 이번 회차 변경분(보낸 키·지운 키)을 정확 대조."""
    res = {"expected": len(expected), "found": 0, "missing": 0, "missing_keys": [],
           "deleted": len(deleted), "still_present": 0, "still_present_keys": []}
    if not expected and not deleted:
        return res
    try:
        actual = _fetch_all_keys(index_name)
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {str(e)[:80]}"
        return res
    miss = sorted(k for k in expected if k not in actual)
    still = sorted(k for k in deleted if k in actual)
    res["found"] = len(expected) - len(miss)
    res["missing"] = len(miss)
    res["missing_keys"] = miss[:10]
    res["still_present"] = len(still)
    res["still_present_keys"] = still[:10]
    return res


def _finalize_receipt(posted_by_index: dict, deleted_by_index: dict, deadline: float) -> dict:
    t = _wait_tasks(list(_RECEIPT_TASKS), deadline)
    rb = {}
    names = set(posted_by_index) | set(deleted_by_index)
    for ix in sorted(names):
        rb[ix] = _readback_keys(ix, set(posted_by_index.get(ix) or ()), set(deleted_by_index.get(ix) or ()))
    unfin = _unfinished_index_tasks(names) if names else 0
    missing = sum(v.get("missing", 0) for v in rb.values())
    still = sum(v.get("still_present", 0) for v in rb.values())
    errors = sum(1 for v in rb.values() if v.get("error"))
    ok = (t["failed"] == 0 and t["pending"] == 0 and missing == 0 and still == 0
          and errors == 0 and unfin == 0)
    rcpt = {
        "v": 1, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "flag": "DELTA_INDEX_RECEIPT_V1",
        "ok": bool(ok),
        "tasks": {"total": t["total"], "succeeded": t["succeeded"], "failed": t["failed"],
                  "pending": t["pending"], "failed_uids": t["failed_uids"][:10]},
        "readback": rb,
        "unfinished_index_tasks": unfin,
        "posted": sum(len(v) for v in posted_by_index.values()),
        "deleted": sum(len(v) for v in deleted_by_index.values()),
        "missing": missing, "still_present": still, "errors": errors,
    }
    try:
        p = _receipt_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(rcpt, fh, ensure_ascii=False)
        os.replace(tmp, p)
    except OSError as _e:
        rcpt["write_error"] = f"{type(_e).__name__}: {str(_e)[:80]}"
        print("MEILI_SYNC_RECEIPT_WRITE_FAIL %s" % rcpt["write_error"])
    return rcpt


def main_budgeted() -> int:
    """증분 + 시간예산(기본 45s) 모드. 완료 rc=0 · 예산 초과 이어하기 rc=2."""
    t0 = time.monotonic()
    budget = _budget_sec()
    deadline = t0 + budget
    roots = _roots()
    st = _state_load()
    ix = st.setdefault("indexes", {})
    abandoned = threading.Event()
    out = {"posted": 0, "unchanged": 0, "deleted": 0, "stale_cleaned": 0,
           "tickets": 0, "nas_docs": 0, "investigation": 0, "topic_cards": 0,
           "deferred": False, "nas_abandoned": False, "budget_s": round(budget, 1)}
    _RECEIPT_TASKS.clear()
    _RECEIPT_DELETED.clear()
    posted_keys = {}

    # ---- 1) 로컬: tickets (준비완료 줄) ----
    t_state = ix.setdefault("tickets", {})
    t_entries, t_dfr = _collect_entries(_ticket_items(roots["queue"]), _ticket_local_entry, deadline, abandoned)
    r_t = _sync_entries("tickets", t_entries, t_state, deadline, None, abandoned)
    out["tickets"] = r_t["posted"]
    posted_keys.setdefault("tickets", set()).update(r_t.get("posted_keys") or [])
    out["posted"] += r_t["posted"]
    out["unchanged"] += r_t["unchanged"]
    if t_dfr or r_t["deferred"]:
        out["deferred"] = True

    # ---- 2) 로컬: investigation(조사지도) ----
    i_state = ix.setdefault("investigation", {})
    i_entries, i_dfr = ([], True)
    r_i = {"seen": set(), "keys": set(), "posted": 0, "unchanged": 0, "deferred": True}
    if not out["deferred"]:
        i_entries, i_dfr = _collect_entries(_inv_local_items(roots["inv_local"]), _inv_local_entry, deadline, abandoned)
        r_i = _sync_entries("investigation", i_entries, i_state, deadline, None, abandoned)
        out["investigation"] += r_i["posted"]
        posted_keys.setdefault("investigation", set()).update(r_i.get("posted_keys") or [])
        out["posted"] += r_i["posted"]
        out["unchanged"] += r_i["unchanged"]
        if i_dfr or r_i["deferred"]:
            out["deferred"] = True

    # ---- 3) NAS 단계(공유 조사지도 + nas_docs + topic_cards) — daemon 스레드 + 예산 내 join ----
    nas_state = ix.setdefault("nas_docs", {})
    nas_res = {"seen_nas": set(), "keys_nas": set(), "seen_inv": set(), "keys_inv": set(),
               "posted_nas": 0, "posted_inv": 0, "unchanged": 0, "topic_cards": 0,
               "deferred": False, "error": None, "posted_keys_nas": [], "posted_keys_inv": []}

    def _nas_worker():
        try:
            inv_nas = roots["nas_root"] / "04_에이전트_협업" / "공유" / "조사지도"
            ni = _inv_nas_items(inv_nas)
            n_entries, n_dfr = _collect_entries(ni, _stat_entry_builder("inv"), deadline, abandoned, use_pool=False)
            if n_dfr:
                nas_res["deferred"] = True
            rn = _sync_entries("investigation", n_entries, i_state, deadline, _nas_doc_rebuild, abandoned)
            nas_res["seen_inv"] = rn["seen"]
            nas_res["keys_inv"] = rn["keys"]
            nas_res["posted_inv"] = rn["posted"]
            nas_res["posted_keys_inv"] = rn.get("posted_keys") or []
            nas_res["unchanged"] += rn["unchanged"]
            if rn["deferred"]:
                nas_res["deferred"] = True
            if abandoned.is_set() or nas_res["deferred"]:
                return
            nd = _nas_docs_items(roots["nas_root"])
            d_entries, d_dfr = _collect_entries(nd, _stat_entry_builder("nas"), deadline, abandoned, use_pool=False)
            if d_dfr:
                nas_res["deferred"] = True
            rd = _sync_entries("nas_docs", d_entries, nas_state, deadline, _nas_doc_rebuild, abandoned)
            nas_res["seen_nas"] = rd["seen"]
            nas_res["keys_nas"] = rd["keys"]
            nas_res["posted_nas"] = rd["posted"]
            nas_res["posted_keys_nas"] = rd.get("posted_keys") or []
            nas_res["unchanged"] += rd["unchanged"]
            if rd["deferred"]:
                nas_res["deferred"] = True
            if abandoned.is_set() or nas_res["deferred"]:
                return
            nas_res["topic_cards"] = _run_topic_cards()
        except Exception as e:  # noqa: BLE001
            nas_res["error"] = f"{type(e).__name__}: {str(e)[:100]}"

    if not out["deferred"]:
        th = threading.Thread(target=_nas_worker, name="meili_nas", daemon=True)
        th.start()
        th.join(max(0.05, deadline - time.monotonic()))
        if th.is_alive():
            abandoned.set()
            out["deferred"] = True
            out["nas_abandoned"] = True
        else:
            if nas_res["deferred"]:
                out["deferred"] = True
            if nas_res["error"]:
                out["nas_error"] = nas_res["error"]
    if not out["deferred"]:
        out["investigation"] += nas_res["posted_inv"]
        out["nas_docs"] = nas_res["posted_nas"]
        out["topic_cards"] = nas_res["topic_cards"]
        posted_keys.setdefault("investigation", set()).update(nas_res.get("posted_keys_inv") or [])
        posted_keys.setdefault("nas_docs", set()).update(nas_res.get("posted_keys_nas") or [])
        out["posted"] += nas_res["posted_inv"] + nas_res["posted_nas"]
        out["unchanged"] += nas_res["unchanged"]

    # ---- 4) 정리(사라진 문서 삭제·구 키 재대조) — 완료 회차에만 ----
    if not out["deferred"]:
        inv_seen = set(r_i.get("seen") or set()) | set(nas_res["seen_inv"])
        out["deleted"] += _prune_missing("tickets", t_state, set(r_t.get("seen") or set()), deadline)
        out["deleted"] += _prune_missing("investigation", i_state, inv_seen, deadline)
        out["deleted"] += _prune_missing("nas_docs", nas_state, set(nas_res["seen_nas"]), deadline)
        inv_keys = set(r_i.get("keys") or set()) | set(nas_res["keys_inv"])
        for ix_name, desired, st_e in (
            ("tickets", set(r_t.get("keys") or set()), t_state),
            ("investigation", inv_keys, i_state),
            ("nas_docs", set(nas_res["keys_nas"]), nas_state),
        ):
            rec = _reconcile_index(ix_name, desired, st_e, deadline)
            out["stale_cleaned"] += rec.get("stale", 0)

    st["v"] = 2
    st["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _state_save(st)

    if out["deferred"]:
        print(
            "MEILI_SYNC_DEFERRED tickets=%d nas_docs=%d investigation=%d topic_cards=%d "
            "posted=%d unchanged=%d deleted=%d budget=%.0fs nas_abandoned=%d"
            % (out["tickets"], out["nas_docs"], out["investigation"], out["topic_cards"],
               out["posted"], out["unchanged"], out["deleted"], out["budget_s"], 1 if out["nas_abandoned"] else 0)
        )
        return 2
    receipt_ok = None
    if _receipt_on():
        rcpt = _finalize_receipt(posted_keys, _RECEIPT_DELETED, time.monotonic() + _receipt_grace_sec())
        receipt_ok = bool(rcpt.get("ok"))
        _rb = rcpt["readback"]
        print(
            "MEILI_SYNC_RECEIPT ok=%d posted=%d deleted=%d tasks_total=%d tasks_ok=%d tasks_failed=%d "
            "tasks_pending=%d readback_expected=%d readback_found=%d missing=%d still_present=%d unfinished=%d"
            % (1 if receipt_ok else 0, rcpt["posted"], rcpt["deleted"], rcpt["tasks"]["total"],
               rcpt["tasks"]["succeeded"], rcpt["tasks"]["failed"], rcpt["tasks"]["pending"],
               sum(v.get("expected", 0) for v in _rb.values()), sum(v.get("found", 0) for v in _rb.values()),
               rcpt["missing"], rcpt["still_present"], rcpt["unfinished_index_tasks"])
        )
    _rflag = "ok" if receipt_ok else ("fail" if receipt_ok is False else "off")
    print(
        "MEILI_SYNCED tickets=%d nas_docs=%d investigation=%d topic_cards=%d "
        "posted=%d unchanged=%d deleted=%d stale_cleaned=%d receipt=%s"
        % (out["tickets"], out["nas_docs"], out["investigation"], out["topic_cards"],
           out["posted"], out["unchanged"], out["deleted"], out["stale_cleaned"], _rflag)
    )
    if receipt_ok is False:
        return 3
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    if _budget_on():
        # MEILI_SYNC_BUDGET_V1: 시작 시 ensure_nas_mounted(scandir) 가 CIFS 에서 묶이지 않게 거치지 않는다.
        # NAS 접근은 daemon 스레드 안에서만 하고 예산 초과 시 통째로 버린다.
        _nas_sys.exit(main_budgeted())
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
