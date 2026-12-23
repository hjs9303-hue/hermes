#!/usr/bin/env python3
"""대기 구조 티켓을 같은 파일 기준으로 묶어 대표 후보를 보여준다 (읽기 전용, 0토큰).
사용: python3 zero_structure_merge_map.py [--md]
합치기 실행은 하지 않는다. 대표 확정 뒤 ticket-merge 규칙으로 합친다.
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import pathlib, re, sys
from collections import Counter, defaultdict

Q = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")

def meta(t):
    head = t[:2500]; d = {}
    for k in ("id", "title", "project", "target_file", "files", "ready", "gate_reason", "stage"):
        m = re.search(rf"^{k}:\s*\"?([^\"\n]*)\"?\s*$", head, re.M)
        d[k] = m.group(1).strip() if m else ""
    return d

def main():
    rows = []
    for f in qdb_query.list_paths(Q, "대기"):
        try: t = f.read_text(errors="ignore")
        except Exception: continue
        m = meta(t); m["file"] = f.name
        rows.append(m)
    struct = [r for r in rows if "큐구조" in r["project"] or "구조" in r["title"]]
    by_file = defaultdict(list)
    for r in struct:
        keys = [x.strip().split("/")[-1] for x in (r["target_file"] + "," + r["files"]).split(",") if x.strip()]
        for k in dict.fromkeys(keys):
            by_file[k].append(r)
    dup_ids = [i for i, c in Counter(r["id"] for r in rows if r["id"]).items() if c > 1]
    print(f"대기 {len(rows)}건 · 구조 {len(struct)}건 ({len(struct)*100//max(len(rows),1)}%) · 같은 id 중복 {len(dup_ids)}종 {dup_ids}")
    for k, v in sorted(by_file.items(), key=lambda kv: -len(kv[1])):
        if len(v) < 2: continue
        ready = sum(1 for r in v if r["ready"] == "true" and not r["gate_reason"])
        print(f"\n[{k}] {len(v)}건 (바로 잡기 가능 {ready}) 대표 후보: {v[0]['id']}")
        for r in v:
            print(f"- {r['id']} ready={r['ready']} gate={'있음' if r['gate_reason'] else '없음'} {r['title'][:60]}")
    nofile = [r for r in struct if not r["target_file"] and not r["files"]]
    print(f"\n대상 파일 없는 구조 티켓 {len(nofile)}건: {[r['id'] for r in nofile]}")

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_structure_merge_map', 1, True)
    main()
