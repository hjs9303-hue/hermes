#!/usr/bin/env python3
"""261219-963 조각1 — 폴더 읽기 전용 병행 장부 거울 (1파일).

- 원본: 백로그_큐 폴더(대기·보류·완료·진행중)를 읽기만 한다. 이동·삭제·수정 없음.
- 쓰기: 공유/장부하나_병행/ 아래에만 (ticket_mirror.json, 번호중복_목록.md).
- 번호 중복(티켓 id·파일명 번호·제목) 목록을 함께 남긴다.
"""
import glob, json, os, re, sys, time

Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/장부하나_병행"
USAGE = "사용법: python3 queue_mirror.py  (인자 없음=거울 생성, -h/--help=사용법만)"

def fm(head, key):
    m = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', head, re.M)
    return m.group(1).strip() if m else ""

def relpath(f):
    return os.path.relpath(f, Q)

LAST_ERRORS = []  # 261220-1468: 읽기 실패를 조용히 건너뛰지 않는다


def collect():
    rows = []
    LAST_ERRORS.clear()
    # 261220-1468: 대기·보류·완료 모두 하위폴더까지 본다
    groups = [
        ("대기", glob.glob(os.path.join(Q, "대기", "**", "*.md"), recursive=True)),
        ("보류", glob.glob(os.path.join(Q, "보류", "**", "*.md"), recursive=True)),
        ("완료", glob.glob(os.path.join(Q, "완료", "**", "*.md"), recursive=True)),
    ]
    _doing = os.path.join(Q, "진행중")
    for sub in sorted(os.listdir(_doing)) if os.path.isdir(_doing) else []:
        d = os.path.join(Q, "진행중", sub)
        if os.path.isdir(d) and not os.path.islink(d):
            groups.append(("진행중", glob.glob(os.path.join(d, "**", "*.md"), recursive=True)))
    for folder, files in groups:
        for f in files:
            b = os.path.basename(f)
            if ".bak" in b:
                continue
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    head = fh.read(2500)
                st = os.stat(f)
            except Exception as e:
                LAST_ERRORS.append({"path": relpath(f), "error": str(e)[:200]})
                continue
            folder_label = "진행중" if folder == "진행중" else folder
            # 261220-1468: 진행중 하위폴더여도 소유자는 첫 폴더
            _sub = os.path.relpath(f, os.path.join(Q, "진행중")).split(os.sep)[0] if folder == "진행중" else ""
            rows.append({
                "id": fm(head, "id"),
                "folder": folder_label,
                "sub": _sub,
                "status": fm(head, "status"),
                "owner": fm(head, "owner"),
                "ready": fm(head, "ready"),
                "priority": fm(head, "priority"),
                "prio": fm(head, "prio"),
                "tier": fm(head, "tier"),
                "title": fm(head, "title")[:200],
                "claimed_by": fm(head, "claimed_by"),
                "files": fm(head, "files")[:300],
                "depends_on": fm(head, "depends_on"),
                "path": relpath(f),
                "mtime": round(st.st_mtime, 3),
                "size": st.st_size,
            })
    return rows

def dups(rows):
    from collections import defaultdict
    by_id = defaultdict(list)
    by_num = defaultdict(list)
    by_title = defaultdict(list)
    for r in rows:
        if r["id"]:
            by_id[r["id"]].append(r["path"])
        m = re.search(r'(\d{6}-[0-9A-Za-z]+|[A-Z]{2,3}\d{2,4})\b', os.path.basename(r["path"]))
        if m:
            by_num[m.group(1)].append(r["path"])
        if r["title"]:
            by_title[r["title"].strip()].append(r["path"])
    out = {}
    for name, d in (("by_id", by_id), ("by_number", by_num), ("by_title", by_title)):
        out[name] = {k: v for k, v in d.items() if len(v) > 1}
    return out

def main():
    # 261220-1422: 핵심 폴더 하나라도 없으면 부분 숫자로 거울을 덮지 않는다
    missing = [sub for sub in ("대기", "보류", "완료", "진행중")
               if not os.path.isdir(os.path.join(Q, sub))]
    if missing:
        print(json.dumps({"ok": False, "why": "큐 폴더 없음 — 기존 거울 유지",
                          "missing": missing}, ensure_ascii=False))
        return 1
    os.makedirs(OUT, exist_ok=True)
    rows = collect()
    if LAST_ERRORS:
        print(json.dumps({"ok": False, "why": "일부 티켓 읽기 실패 — 기존 거울 유지",
                          "errors": LAST_ERRORS[:10]}, ensure_ascii=False))
        return 1
    # 261220-1291: 큐를 못 읽어 0건이면 기존 거울을 빈 값으로 덮지 않는다
    if not rows:
        print(json.dumps({"ok": False, "why": "큐 티켓 0건 — 기존 거울 유지"}, ensure_ascii=False))
        return 1
    d = dups(rows)
    counts = {}
    for r in rows:
        k = r["folder"] + ("/" + r["sub"] if r["sub"] else "")
        counts[k] = counts.get(k, 0) + 1
    mirror = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": Q,
        "readonly": True,
        "counts": {
            "total": len(rows),
            "대기": sum(1 for r in rows if r["folder"] == "대기"),
            "보류": sum(1 for r in rows if r["folder"] == "보류"),
            "완료": sum(1 for r in rows if r["folder"] == "완료"),
            "진행중": sum(1 for r in rows if r["folder"] == "진행중"),
        },
        "counts_by_folder": counts,
        "duplicates": d,
        "tickets": rows,
    }
    jp = os.path.join(OUT, "ticket_mirror.json")
    tmp = jp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(mirror, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, jp)

    lines = ["# 번호 중복 목록 (261219-963 거울 생성 시점)", "",
             f"- 생성: {mirror['generated_at']}",
             f"- 총 티켓: {len(rows)} (대기 {mirror['counts']['대기']} · 보류 {mirror['counts']['보류']} · 완료 {mirror['counts']['완료']} · 진행중 {mirror['counts']['진행중']})",
             ""]
    for name, label in (("by_id", "티켓 id 중복"), ("by_number", "파일명 번호 중복"), ("by_title", "제목 중복")):
        g = d[name]
        lines.append(f"## {label}: {len(g)}건 (파일 {sum(len(v) for v in g.values())}개)")
        for k, v in sorted(g.items()):
            lines.append(f"- **{k}**")
            for p in v:
                lines.append(f"  - {p}")
        lines.append("")
    mp = os.path.join(OUT, "번호중복_목록.md")
    with open(mp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(json.dumps({"ok": True, "mirror": jp, "rows": len(rows), "counts": mirror["counts"],
                      "dups": {k: len(v) for k, v in d.items()},
                      "dup_files": {k: sum(len(x) for x in v.values()) for k, v in d.items()}},
                     ensure_ascii=False))
    return 0

def cli(argv):
    if argv in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if argv:
        print(USAGE)
        return 2
    return main() or 0

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(cli(sys.argv[1:]))
