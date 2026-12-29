#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""review_only_auto_sandbox.py — REVIEW_ONLY 코드팩 자동 격리 시험 (261229).

REVIEW_ONLY 표시 팩이 들어오면 자동 티켓/자동 적용은 절대 하지 않고,
  /tmp/review_only_sandbox_* 격리 폴더에 풀어
    1) py_compile 구문 검사
    2) --selftest (bwrap: 루트 읽기전용 + /tmp 샌드박스만 쓰기 + 네트워크 차단, 15초 타임아웃)
    3) 대상 파일 충돌 여부 (실물 존재·내용 차이·444 잠금·core_lock 열림)
만 자동으로 실행하고 요약을 state/review_only_sandbox_latest.json 에 남긴다.

롤백(1초): REVIEW_ONLY_AUTO_SANDBOX_V1=0 → 아무것도 하지 않는다(파일·상태 변경 0).
"""
import argparse
import datetime
import hashlib
import json
import os
import py_compile
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ENV_FLAG = "REVIEW_ONLY_AUTO_SANDBOX_V1"
H = Path(os.environ.get("CP_HERMES_HOME", "/home/fred9303/.hermes"))
STATE = Path(os.environ.get("ROS_STATE_DIR", str(H / "state")))
LATEST = Path(os.environ.get("ROS_LATEST_PATH", str(STATE / "review_only_sandbox_latest.json")))
TMP_ROOT = os.environ.get("ROS_TMP_ROOT", "/tmp")
SCRIPTS = H / "scripts"
SELFTEST_TIMEOUT = int(os.environ.get("ROS_SELFTEST_TIMEOUT", "15") or 15)
MAX_SELFTEST_FILES = int(os.environ.get("ROS_MAX_SELFTEST_FILES", "3") or 3)
MAX_MEMBER = 512 * 1024
MAX_TOTAL = 8 * 1024 * 1024
MAX_ENTRIES = 96
CODE_EXT = (".py", ".sh", ".js", ".mjs", ".html", ".css", ".json")
_SAFE_REL = re.compile(r"^[A-Za-z0-9가-힣][A-Za-z0-9가-힣._\-/ ]{0,180}$")


def enabled():
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _valid_rel(rel):
    r = str(rel or "").replace("\\", "/").strip()
    if not r or r.startswith("/") or ".." in r.split("/"):
        return ""
    if not _SAFE_REL.match(r):
        return ""
    return r


def _zip_safe(path):
    """codepack_conveyor.read_zip_safe 우선 재사용, 없으면 같은 제한으로 직접 읽기."""
    try:
        import codepack_conveyor as cc
        files, sha, size = cc.read_zip_safe(path)
        return files, sha, size
    except Exception:
        pass
    p = Path(path)
    blob = p.read_bytes()
    if len(blob) > 2 * 1024 * 1024:
        raise ValueError("archive_budget")
    files = {}
    total = 0
    with zipfile.ZipFile(p) as z:
        infos = z.infolist()
        if not (1 <= len(infos) <= MAX_ENTRIES):
            raise ValueError("entry_limit")
        for i in infos:
            rel = _valid_rel(i.filename)
            if not rel or i.is_dir():
                raise ValueError("member_path:" + str(i.filename)[:40])
            if i.file_size > MAX_MEMBER:
                raise ValueError("member_budget:" + rel)
            total += i.file_size
            if total > MAX_TOTAL:
                raise ValueError("total_budget")
            files[rel] = z.read(i)
    return files, _sha(blob), len(blob)


def load_pack(path):
    """(files dict, sha256, size, kind). zip/txt 모두 지원(읽기만)."""
    p = Path(path)
    if p.suffix.lower() == ".zip":
        files, sha, size = _zip_safe(p)
        return files, sha, size, "zip"
    blob = p.read_bytes()
    files = {}
    try:
        import codepack_conveyor as cc
        files = cc.parse_txt_pack(blob.decode("utf-8", "ignore")) or {}
    except Exception:
        files = {}
    if not files:
        files = {p.name: blob}
    return files, _sha(blob), len(blob), "txt"


def extract_sandbox(files, tmp_root=None):
    """안전한 상대경로만 /tmp/review_only_sandbox_* 에 푼다. (격리 폴더 밖 쓰기 0)"""
    root = Path(tmp_root or TMP_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    sb = Path(tempfile.mkdtemp(prefix="review_only_sandbox_", dir=str(root)))
    extracted = []
    for rel in sorted(files):
        r = _valid_rel(rel)
        if not r:
            continue
        dst = sb / r
        if not str(dst.resolve()).startswith(str(sb.resolve()) + os.sep):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(files[rel])
        extracted.append(r)
    (sb / ".sandbox_home").mkdir(exist_ok=True)
    return sb, extracted


def syntax_check(sb, files):
    """py_compile (py) + bash -n (sh) + json.loads (json). 실행 0."""
    checked = 0
    failed = []
    for rel in sorted(files):
        r = _valid_rel(rel)
        if not r:
            continue
        p = sb / r
        low = r.lower()
        if low.endswith(".py"):
            checked += 1
            try:
                py_compile.compile(str(p), cfile=str(p) + "c", doraise=True)
            except Exception as e:
                failed.append({"file": r, "tool": "py_compile", "err": (str(e).splitlines() or [type(e).__name__])[-1][:220]})
        elif low.endswith(".sh"):
            checked += 1
            try:
                rr = subprocess.run(["bash", "-n", str(p)], capture_output=True, text=True, timeout=10)
                if rr.returncode != 0:
                    failed.append({"file": r, "tool": "bash -n", "err": (rr.stderr or "").strip()[:220]})
            except Exception as e:
                failed.append({"file": r, "tool": "bash -n", "err": type(e).__name__})
        elif low.endswith(".json"):
            checked += 1
            try:
                json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            except Exception as e:
                failed.append({"file": r, "tool": "json", "err": str(e)[:220]})
    return {"ok": len(failed) == 0, "checked": checked, "failed": failed[:10]}


def _bwrap_ok():
    b = shutil.which("bwrap")
    if not b:
        return ""
    try:
        r = subprocess.run([b, "--version"], capture_output=True, timeout=5)
        return b if r.returncode == 0 else ""
    except Exception:
        return ""


def _run_selftest_one(sb, rel, timeout, bwrap_bin):
    """한 파일 --selftest 를 격리 실행. bwrap 있으면 읽기전용 루트 + /tmp 만 쓰기 + net 차단."""
    t0 = time.monotonic()
    inner = "/tmp/" + rel
    if bwrap_bin:
        cmd = [
            bwrap_bin, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-net",
            "--bind", str(sb), "/tmp", "--chdir", "/tmp",
            "--clearenv",
            "--setenv", "HOME", "/tmp/.sandbox_home",
            "--setenv", "TMPDIR", "/tmp",
            "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin",
            "--setenv", "LANG", "C.UTF-8",
            "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            sys.executable, inner, "--selftest",
        ]
        iso = "bwrap:ro-root+tmp-only+netless"
    else:
        cmd = [sys.executable, str(sb / rel), "--selftest"]
        iso = "env-only"
    env = None
    cwd = None
    if not bwrap_bin:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(sb / ".sandbox_home"),
               "TMPDIR": str(sb), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
        cwd = str(sb)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
        rc, out, err, timed_out = r.returncode, r.stdout, r.stderr, False
    except subprocess.TimeoutExpired as e:
        rc, out, err, timed_out = 124, (e.stdout or b""), (e.stderr or b""), True
        if isinstance(out, bytes):
            out = out.decode("utf-8", "ignore")
        if isinstance(err, bytes):
            err = err.decode("utf-8", "ignore")
    except Exception as e:
        rc, out, err, timed_out = 125, "", type(e).__name__, False
    tail = ((out or "").strip() + " | " + (err or "").strip()).strip()[-320:]
    return {"file": rel, "rc": int(rc), "timeout": timed_out, "isolation": iso,
            "elapsed_ms": int((time.monotonic() - t0) * 1000), "out_tail": tail,
            "pass": bool(rc == 0 and not timed_out)}


def selftest_runs(sb, files, timeout=None, max_files=None):
    """`--selftest` 를 가진 .py 후보만 격리 실행(최대 N개, 각 15초 타임아웃)."""
    timeout = int(timeout or SELFTEST_TIMEOUT)
    max_files = int(max_files or MAX_SELFTEST_FILES)
    bwrap_bin = _bwrap_ok()
    cands = []
    for rel in sorted(files):
        r = _valid_rel(rel)
        if not r or not r.lower().endswith(".py"):
            continue
        txt = (sb / r).read_text(encoding="utf-8", errors="ignore")
        if "__main__" in txt and "selftest" in txt.lower():
            cands.append(r)
    details = []
    for rel in cands[:max_files]:
        details.append(_run_selftest_one(sb, rel, timeout, bwrap_bin))
    passed = sum(1 for d in details if d["pass"])
    return {"ran": len(details), "candidates": len(cands), "passed": passed,
            "failed": len(details) - passed,
            "timeout": sum(1 for d in details if d["timeout"]),
            "isolation": ("bwrap" if bwrap_bin else "env-only"),
            "details": details}


def _manifest_targets(files):
    """manifest( list / dict )에서 대상 파일·base/candidate sha 를 뽑는다. 없으면 []."""
    mname = ""
    for n in sorted(files):
        base = n.rsplit("/", 1)[-1].lower()
        if base in ("manifest.json", "patch_manifest.json", "pack_manifest.json"):
            mname = n
            break
    if not mname:
        return []
    try:
        obj = json.loads(files[mname].decode("utf-8", "ignore"))
    except Exception:
        return []
    rows = []

    def add(p, base="", cand="", member=""):
        p = str(p or "").strip().strip("`\"'")
        if not p:
            return
        rows.append({"target": p, "base_sha256": str(base or "").lower(),
                     "candidate_sha256": str(cand or "").lower(), "member": member})

    if isinstance(obj, list):
        for row in obj:
            if isinstance(row, dict):
                p = row.get("path") or row.get("target") or row.get("target_file")
                add(p, row.get("base_sha256", ""), row.get("candidate_sha256", ""),
                    row.get("file") or row.get("candidate_file") or "")
    elif isinstance(obj, dict):
        tgt = obj.get("target") or obj.get("target_file")
        if isinstance(tgt, str):
            add(tgt, obj.get("base_sha256") or obj.get("observed_current_source_sha256", ""),
                obj.get("candidate_sha256", ""), "")
        tgts = obj.get("targets")
        if isinstance(tgts, list):
            for row in tgts:
                if isinstance(row, dict):
                    add(row.get("path") or row.get("target"), row.get("base_sha256", ""),
                        row.get("candidate_sha256", ""), row.get("file") or "")
                elif isinstance(row, str):
                    add(row)
        elif isinstance(tgts, dict):
            for k, v in tgts.items():
                if isinstance(v, dict):
                    add(k, v.get("base_sha256", ""), v.get("candidate_sha256", ""), "")
                else:
                    add(k)
    return rows


def _core_lock_open_text():
    try:
        r = subprocess.run([sys.executable, str(SCRIPTS / "core_lock.py"), "status", "--json"],
                           capture_output=True, text=True, timeout=8)
        if r.returncode == 0:
            return (r.stdout or "")[:20000]
    except Exception:
        pass
    return ""


def conflict_check(files, live_root=None, sb=None):
    """대상 파일 충돌 점검 — 실물 존재/내용 차이/base drift/core_lock 열림/444 잠금."""
    live_root = Path(live_root or H)
    targets = _manifest_targets(files)
    seen = set()
    for t in targets:
        seen.add(t["target"])
    # manifest 에 대상이 없으면: 팩 안 코드 파일 이름으로 실물 대조
    if not targets:
        for rel in sorted(files):
            r = _valid_rel(rel)
            if r and r.lower().endswith((".py", ".sh")) and r.rsplit("/", 1)[-1].lower() not in ("setup.py",):
                targets.append({"target": r, "base_sha256": "", "candidate_sha256": "", "member": r})
    lock_txt = _core_lock_open_text()
    details, conflicts = [], []
    for t in targets[:24]:
        tgt = t["target"]
        base = t["target"].rsplit("/", 1)[-1]
        if not base:
            continue
        cand_bytes = None
        for key in (t.get("member"), tgt, base):
            if key and key in files:
                cand_bytes = files[key]
                break
        if cand_bytes is None:
            for n, b in files.items():
                if n.rsplit("/", 1)[-1] == base:
                    cand_bytes = b
                    break
        cand_sha = _sha(cand_bytes) if cand_bytes is not None else (t.get("candidate_sha256") or "")
        live_cands = [live_root / tgt, live_root / "scripts" / base, live_root / "services" / "runtime" / tgt]
        live = next((p for p in live_cands if p.is_file()), None)
        item = {"target": tgt, "member_sha": cand_sha[:16], "live": str(live) if live else ""}
        if live is None:
            item["status"] = "new_file"
            item["conflict"] = False
        else:
            try:
                lb = live.read_bytes()
                lsha = _sha(lb)
                mode = stat.S_IMODE(live.stat().st_mode)
                item.update({"live_sha": lsha[:16], "mode": oct(mode)[2:], "locked_444": (mode & 0o222) == 0})
                if t.get("base_sha256") and len(t["base_sha256"]) == 64:
                    if lsha == t["base_sha256"]:
                        item["status"] = "base_match"
                        item["conflict"] = False
                    elif cand_sha and lsha == cand_sha:
                        item["status"] = "already_applied"
                        item["conflict"] = False
                    else:
                        item["status"] = "base_drift"
                        item["conflict"] = True
                elif cand_bytes is not None:
                    if lsha == _sha(cand_bytes):
                        item["status"] = "same"
                        item["conflict"] = False
                    else:
                        item["status"] = "exists_differs"
                        item["conflict"] = True
                else:
                    item["status"] = "live_exists"
                    item["conflict"] = False
            except OSError as e:
                item.update({"status": "read_error", "err": type(e).__name__, "conflict": False})
        if lock_txt and (tgt in lock_txt or ('"' + str(live) + '"') in lock_txt or (live is not None and str(live) in lock_txt)):
            item["core_lock_open"] = True
            item["conflict"] = True
        if item["conflict"]:
            conflicts.append({"target": tgt, "kind": item["status"] + ("+core_lock_open" if item.get("core_lock_open") else "")})
        details.append(item)
    return {"ok": len(conflicts) == 0, "checked": len(details), "conflicts": conflicts[:10], "details": details}


def _write_state(summary, state_path=None, seen_key=None, seen_val=None):
    p = Path(state_path or LATEST)
    p.parent.mkdir(parents=True, exist_ok=True)
    recent = []
    seen = {}
    try:
        if p.exists():
            old = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(old.get("recent"), list):
                recent = old["recent"][-9:]
            if isinstance(old.get("seen"), dict):
                seen = old["seen"]
    except Exception:
        recent, seen = [], {}
    recent.append({"name": summary["pack"]["name"], "sha8": summary["pack"]["sha8"],
                   "verdict": summary["verdict"], "at": summary["generated_at"]})
    summary["recent"] = recent[-10:]
    if seen_key:
        seen[seen_key] = seen_val or {"at": summary["generated_at"], "verdict": summary["verdict"],
                                       "name": summary["pack"]["name"], "sha8": summary["pack"]["sha8"]}
    if len(seen) > 300:
        for k in list(seen)[:len(seen) - 300]:
            seen.pop(k, None)
    if seen:
        summary["seen"] = seen
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return str(p)


def _file_key(p):
    try:
        st = os.stat(str(p))
        return "%s|%d|%d" % (Path(p).name, st.st_size, st.st_mtime_ns)
    except OSError:
        return ""


def run_pack_if_new(pack_path, filename="", source="", state_path=None, **kw):
    """박스 스캔용 — 같은 파일(이름·크기·mtime)은 이미 봤으면 건너뛴다. REVIEW_ONLY 일 때만 격리 시험."""
    if not enabled():
        return None
    p = Path(pack_path)
    if not p.is_file():
        return None
    key = _file_key(p)
    sp = Path(state_path or LATEST)
    try:
        if sp.exists() and key:
            old = json.loads(sp.read_text(encoding="utf-8"))
            if key in (old.get("seen") or {}):
                return None
    except Exception:
        pass
    try:
        files, sha, size, kind = load_pack(p)
    except Exception:
        return None
    try:
        import codepack_conveyor as cc
        hits = cc.detect_review_only(files, filename or p.name)
    except Exception:
        hits = []
    if not hits:
        try:
            sp.parent.mkdir(parents=True, exist_ok=True)
            old = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
            seen = old.get("seen") if isinstance(old.get("seen"), dict) else {}
            if key:
                seen[key] = {"skip": "not_review_only", "at": now_iso(), "name": p.name}
                old["seen"] = seen
                tmp = sp.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp, sp)
        except Exception:
            pass
        return None
    rec = run_pack(p, filename=filename or p.name, source=source, hits=hits, state_path=state_path, **kw)
    return rec


def run_pack(pack_path, filename="", source="", hits=None, state_path=None,
             keep_sandbox=False, tmp_root=None, live_root=None):
    """REVIEW_ONLY 팩 1건 격리 시험 → 요약 dict 반환·상태 JSON 저장. 티켓 0·적용 0."""
    if not enabled():
        return {"disabled": True, "flag": ENV_FLAG + "=0"}
    t0 = time.monotonic()
    p = Path(pack_path)
    name = filename or p.name
    try:
        files, sha, size, kind = load_pack(p)
    except Exception as e:
        rec = {"v": 1, "generated_at": now_iso(), "flag": ENV_FLAG, "enabled": True,
               "pack": {"name": name, "path": str(p), "sha256": "", "sha8": "", "size": 0, "kind": ""},
               "error": "load_fail:" + type(e).__name__ + ":" + str(e)[:120],
               "verdict": "FAIL", "auto_ticket": False, "auto_apply": False}
        return rec
    if hits is None:
        try:
            import codepack_conveyor as cc
            hits = cc.detect_review_only(files, name)
        except Exception:
            hits = []
    sb, extracted = extract_sandbox(files, tmp_root=tmp_root)
    try:
        syn = syntax_check(sb, files)
        st = selftest_runs(sb, files)
        conf = conflict_check(files, live_root=live_root, sb=sb)
        if not syn["ok"]:
            verdict = "FAIL"
        elif st["failed"] or not conf["ok"]:
            verdict = "WARN"
        else:
            verdict = "PASS"
        rec = {
            "v": 1,
            "generated_at": now_iso(),
            "flag": ENV_FLAG,
            "enabled": True,
            "pack": {"name": name, "path": str(p), "sha256": sha, "sha8": sha[:8], "size": size,
                     "kind": kind, "source": source, "members": len(files)},
            "review_only_hits": list(hits or []),
            "sandbox_dir": str(sb),
            "extracted": extracted[:40],
            "syntax": syn,
            "selftest": st,
            "conflict": conf,
            "verdict": verdict,
            "auto_ticket": False,
            "auto_apply": False,
            "duration_ms": int((time.monotonic() - t0) * 1000),
        }
        rec["state_file"] = _write_state(rec, state_path=state_path, seen_key=_file_key(p),
                                         seen_val={"at": rec["generated_at"], "verdict": verdict,
                                                   "name": name, "sha8": sha[:8]})
        return rec
    finally:
        if not keep_sandbox:
            shutil.rmtree(sb, ignore_errors=True)


# ────────────────────────────── 자체시험 ──────────────────────────────
def _mk_zip(path, members, manifest=None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in members.items():
            z.writestr(n, b)
        if manifest is not None:
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))


def selftest():
    passed = failed = 0

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("[PASS] " + name)
        else:
            failed += 1
            print("[FAIL] %s :: %s" % (name, str(detail)[:400]))

    old_env = os.environ.get(ENV_FLAG)
    try:
        with tempfile.TemporaryDirectory(prefix="ros_selftest_") as td:
            tdp = Path(td)
            home = tdp / "home"
            (home / "scripts").mkdir(parents=True)
            state = home / "state" / "review_only_sandbox_latest.json"
            tmproot = tdp / "tmproot"
            tmproot.mkdir()
            os.environ[ENV_FLAG] = "1"
            good_py = ("import sys\n"
                       "def main():\n    print('SELFTEST_OK')\n    return 0\n"
                       "if __name__ == '__main__':\n"
                       "    if '--selftest' in sys.argv:\n        raise SystemExit(main())\n")
            zp = tdp / "REVIEW_ONLY_DEMO_GOOD_v1.zip"
            _mk_zip(zp, {"demo_good.py": good_py.encode(),
                         "README.md": b"# review delivered\nREVIEW_ONLY demo\n"},
                    {"kind": "REVIEW_ONLY", "target": "scripts/demo_good.py", "rollback": "DEMO_FLAG_V1=0"})
            r = run_pack(zp, state_path=state, tmp_root=tmproot, live_root=home)
            check("good_syntax_ok", r["syntax"]["ok"] is True and r["syntax"]["checked"] >= 1 and not r["syntax"]["failed"], r["syntax"])
            check("good_selftest_pass", r["selftest"]["ran"] == 1 and r["selftest"]["passed"] == 1,
                  r["selftest"])
            check("good_isolation_bwrap", r["selftest"]["isolation"] == "bwrap", r["selftest"].get("isolation"))
            check("good_verdict_pass", r["verdict"] == "PASS", r["verdict"])
            check("good_no_ticket_no_apply", r["auto_ticket"] is False and r["auto_apply"] is False)
            check("good_sandbox_under_tmproot", str(tmproot) in r["sandbox_dir"], r["sandbox_dir"])
            check("good_state_written", state.is_file(), str(state))
            sj = json.loads(state.read_text(encoding="utf-8"))
            check("good_state_shape", sj.get("verdict") == "PASS" and sj["pack"]["sha8"] == r["pack"]["sha8"])

            # 구문 오류 팩 → FAIL
            zb = tdp / "REVIEW_ONLY_DEMO_BAD_v1.zip"
            _mk_zip(zb, {"broken.py": b"def f(:\n    pass\n"})
            r2 = run_pack(zb, state_path=state, tmp_root=tmproot, live_root=home)
            check("bad_syntax_fail", r2["syntax"]["ok"] is False and r2["verdict"] == "FAIL", r2["syntax"])

            # 네트워크 시도 selftest → 격리로 차단되어 실패 기록
            znet = tdp / "REVIEW_ONLY_DEMO_NET_v1.zip"
            net_py = ("import sys, socket\n"
                      "if __name__ == '__main__':\n"
                      "    if '--selftest' in sys.argv:\n"
                      "        s = socket.create_connection(('1.1.1.1', 80), timeout=2)\n"
                      "        print('NET_ALLOWED'); raise SystemExit(0)\n")
            _mk_zip(znet, {"net_try.py": net_py.encode()})
            r3 = run_pack(znet, state_path=state, tmp_root=tmproot, live_root=home)
            check("net_selftest_blocked", r3["selftest"]["ran"] == 1 and r3["selftest"]["failed"] == 1,
                  r3["selftest"])
            check("net_not_pass", r3["verdict"] == "WARN", r3["verdict"])

            # 쓰기 시도 selftest (HOME 밖 /home 쓰기) → 차단
            zwr = tdp / "REVIEW_ONLY_DEMO_WRITE_v1.zip"
            wr_py = ("import sys, os\n"
                     "if __name__ == '__main__':\n"
                     "    if '--selftest' in sys.argv:\n"
                     "        open('/home/fred9303/.hermes_ros_should_not_exist','w').write('x')\n"
                     "        print('WRITE_ALLOWED'); raise SystemExit(0)\n")
            _mk_zip(zwr, {"write_try.py": wr_py.encode()})
            r4 = run_pack(zwr, state_path=state, tmp_root=tmproot, live_root=home)
            check("write_selftest_blocked", r4["selftest"]["ran"] == 1 and r4["selftest"]["failed"] == 1,
                  r4["selftest"])
            check("write_no_file_created", not os.path.exists("/home/fred9303/.hermes_ros_should_not_exist"))

            # 타임아웃 15초 설정 확인용: 1초 타임아웃 모듈 변수 직접 시험
            zsl = tdp / "REVIEW_ONLY_DEMO_SLOW_v1.zip"
            slow_py = ("import sys, time\n"
                       "if __name__ == '__main__':\n"
                       "    if '--selftest' in sys.argv:\n"
                       "        time.sleep(5); raise SystemExit(0)\n")
            _mk_zip(zsl, {"slow_try.py": slow_py.encode()})
            sb_slow, _ = extract_sandbox({"slow_try.py": slow_py.encode()}, tmp_root=str(tmproot))
            try:
                rr = selftest_runs(sb_slow, {"slow_try.py": slow_py.encode()}, timeout=1, max_files=1)
                check("timeout_recorded", rr["timeout"] == 1 and rr["failed"] == 1, rr)
            finally:
                shutil.rmtree(sb_slow, ignore_errors=True)

            # 충돌 검사: 실물 파일이 다르면 exists_differs
            (home / "scripts" / "demo_good.py").write_text("print('live other')\n", encoding="utf-8")
            r5 = run_pack(zp, state_path=state, tmp_root=tmproot, live_root=home)
            check("conflict_detected", r5["conflict"]["checked"] == 1 and r5["conflict"]["ok"] is False,
                  r5["conflict"])
            check("conflict_verdict_warn", r5["verdict"] == "WARN", r5["verdict"])

            # run_pack_if_new: 첫 1회만 시험(같은 파일 두 번째는 None), REVIEW_ONLY 아닌 팩은 skip
            zp2 = tdp / "REVIEW_ONLY_DEMO_IFNEW_v1.zip"
            _mk_zip(zp2, {"ifnew_demo.py": b"x = 1\n"})
            r7 = run_pack_if_new(zp2, state_path=state, tmp_root=tmproot, live_root=home)
            check("if_new_first_runs", isinstance(r7, dict) and r7.get("verdict") in ("PASS", "WARN"), r7)
            r8 = run_pack_if_new(zp2, state_path=state, tmp_root=tmproot, live_root=home)
            check("if_new_second_skips", r8 is None, r8)
            znot = tdp / "PLAIN_PACK_v1.zip"
            _mk_zip(znot, {"plain.py": b"x = 1\n"})
            r9 = run_pack_if_new(znot, state_path=state, tmp_root=tmproot, live_root=home)
            check("if_new_non_review_skips", r9 is None, r9)

            # 롤백 스위치 =0 → 아무것도 안 함
            before = state.read_text(encoding="utf-8")
            os.environ[ENV_FLAG] = "0"
            r6 = run_pack(zp, state_path=state, tmp_root=tmproot, live_root=home)
            after = state.read_text(encoding="utf-8")
            check("flag_off_noop", r6.get("disabled") is True and before == after, r6)
    finally:
        if old_env is None:
            os.environ.pop(ENV_FLAG, None)
        else:
            os.environ[ENV_FLAG] = old_env
    print(json.dumps({"selftest": True, "passed": passed, "failed": failed,
                      "ok": failed == 0}, ensure_ascii=False))
    return 0 if failed == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default="")
    ap.add_argument("--filename", default="")
    ap.add_argument("--source", default="")
    ap.add_argument("--state", default="")
    ap.add_argument("--tmp-root", default="")
    ap.add_argument("--live-root", default="")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not enabled():
        print(json.dumps({"ok": True, "disabled": True, "flag": ENV_FLAG + "=0"}, ensure_ascii=False))
        return 0
    if not args.pack:
        ap.error("--pack 또는 --selftest 필요")
    rec = run_pack(args.pack, filename=args.filename, source=args.source,
                   state_path=args.state or None, keep_sandbox=args.keep,
                   tmp_root=args.tmp_root or None, live_root=args.live_root or None)
    if "error" in rec and "verdict" not in rec:
        print(json.dumps(rec, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": rec.get("verdict") != "FAIL", "verdict": rec.get("verdict"),
                      "pack": rec.get("pack", {}).get("name"),
                      "sha8": rec.get("pack", {}).get("sha8"),
                      "syntax_ok": rec.get("syntax", {}).get("ok"),
                      "selftest": {"ran": rec.get("selftest", {}).get("ran"),
                                   "passed": rec.get("selftest", {}).get("passed"),
                                   "failed": rec.get("selftest", {}).get("failed")},
                      "conflict_ok": rec.get("conflict", {}).get("ok"),
                      "conflicts": rec.get("conflict", {}).get("conflicts"),
                      "auto_ticket": False, "auto_apply": False,
                      "state_file": rec.get("state_file")}, ensure_ascii=False))
    return 0 if rec.get("verdict") != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
