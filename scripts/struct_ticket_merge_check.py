#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""구조 티켓(files 중복) 묶음 점검 — 261221 auto-discovery-2d9252d1.

대기/보류/진행중에서 project 가 협업관제_큐구조 인 티켓을 files 칸 기준으로 묶는다.
같은 파일을 두 건 이상이 잡고 있으면 '대표 후보' 로 보고한다(자동 병합은 하지 않는다).
"""
import argparse, collections, glob, json, re, sys

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
FOLDERS = ("대기", "보류")


def read_fm(path):
    t = open(path, encoding="utf-8").read()
    if not t.startswith("---"):
        return {}
    fm = t.split("---", 2)[1]
    out = {}
    for line in fm.splitlines():
        m = re.match(r"^([A-Za-z_][\w]*):\s*(.*)$", line)
        if m:
            v = m.group(2).strip().strip('"').strip("'")
            out[m.group(1)] = v
    return out


def files_of(meta):
    raw = (meta.get("files") or "").strip()
    if not raw:
        return tuple()
    return tuple(sorted(x.strip() for x in raw.split(",") if x.strip()))


def collect():
    rows = []
    for folder in FOLDERS:
        pat = f"{QUEUE}/{folder}/**/*.md" if folder == "보류" else f"{QUEUE}/{folder}/*.md"
        for p in glob.glob(pat, recursive=(folder == "보류")):
            meta = read_fm(p)
            if meta.get("project") != "협업관제_큐구조":
                continue
            rows.append({
                "folder": folder,
                "id": meta.get("id", ""),
                "files": files_of(meta),
                "priority": meta.get("priority", ""),
                "title": (meta.get("title") or "")[:80],
                "path": p,
            })
    return rows


def groups(rows):
    by = collections.defaultdict(list)
    for r in rows:
        if r["files"]:
            by[r["files"]].append(r["id"])
    return {",".join(k): v for k, v in by.items() if len(v) > 1}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rows = collect()
    g = groups(rows)
    nofiles = [r["id"] for r in rows if not r["files"]]
    res = {
        "structural_tickets": len(rows),
        "with_files": len(rows) - len(nofiles),
        "without_files": nofiles,
        "merge_groups": g,
        "merge_candidates": sum(len(v) for v in g.values()),
        "verdict": "묶을 묶음 없음" if not g else f"같은 files 묶음 {len(g)}개 — 대표 1건으로 합칠 후보 {sum(len(v) for v in g.values())}건",
    }
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(res["verdict"])
        print(f"구조 티켓 {res['structural_tickets']}건 · files 있음 {res['with_files']} · files 없음 {len(nofiles)}")
        for k, v in g.items():
            print(f"  [{k}] {', '.join(v)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
