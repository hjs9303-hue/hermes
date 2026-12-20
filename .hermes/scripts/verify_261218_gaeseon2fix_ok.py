#!/usr/bin/env python3
"""261218-개선2 후속 수리 검증 — queue_board.py 의 두 버그가 실제로 고쳐졌는지.

(1) claim 직후 _fix_target_files 가 status/claimed_by 를 '대기/빈칸'으로 되돌리지 않는다.
(2) _resolve_target_name 이 _archive/legacy_unused 같은 보관 폴더로 보정하지 않는다.
"""
import os, sys, tempfile

S = os.path.expanduser("~/.hermes/scripts")
sys.path.insert(0, S)
os.chdir(S)

def main():
    import queue_board as qb
    ok = True

    # (1) 보정이 일어나는 이름으로 상태 보존 확인
    name = None
    for c in ("smart_home.py", "life.html", "collab_life.js", "invest2.html"):
        if qb._resolve_target_name(c):
            name = c
            break
    if not name:
        print("보정 대상 이름을 찾지 못해 (1) 시험 불가")
        ok = False
    else:
        d = tempfile.mkdtemp(prefix="qb_fix_")
        p = qb.Path(os.path.join(d, "t.md"))
        qb.write_fm(p, {"id": "T1", "title": "t", "owner": "any", "status": "진행중",
                        "claimed_by": "keyring_2", "files": name}, "본문\n")
        stale = {"id": "T1", "title": "t", "owner": "any", "status": "대기", "claimed_by": "", "files": name}
        qb._fix_target_files(p, stale, "본문\n")
        m, _ = qb.parse(p)
        cond1 = (m.get("status") == "진행중" and (m.get("claimed_by") or "").strip() == "keyring_2"
                 and os.path.sep in (m.get("files") or ""))
        print("(1) 보정 후 status=%r claimed_by=%r files=%r -> %s"
              % (m.get("status"), m.get("claimed_by"), (m.get("files") or "")[:60], "OK" if cond1 else "FAIL"))
        ok = ok and cond1

    # (2) 보관 폴더로 보정하지 않는다
    archived = qb._resolve_target_name("priority_recommender.py")
    cond2 = archived == ""
    print("(2) priority_recommender.py -> %r -> %s" % (archived, "OK" if cond2 else "FAIL"))
    ok = ok and cond2

    print("RESULT", "PASS" if ok else "FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
