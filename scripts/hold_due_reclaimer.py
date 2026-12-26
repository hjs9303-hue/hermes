#!/usr/bin/env python3
"""보류 중 resume_after 도래 건을 대기로 복귀 (0원). 기본 미리보기."""
import os, re, sys
from datetime import date, datetime
ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
SENS = ("비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "지우님 결정", "지우님 승인", "locked: true", "decision_owner:")
def main():
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print("사용법: hold_due_reclaimer.py [--apply]  (무인자=미리보기, --apply 단독=적용)"); return 0
    if _args not in ([], ["--apply"]):
        print("사용법: hold_due_reclaimer.py [--apply]  (무인자=미리보기, --apply 단독=적용)"); return 2
    apply = _args == ["--apply"]
    today = date.today().isoformat()
    moved = skipped = 0
    hold, wait = os.path.join(ROOT, "보류"), os.path.join(ROOT, "대기")
    for fn in sorted(os.listdir(hold)) if os.path.isdir(hold) else []:
        if not fn.endswith(".md"):
            continue
        p = os.path.join(hold, fn)
        try:
            t = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        m = re.search(r'(?m)^resume_after:\s*"?([^"\n]+?)"?\s*$', t)
        if not m:
            continue
        _raw = m.group(1).strip().strip('"').strip("'")
        from ticket_bug_scan import parse_resume, resume_due_now
        if parse_resume(_raw) is None or not resume_due_now(_raw, datetime.now()):
            continue
        if any(s in t[:2000] for s in SENS) or os.path.exists(os.path.join(wait, fn)):
            skipped += 1
            continue
        moved += 1
        if apply:
            t = re.sub(r'^status:.*$', 'status: "대기"', t, count=1, flags=re.M)
            t = re.sub(r'^ready:.*$', 'ready: "true"', t, count=1, flags=re.M)
            # 261219-Z3867: 대기로 옮기면 담당자 표시를 비운다(유령 방지)
            if re.search(r'^claimed_by:', t, re.M):
                t = re.sub(r'^claimed_by:.*$', 'claimed_by: ""', t, count=1, flags=re.M)
            if re.search(r'^claimed_at:', t, re.M):
                t = re.sub(r'^claimed_at:.*$', 'claimed_at: ""', t, count=1, flags=re.M)
            if re.search(r'^lease_until:', t, re.M):
                t = re.sub(r'^lease_until:.*$', 'lease_until: ""', t, count=1, flags=re.M)
            t += "\n- %s hold_due_reclaimer: resume_after 도래로 대기 복귀\n" % today
            open(p, "w", encoding="utf-8").write(t)
            os.rename(p, os.path.join(wait, fn))
    print("OK hold_due_reclaimer due=%d skipped=%d apply=%s" % (moved, skipped, apply))
    return 0
if __name__ == "__main__":
    sys.exit(main())
