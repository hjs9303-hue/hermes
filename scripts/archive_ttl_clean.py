#!/usr/bin/env python3
"""CORE-004: .bak 상한 3개 자동 정리(삭제 0, archive/bak_YYYY-MM 이동만) + 월간 지표.

사용법:
  archive_ttl_clean.py [--apply] [--keep 3] [--metrics PATH] ROOT...
  기본은 미리보기(dry-run)이며 아무것도 옮기지 않는다.
  --apply 일 때만 같은 폴더·같은 원본 이름의 .bak 중 최신 keep개를 남기고
  초과분을 <폴더>/archive/bak_YYYY-MM/ 로 이동한다. 삭제는 하지 않는다.
"""
import argparse, json, os, re, shutil, sys
from collections import defaultdict
from datetime import datetime

BAK_RE = re.compile(r"^(?P<base>.+?)\.bak(?:[._-].*)?$")

def collect(roots):
    groups = defaultdict(list)
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            if "archive" in dirnames:
                dirnames.remove("archive")
            for name in filenames:
                m = BAK_RE.match(name)
                if m:
                    p = os.path.join(dirpath, name)
                    groups[(dirpath, m.group("base"))].append(p)
    return groups

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--keep", type=int, default=3)
    ap.add_argument("--metrics", default="")
    a = ap.parse_args()
    groups = collect(a.roots)
    total = sum(len(v) for v in groups.values())
    excess = []
    for (dirpath, base), paths in sorted(groups.items()):
        paths.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        excess.extend(paths[a.keep:])
    moved = 0
    stamp = datetime.now().strftime("%Y-%m")
    for p in excess:
        dest_dir = os.path.join(os.path.dirname(p), "archive", f"bak_{stamp}")
        dest = os.path.join(dest_dir, os.path.basename(p))
        if a.apply:
            os.makedirs(dest_dir, exist_ok=True)
            if os.path.exists(dest):
                dest = dest + "." + datetime.now().strftime("%H%M%S")
            shutil.move(p, dest)
            moved += 1
        print(("MOVE " if a.apply else "WOULD_MOVE ") + p + " -> " + dest)
    metrics = {
        "month": stamp, "bak_total": total, "groups": len(groups),
        "keep_per_group": a.keep, "excess": len(excess),
        "moved": moved, "deleted": 0, "apply": a.apply,
        "roots": a.roots,
    }
    print(json.dumps(metrics, ensure_ascii=False))
    if a.metrics:
        os.makedirs(os.path.dirname(os.path.abspath(a.metrics)), exist_ok=True)
        with open(a.metrics, "w", encoding="utf-8") as f:
            json.dump(metrics, f, ensure_ascii=False, indent=2)
    return 0

if __name__ == "__main__":
    sys.exit(main())
