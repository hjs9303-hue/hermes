#!/usr/bin/env python3
"""대기 티켓 앞머리(frontmatter) 무토큰 점검. 읽기 전용."""
import argparse, json, re, sys
from pathlib import Path
DEFAULT = "/home/fred9303/.hermes/local_queue/백로그_큐/대기"
def check(folder):
    bad = []
    files = sorted(Path(folder).glob("*.md"))
    for f in files:
        head = f.read_text(encoding="utf-8", errors="ignore")[:2000]
        if not head.startswith("---"):
            bad.append({"file": f.name, "reason": "앞머리 없음"})
        elif not re.search(r"^id:\s*\S+", head, re.M):
            bad.append({"file": f.name, "reason": "id 없음"})
    return {"folder": str(folder), "total": len(files), "bad": len(bad), "items": bad}
if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("folder", nargs="?", default=DEFAULT); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(); r = check(a.folder)
    print(json.dumps(r, ensure_ascii=False) if a.json else chr(10).join(["전체 %d건 앞머리 문제 %d건" % (r["total"], r["bad"])] + ["- %s: %s" % (i["file"], i["reason"]) for i in r["items"]]))
    sys.exit(1 if r["bad"] else 0)
