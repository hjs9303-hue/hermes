#!/usr/bin/env python3
"""git_bisect_isolated.py — 운영 서버를 되돌리지 않고 격리 워크트리에서 최초 장애 커밋을 찾는다.
261227-TOOLS-81-100-TOP6-WIRE #90 (신규 설치 0 · 이미 설치된 git 2.53.0 bisect 재사용)

원칙:
  · 원본 저장소의 작업 트리·HEAD 는 건드리지 않는다. `git worktree add --detach <tmp> <bad>` 로
    /tmp 아래 격리 워크트리를 만들고 그 안에서만 `git bisect start <bad> <good>` + `git bisect run` 을 돌린다.
  · 자가검사(--selftest)는 /tmp 에 10커밋짜리 임시 저장소를 새로 만들어 7번째 커밋의 장애를 찾는다.
  · delete=0: 원본 파일 삭제 0. 임시 워크트리 정리는 `git worktree remove`(우리가 만든 /tmp 경로만) — --keep 이면 남긴다.

사용:
  git_bisect_isolated.py --repo ~/.hermes/scripts --good <정상커밋> --bad <장애커밋> --test "python3 -m pytest tests/x.py -q"
  git_bisect_isolated.py --repo . --good HEAD~20 --bad HEAD --test "sh check.sh" --keep
  git_bisect_isolated.py --selftest

종료코드: 0=최초 장애 커밋 찾음 · 2=못 찾음/입력 오류. 1줄 런북: RUNBOOK_git_bisect_isolated.md
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time

BAD_RE = re.compile(r"^([0-9a-f]{7,40}) is the first bad commit", re.M)


def _git(cwd, *args, timeout=120):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=timeout)


def bisect_isolated(repo, good, bad, test_cmd, keep=False, timeout=900, worktree=None):
    """격리 워크트리에서 git bisect run. 반환 dict(ok, first_bad, first_bad_subject, worktree, log_tail)."""
    repo = os.path.abspath(os.path.expanduser(str(repo)))
    if not os.path.isdir(os.path.join(repo, ".git")):
        return {"ok": False, "error": "not_a_git_repo", "repo": repo}
    if worktree is None:
        worktree = os.path.join(tempfile.gettempdir(), f"git_bisect_wt_{int(time.time())}_{os.getpid()}")
    wt = os.path.abspath(worktree)
    # center: 저장소 root 확인
    top = _git(repo, "rev-parse", "--show-toplevel")
    if top.returncode == 0 and top.stdout.strip():
        repo = top.stdout.strip()
    add = _git(repo, "worktree", "add", "--detach", wt, str(bad))
    if add.returncode != 0:
        return {"ok": False, "error": "worktree_add_failed", "stderr": (add.stderr or "")[:300],
                "worktree": wt, "repo": repo}
    try:
        st = _git(wt, "bisect", "start", str(bad), str(good))
        if st.returncode != 0:
            return {"ok": False, "error": "bisect_start_failed", "stderr": (st.stderr or "")[:300],
                    "worktree": wt, "repo": repo}
        run = subprocess.run(["git", "-C", wt, "bisect", "run", "sh", "-c", test_cmd],
                             capture_output=True, text=True, timeout=timeout)
        log = (run.stdout or "") + (run.stderr or "")
        m = BAD_RE.search(log)
        first_bad = m.group(1) if m else ""
        subj = ""
        if first_bad:
            s = _git(wt, "log", "-1", "--format=%H %s", first_bad)
            subj = s.stdout.strip()
        _git(wt, "bisect", "reset")
        return {"ok": bool(first_bad), "repo": repo, "good": str(good), "bad": str(bad),
                "first_bad": first_bad, "first_bad_subject": subj, "worktree": wt,
                "kept": bool(keep), "steps": log.count(" is the first bad commit") and log or log[-800:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "bisect_timeout", "worktree": wt, "repo": repo}
    finally:
        if not keep:
            _git(repo, "worktree", "remove", "--force", wt)
            _git(repo, "worktree", "prune")


def _selftest() -> int:
    """임시 저장소(10커밋, 7번째부터 state.txt 에 BUG) → 최초 장애 커밋 = 7번째."""
    td = os.path.join(tempfile.gettempdir(), f"git_bisect_selftest_{int(time.time())}")
    os.makedirs(td, exist_ok=False)
    env = dict(os.environ, GIT_AUTHOR_NAME="selftest", GIT_AUTHOR_EMAIL="selftest@local",
               GIT_COMMITTER_NAME="selftest", GIT_COMMITTER_EMAIL="selftest@local")
    def g(*args):
        return subprocess.run(["git", "-C", td, *args], capture_output=True, text=True, env=env)
    g("init", "-q")
    with open(os.path.join(td, "state.txt"), "w", encoding="utf-8") as fh:
        fh.write("OK\n")
    with open(os.path.join(td, "check.sh"), "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\ngrep -q BUG state.txt && exit 1\nexit 0\n")
    g("add", "-A"); g("commit", "-q", "-m", "c1 good")
    shas = [g("rev-parse", "HEAD").stdout.strip()]
    for i in range(2, 11):
        with open(os.path.join(td, "state.txt"), "w", encoding="utf-8") as fh:
            fh.write("BUG\n" if i >= 7 else "OK\n")
        g("add", "-A"); g("commit", "-q", "-m", f"c{i} {'bad' if i >= 7 else 'good'}")
        shas.append(g("rev-parse", "HEAD").stdout.strip())
    res = bisect_isolated(td, shas[0], shas[9], "sh check.sh", keep=True,
                          worktree=td + "_wt")
    ok = bool(res.get("ok")) and res.get("first_bad", "").startswith(shas[6][:7])
    out = {"ok": ok, "expected_7th": shas[6][:10], "found": (res.get("first_bad") or "")[:10],
           "subject": res.get("first_bad_subject"), "selftest_dir": td, "worktree": res.get("worktree")}
    print(json.dumps(out, ensure_ascii=False))
    # 자가검사가 만든 임시 워크트리 정리 표시: 저장소/워크트리는 /tmp 에 남긴다(delete=0).
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    opts = {"--repo": None, "--good": None, "--bad": None, "--test": None, "--worktree": None}
    keep = "--keep" in argv
    timeout = 900
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in opts and i + 1 < len(argv):
            opts[a] = argv[i + 1]; i += 2; continue
        if a == "--timeout" and i + 1 < len(argv):
            timeout = int(float(argv[i + 1])); i += 2; continue
        if a == "--keep":
            i += 1; continue
        i += 1
    if not all(opts[k] for k in ("--repo", "--good", "--bad", "--test")):
        print(__doc__.strip())
        return 2
    res = bisect_isolated(opts["--repo"], opts["--good"], opts["--bad"], opts["--test"],
                          keep=keep, timeout=timeout, worktree=opts["--worktree"])
    res.pop("steps", None)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
