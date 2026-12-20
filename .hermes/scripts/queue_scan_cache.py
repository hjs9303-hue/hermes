#!/usr/bin/env python3
"""queue_scan_cache.py - 대기열을 매번 통째로 다시 읽지 않게 (261213-47).

파일마다 (mtime_ns, size) 를 기억해 두고, 안 바뀐 파일은 지난번에 읽은 결과를
그대로 쓴다. 바뀐 파일만 다시 읽는다. 전체 개수와 바뀐 개수를 함께 돌려준다.

쓰는 법:
    from queue_scan_cache import scan
    items, changed, total = scan(dir_path, parse_fn, tag="coord")
    # parse_fn(path) -> dict | None
"""
import json
import os
from pathlib import Path

STATE = Path.home() / ".hermes" / "state" / "queue_scan_cache.json"


def _load() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}  # 261220-1367 비객체 캐시는 빈 것으로
    except Exception:
        return {}


def _save(d: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, STATE)
    except Exception:
        pass


def scan(dir_path, parse_fn, tag="default", suffix=".md", skip_bak=True):
    """폴더를 훑어 (items, changed_count, total) 를 돌려준다."""
    # 261220-1367: 없는 폴더면 캐시를 비우지 않고 그대로 둔다 (0건 성공위장 방지)
    if not Path(dir_path).is_dir():
        return [], 0, -1
    d = _load()
    bucket = d.get(tag)
    if not isinstance(bucket, dict):
        bucket = {}
    new_bucket = {}
    items = []
    changed = 0
    try:
        names = sorted(Path(dir_path).glob("*" + suffix))
    except Exception:
        return items, 0, -1
    for p in names:
        name = p.name
        if skip_bak and (".bak" in name or name.startswith(".__")):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        key = "%d:%d" % (st.st_mtime_ns, st.st_size)
        rec = bucket.get(name)
        if isinstance(rec, dict) and rec.get("key") == key and "data" in rec:
            data = rec["data"]
        else:
            try:
                data = parse_fn(p)
            except Exception:
                data = None
            changed += 1
        new_bucket[name] = {"key": key, "data": data}
        if data is not None:
            items.append(data)
    d[tag] = new_bucket
    _save(d)
    return items, changed, len(names)


def changed_names(dir_path, tag="default"):
    """지난 스캔 이후 바뀐 파일 이름 목록."""
    d = _load()
    bucket = d.get(tag)
    if not isinstance(bucket, dict):
        return []
    out = []
    for name, rec in bucket.items():
        p = Path(dir_path) / name
        try:
            st = p.stat()
        except OSError:
            continue
        if not isinstance(rec, dict) or rec.get("key") != "%d:%d" % (st.st_mtime_ns, st.st_size):
            out.append(name)
    return out


def meta_of(path, parse_fn, tag="meta"):
    """파일 하나의 파싱 결과를 (mtime,size) 로 캐시해 돌려준다."""
    from pathlib import Path as _P
    p = _P(path)
    d = _load()
    bucket = d.get(tag)
    if not isinstance(bucket, dict):
        bucket = {}
    try:
        st = p.stat()
    except OSError:
        return None
    key = "%d:%d" % (st.st_mtime_ns, st.st_size)
    # 261220-1070: 파일명만으로 구분하면 다른 폴더 같은 이름이 섞인다. 전체 경로로 구분.
    rec = bucket.get(str(p))
    if isinstance(rec, dict) and rec.get("key") == key and "data" in rec:
        return rec["data"]
    try:
        data = parse_fn(p)
    except Exception:
        data = None
    bucket[str(p)] = {"key": key, "data": data}
    d[tag] = bucket
    if len(bucket) > 2000:
        _save(d)
    else:
        _save(d)
    return data
