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

종료 코드: 0 성공, 2 인자·검사 실패, 3 충돌(겹침 — 사람 확인 필요), 4 검문 실패, 5 base_drift(CAS 충돌 — 원본 무손상)
"""
import argparse, hashlib, json, os, py_compile, shutil, subprocess, sys, tempfile, time

# 261230 P0-3: apply 직전 base(작업 시작 원본) ↔ 현재 운영 파일(target) SHA 대조(CAS)
#  구멍: base ↔ target 대조 0 → 그 사이 남이 고친 파일을 덮어쓸 수 있음(lost update).
#  수정: 다르면 덮어쓰지 않고 rc 5 BASE_DRIFT 로 거절(target 무손상 · 백업도 안 만짐).
#  롤백(1초): SAFE_MERGE_CAS_V1=0 → 기존 동작 100% 그대로.

def _cas_enabled():
    return os.getenv("SAFE_MERGE_CAS_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _cas_drift_msg(target, base_sha, target_sha):
    return json.dumps({"ok": False, "conflict": True, "reason": "BASE_DRIFT", "target": target,
                       "base_sha": base_sha[:16], "target_sha": target_sha[:16],
                       "message": "base 와 현재 운영 파일이 달라 덮어쓰지 않았습니다(그 사이 다른 수정이 있음)"},
                      ensure_ascii=False)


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
        # Independent bounded shadow comparison. Git remains authoritative.
        try:
            from zr_modules.three_way_merge_v1 import merge3_enabled, merge3 as shadow
            from pathlib import Path
            if merge3_enabled() and max(os.stat(p).st_size for p in (base, cur, b)) <= 32768:
                texts = [Path(p).read_text(encoding="utf8") for p in (base, cur, b)]
                if max(t.count("\n") for t in texts) <= 500:
                    verdict = shadow(*texts)
                    if not quiet and (not verdict.ok or verdict.merged_text != r.stdout):
                        print("WARN:merge3_disagreement", file=sys.stderr)
        except (ImportError, UnicodeError, OSError, ValueError, RecursionError):
            if not quiet:
                print("WARN:merge3_unavailable", file=sys.stderr)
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
    # 261230 P0-3 CAS: 적용 직전 base ↔ 현재 target SHA 대조 · 다르면 덮어쓰지 않고 rc 5.
    base_sha = None
    if _cas_enabled() and os.path.exists(ns.base):
        base_sha = _sha256(ns.base)
        if os.path.exists(ns.target):
            cur_sha = _sha256(ns.target)
            if cur_sha != base_sha:
                print(_cas_drift_msg(ns.target, base_sha, cur_sha))
                return 5
    merged = ns.target + ".merged.tmp." + str(os.getpid())
    if not merge3(ns.base, ns.a, ns.b, merged, quiet=False):
        try: os.remove(merged)
        except Exception: pass
        return 3
    if not check_file(merged):
        os.remove(merged); return 4
    # 병합·검문 중에 운영 파일이 바뀌었으면 역시 덮지 않는다(원본 무손상).
    if base_sha is not None and os.path.exists(ns.target):
        cur_sha2 = _sha256(ns.target)
        if cur_sha2 != base_sha:
            try: os.remove(merged)
            except Exception: pass
            print(_cas_drift_msg(ns.target, base_sha, cur_sha2))
            return 5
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
        # 261230 P0-3 CAS 시험: ① base==target 정상 적용 ② base!=target BASE_DRIFT 차단(원본 무손상) ③ =0 롤백
        import contextlib, io
        from types import SimpleNamespace as _NS
        old_cas = os.environ.get("SAFE_MERGE_CAS_V1")
        cas_ok = cas_drift = cas_rollback = False
        try:
            os.environ.pop("SAFE_MERGE_CAS_V1", None)
            f_live = os.path.join(td, "live.py"); open(f_live, "w", encoding="utf-8").write(base)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_ok = cmd_apply(_NS(base=f_base, a=f_a, b=f_b, target=f_live))
            cas_ok = (rc_ok == 0) and ("return x + 10" in open(f_live, encoding="utf-8").read())
            drift_txt = base + "\n# someone else edit\n"
            f_drift = os.path.join(td, "live_drift.py"); open(f_drift, "w", encoding="utf-8").write(drift_txt)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_d = cmd_apply(_NS(base=f_base, a=f_a, b=f_b, target=f_drift))
            cas_drift = (rc_d == 5) and (open(f_drift, encoding="utf-8").read() == drift_txt) and not any(
                x.startswith("live_drift.py.bak_spm_") for x in os.listdir(td))
            os.environ["SAFE_MERGE_CAS_V1"] = "0"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_rb = cmd_apply(_NS(base=f_base, a=f_a, b=f_b, target=f_drift))
            cas_rollback = (rc_rb == 0) and ("return x + 10" in open(f_drift, encoding="utf-8").read())
        finally:
            if old_cas is None:
                os.environ.pop("SAFE_MERGE_CAS_V1", None)
            else:
                os.environ["SAFE_MERGE_CAS_V1"] = old_cas
        ok_all = bool(ok_txt and ok_chk and conflict_blocked and cas_ok and cas_drift and cas_rollback)
        print(json.dumps({"ok": ok_all,
                          "interleaved_merge": ok_txt, "py_compile": ok_chk,
                          "conflict_blocked": conflict_blocked,
                          "cas_apply_ok": cas_ok, "cas_drift_blocked": cas_drift, "cas_rollback_ok": cas_rollback},
                         ensure_ascii=False))
        return 0 if ok_all else 2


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
