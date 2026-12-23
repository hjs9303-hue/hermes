#!/usr/bin/env python3
"""261217-140 검사: 폴더와 머리말 status 가 서로 맞는지 본다.

통과 조건
  1) 보류/*.md 중 status 가 "대기" 인 파일 0건
  2) 대기/*.md 중 status 가 "보류" 인 파일 0건
  3) 대기·보류의 모든 티켓 파일이 frontmatter(---)로 시작
실패면 rc=1.
"""
import glob, os, re, sys

Q = "/home/fred9303/.hermes/local_queue/백로그_큐"


def head_status(path):
    try:
        t = open(path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return None, False
    ok = t.startswith("---")
    m = re.match(r"(?s)^---\n(.*?)\n---", t)
    if not m:
        return None, ok
    mm = re.search(r'(?m)^status:\s*"?([^"\n]*)"?\s*$', m.group(1))
    return (mm.group(1).strip() if mm else None), ok


def main():
    hold_bad, wait_bad, nohead = [], [], []
    for p in glob.glob(os.path.join(Q, "보류", "**", "*.md"), recursive=True):
        b = os.path.basename(p)
        if ".bak" in b or b.startswith("."):
            continue
        st, ok = head_status(p)
        if not ok:
            nohead.append(p)
        if st == "대기":
            hold_bad.append(b)
    for p in glob.glob(os.path.join(Q, "대기", "*.md")):
        b = os.path.basename(p)
        if ".bak" in b or b.startswith("."):
            continue
        st, ok = head_status(p)
        if not ok:
            nohead.append(p)
        if st == "보류":
            wait_bad.append(b)

    print("보류인데 status=대기: %d" % len(hold_bad))
    print("대기인데 status=보류: %d" % len(wait_bad))
    print("앞머리 없음: %d" % len(nohead))
    for x in (hold_bad + wait_bad + nohead)[:10]:
        print("  -", os.path.basename(x) if os.path.sep in x else x)
    ok = not hold_bad and not wait_bad and not nohead
    print("VERDICT", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
