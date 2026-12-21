#!/usr/bin/env python3
"""티켓 요약 조회: 머리말 1200자 + 끝 800자만 출력. 전문 반복 조회 금지용.
사용: kr3_ticket.py <티켓ID>"""
import os, sys, glob

Q = os.environ.get("QUEUE_ROOT", "/home/fred9303/.hermes/local_queue/백로그_큐")

def main():
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        print("사용법: kr3_ticket.py <티켓ID>  (머리말+끝만 출력)")
        return 0 if len(sys.argv) == 2 else 2
    tid = sys.argv[1]
    hits = []
    for pat in (f"대기/*{tid}*.md", f"진행중/*/*{tid}*.md", f"보류/*{tid}*.md"):
        hits += glob.glob(os.path.join(Q, pat))
    if not hits:
        print(f"{tid} 없음")
        return 2
    path = sorted(hits)[0]
    with open(path, encoding="utf-8", errors="ignore") as fh:
        text = fh.read()
    print(f"[{os.path.relpath(path, Q)}] 전체 {len(text)}자")
    if len(text) <= 2000:
        print(text)
    else:
        print(text[:1200])
        print("...[중략]...")
        print(text[-800:])
    return 0

if __name__ == "__main__":
    sys.exit(main())
