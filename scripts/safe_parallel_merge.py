#!/usr/bin/env python3
"""safe_parallel_merge.py — 임시 작업본 2개의 무손실 병합 (261219-271).

같은 대상 파일의 '다른 함수'를 서로 다른 일꾼이 /tmp/work_<ticket>/ 에서 고친 뒤
충돌 없이 한 파일로 합친다. 3-way 병합은 git merge-file 을 쓰고, 겹치는 구간이
있으면 쓰지 않고 rc 3 으로 멈춘다(무조건 덮어쓰기 금지).

쓰는 법
  safe_parallel_merge.py merge --base base.py --a ours.py --b theirs.py --out merged.py
  safe_parallel_merge.py apply --base base.py --a ours.py --b theirs.py --target live.py
  safe_parallel_merge.py check <merged.py>        # .py → py_compile, .js → node --check, .json → json.loads
  safe_parallel_merge.py selftest                 # 서로 다른 함수 수정 2본 무손실 병합 실증

종료 코드: 0 성공, 2 인자·검사 실패, 3 충돌(겹침 — 사람 확인 필요), 4 검문 실패
"""
import argparse, json, os, py_compile, shutil, subprocess, sys, tempfile, time


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw, timeout=60)


def merge3(base, a, b, out, quiet=False):
    """git merge-file 로 3-way 병합. rc 0 이면 out 에 쓰고 True, 충돌이면 False."""
    with tempfile.TemporaryDirectory(prefix="spm_") as td:
        cur = os.path.join(td, "cur")
        shutil.copyfile(a, cur)
        r = _run(["git", "merge-file", "-p", "--quiet", cur, base, b])
        if r.returncode != 0:
            if not quiet:
                print("CONFLICT: 겹치는 구간이 있어 병합하지 않았습니다. (git merge-file rc=%d)" % r.returncode)
                sys.stderr.write((r.stderr or "")[:400])
            return False
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        tmp = out + ".tmp." + str(os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(r.stdout)
        os.replace(tmp, out)
        return True


def check_file(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".py":
            py_compile.compile(path, doraise=True)
        elif ext == ".js":
            r = _run(["node", "--check", path])
            if r.returncode != 0:
                print("CHECK_FAIL", (r.stderr or "").strip()[:300]); return False
        elif ext == ".json":
            json.load(open(path, encoding="utf-8"))
        return True
    except Exception as e:
        print("CHECK_FAIL", type(e).__name__, e); return False


def cmd_merge(ns):
    if merge3(ns.base, ns.a, ns.b, ns.out):
        if not check_file(ns.out):
            print("CHECK_FAIL after merge", ns.out); return 4
        print(json.dumps({"ok": True, "out": ns.out, "conflict": False}, ensure_ascii=False))
        return 0
    print(json.dumps({"ok": False, "conflict": True, "out": None}, ensure_ascii=False))
    return 3


def cmd_apply(ns):
    """병합 후 검문 통과 시에만 대상 파일을 원자적으로 바꾼다(백업 남김)."""
    merged = ns.target + ".merged.tmp." + str(os.getpid())
    if not merge3(ns.base, ns.a, ns.b, merged, quiet=False):
        try: os.remove(merged)
        except Exception: pass
        return 3
    if not check_file(merged):
        os.remove(merged); return 4
    bak = ns.target + ".bak_spm_" + time.strftime("%Y%m%d_%H%M%S")
    if os.path.exists(ns.target):
        shutil.copy2(ns.target, bak)
    os.replace(merged, ns.target)
    print(json.dumps({"ok": True, "target": ns.target, "backup": bak}, ensure_ascii=False))
    return 0


def cmd_check(ns):
    ok = check_file(ns.path)
    print(json.dumps({"ok": ok, "path": ns.path}, ensure_ascii=False))
    return 0 if ok else 2


def cmd_selftest(ns):
    base = "def f1(x):\n    return x + 1\n\n\ndef f2(y):\n    return y * 2\n\n\ndef f3(z):\n    return z - 3\n"
    a = base.replace("return x + 1", "return x + 10")      # f1 만 수정
    b = base.replace("return z - 3", "return z - 30")      # f3 만 수정
    with tempfile.TemporaryDirectory(prefix="spm_t_") as td:
        f_base = os.path.join(td, "base.py"); f_a = os.path.join(td, "a.py")
        f_b = os.path.join(td, "b.py"); f_out = os.path.join(td, "out.py")
        for p, t in ((f_base, base), (f_a, a), (f_b, b)):
            open(p, "w", encoding="utf-8").write(t)
        if not merge3(f_base, f_a, f_b, f_out):
            print(json.dumps({"ok": False, "reason": "conflict on disjoint edits"})); return 2
        out = open(f_out, encoding="utf-8").read()
        ok_txt = ("return x + 10" in out) and ("return z - 30" in out) and ("return y * 2" in out)
        ok_chk = check_file(f_out)
        # 충돌 시험: 같은 함수를 다르게 고친 두 본은 병합 거부
        c1 = base.replace("return y * 2", "return y * 20")
        c2 = base.replace("return y * 2", "return y * 200")
        f_c1 = os.path.join(td, "c1.py"); f_c2 = os.path.join(td, "c2.py"); f_co = os.path.join(td, "co.py")
        open(f_c1, "w").write(c1); open(f_c2, "w").write(c2)
        conflict_blocked = not merge3(f_base, f_c1, f_c2, f_co, quiet=True) and not os.path.exists(f_co)
        print(json.dumps({"ok": bool(ok_txt and ok_chk and conflict_blocked),
                          "interleaved_merge": ok_txt, "py_compile": ok_chk,
                          "conflict_blocked": conflict_blocked}, ensure_ascii=False))
        return 0 if (ok_txt and ok_chk and conflict_blocked) else 2


def main():
    ap = argparse.ArgumentParser(description="임시 작업본 무손실 병합")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("merge", "apply"):
        sp = sub.add_parser(name)
        sp.add_argument("--base", required=True)
        sp.add_argument("--a", required=True)
        sp.add_argument("--b", required=True)
        if name == "merge":
            sp.add_argument("--out", required=True)
        else:
            sp.add_argument("--target", required=True)
    sp = sub.add_parser("check"); sp.add_argument("path")
    sub.add_parser("selftest")
    ns = ap.parse_args()
    return {"merge": cmd_merge, "apply": cmd_apply, "check": cmd_check, "selftest": cmd_selftest}["__" + ns.cmd if False else ns.cmd](ns)


if __name__ == "__main__":
    sys.exit(main())
