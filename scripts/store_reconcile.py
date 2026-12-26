#!/usr/bin/env python3
"""store_reconcile.py — md 폴더(정본)를 저장소(state.db)에 맞춘다. 열린 상태만.

2026-12-13 피클4: 저장소 기록은 이제 queue_board·qb_lite·감독관이 다 하지만,
오래 떠 있는 프로세스는 옛 코드를 메모리에 들고 있어 가끔 빠뜨린다. 그래서 5분 근무가
정본 검사(hq.py truth)에서 어긋남을 볼 때만 이 스크립트로 따라잡는다. 조용히 덮지 않도록
무엇을 몇 건 맞췄는지 store_reconcile.log 에 남긴다.
"""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, '/home/fred9303/.hermes/scripts')
import queue_board as qb

ROOT = Path('/home/fred9303/.hermes/local_queue/백로그_큐')
FOLDERS = [('대기', '대기'), ('진행중', '진행중'), ('보류', '보류')]
LOG = Path('/home/fred9303/.hermes/hq/store_reconcile.log')


def main():
    existing_states = {}
    try:
        import sqlite3
        with sqlite3.connect(qb.STORE_DB, timeout=5) as _con:
            for _tid, _st in _con.execute("SELECT id, state FROM tickets").fetchall():
                existing_states[_tid] = _st
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    done = fail = skipped = 0
    for folder, state in FOLDERS:
        d = ROOT / folder
        if not d.exists():
            continue
        to_state = qb._STORE_MAP.get(state, state)
        for f in d.rglob('*.md'):
            if '.bak' in f.name or f.name.startswith('.'):
                continue
            try:
                head = f.read_text(encoding='utf-8', errors='replace')[:2000]
                m_fm = re.match(r'^---\s*\n(.*?)\n---', head, re.S)
                meta = {}
                if m_fm:
                    for ln in m_fm.group(1).splitlines():
                        if ':' in ln:
                            k, v = ln.split(':', 1)
                            meta[k.strip()] = v.strip().strip('"\'')
            except Exception:
                continue
            tid = meta.get('id') or ''
            if f.stem.startswith(('auto_lyr_', 'auto_chain_')):
                tid = f.stem
            elif not tid:
                m = re.search(r'(\d{6}-\d+)', f.name)
                tid = m.group(1) if m else f.stem
            ntid = qb._norm_store_tid(tid)
            cur_st = existing_states.get(ntid)
            if cur_st == to_state or cur_st in ('완료', '반납'):
                done += 1
                skipped += 1
                continue
            if qb._store_sync(tid, state, meta.get('owner') or 'pickle_4', 'reconcile', meta.get('title') or f.stem):
                done += 1
            else:
                fail += 1
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} | 맞춤 {done} · 실패 {fail}"
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open('a', encoding='utf-8') as h:
            h.write(line + '\n')
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    print(line)
    return 0




def _record_last_success(key, ok=True):
    """261215-94: 루프 생존 1단계 — 마지막 성공 시각을 state 폴더 한 파일에 남긴다."""
    try:
        import json as _json
        from datetime import datetime as _dt
        from pathlib import Path as _P
        p = _P("/home/fred9303/.hermes/state/loop_heartbeat.json")
        data = {}
        if p.exists():
            try:
                data = _json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data[key] = _dt.now().astimezone().isoformat(timespec="seconds")
        data[key + "_rc"] = 0 if ok else 1
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(_json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass

if __name__ == '__main__':
    _args = sys.argv[1:]
    _usage = "사용법: store_reconcile.py  (무인자만 저장소 대조 실행)"
    if _args in (["-h"], ["--help"]):
        print(_usage); sys.exit(0)
    if _args:
        print(_usage, file=sys.stderr); sys.exit(2)
    _rc = main()
    _record_last_success('store_reconcile', _rc == 0)
    sys.exit(_rc)
