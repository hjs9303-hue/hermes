#!/usr/bin/env python3
"""대기 티켓 ready 누락·비표준 복구 (0원). 기본 미리보기, --apply 실제 적용.
민감·결정 건은 건드리지 않는다."""
import os, re, sys
Q = "/home/fred9303/.hermes/local_queue/백로그_큐/대기"
SENS = ("비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "지우님 결정", "decision_owner")
def main():
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print("사용법: wait_ready_normalizer.py [--apply]  (무인자=미리보기, --apply 단독=적용)"); return 0
    if _args not in ([], ["--apply"]):
        print("사용법: wait_ready_normalizer.py [--apply]  (무인자=미리보기, --apply 단독=적용)"); return 2
    apply = _args == ["--apply"]
    fixed = skipped = total = 0
    for fn in sorted(os.listdir(Q)) if os.path.isdir(Q) else []:
        if not fn.endswith(".md"):
            continue
        total += 1
        p = os.path.join(Q, fn)
        try:
            t = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        if any(s in t[:2000] for s in SENS):
            skipped += 1
            continue
        m = re.search(r'^ready:\s*"?(\w+)"?\s*$', t, re.M)
        if m and m.group(1) in ("true", "false"):
            continue
        fixed += 1
        if apply:
            if m:
                t = t[:m.start()] + 'ready: "true"' + t[m.end():]
            elif t.startswith("---"):
                t = t.replace("---\n", '---\nready: "true"\n', 1)
            else:
                continue
            open(p, "w", encoding="utf-8").write(t)
    print("OK wait_ready_normalizer total=%d fixed=%d skipped_sensitive=%d apply=%s" % (total, fixed, skipped, apply))
    return 0
if __name__ == "__main__":
    sys.exit(main())
