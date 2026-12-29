#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""approved_pack_apply.py — 3조건 통과 패치 승인 1번 반영 도우미 (261229).

기본값은 --dry-run 뿐이다(아무것도 바꾸지 않는다).
명시적 `--apply <pack>` 일 때만 아래 3조건을 모두 통과하면 안전 적용한다.
  ① 독립 검사 PASS 영수증 — 팩 sha256 일치 · verdict PASS · independent true · checks 모두 true
  ② ~/.hermes/backups/ 아래 자동 백업 + SHA256 — 원본=백업 해시검증, backup_manifest.json 기록
  ③ 롤백 스위치 존재 — manifest 에 선언(예: FOO_V1=0) + 후보 코드 안에 스위치 이름 실재
하나라도 빠지면 즉시 rc=2 차단(라이브 변경 0).

롤백(1초): APPROVED_PACK_APPLY_V1=0 → 아무 동작도 하지 않는다.
백업 복원: python3 approved_pack_apply.py --rollback <apply_id>

승인 팩( zip ) 계약:
  manifest.json — list 행 또는 dict
    list: [{"id":"...","path":"scripts/x.py","base_sha256":"64hex","candidate_sha256":"64hex",
            "rollback_env":"FOO_V1=0"}]
    dict: {"target":"scripts/x.py","base_sha256":"...","candidate_sha256":"...","rollback_env":"FOO_V1=0"}
  후보 내용: zip 안에 대상 경로(또는 같은 파일이름) 멤버가 들어 있어야 한다.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ENV_FLAG = "APPROVED_PACK_APPLY_V1"
H = Path(os.environ.get("CP_HERMES_HOME", "/home/fred9303/.hermes"))
TARGET_ROOT = Path(os.environ.get("APA_TARGET_ROOT", str(H)))
BACKUP_ROOT = Path(os.environ.get("APA_BACKUP_ROOT", str(H / "backups" / "approved_pack_apply")))
RECEIPTS_DIR = Path(os.environ.get("APA_RECEIPTS_DIR", str(H / "state" / "approved_pack_receipts")))
STATE_LATEST = Path(os.environ.get("APA_STATE_PATH", str(H / "state" / "approved_pack_apply_latest.json")))
_SW_RE = re.compile(r"\b([A-Z][A-Z0-9_]{2,})\s*(?:=|:)\s*0\b")
_SW_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")


def enabled():
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _read_pack(path):
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(str(p))
    blob = p.read_bytes()
    sha = _sha(blob)
    if p.suffix.lower() == ".zip":
        files = {}
        total = 0
        with zipfile.ZipFile(p) as z:
            infos = z.infolist()
            if not (1 <= len(infos) <= 128):
                raise ValueError("entry_limit")
            for i in infos:
                n = i.filename.replace("\\", "/")
                if i.is_dir():
                    continue
                if n.startswith("/") or ".." in n.split("/") or i.file_size > 1024 * 1024:
                    raise ValueError("member_path:" + n[:60])
                total += i.file_size
                if total > 8 * 1024 * 1024:
                    raise ValueError("total_budget")
                files[n] = z.read(i)
    else:
        files = {p.name: blob}
    return files, sha, len(blob)


def _find_manifest(files):
    for n in sorted(files):
        if n.rsplit("/", 1)[-1].lower() in ("manifest.json", "patch_manifest.json", "pack_manifest.json"):
            try:
                return n, json.loads(files[n].decode("utf-8", "ignore"))
            except Exception:
                return n, None
    return "", None


def _extract_switches(obj):
    """manifest 전체에서 롤백 스위치 이름을 모은다."""
    out = []

    def scan(v):
        if isinstance(v, dict):
            for k, vv in v.items():
                if str(k).lower() in ("rollback_env", "rollback_switch", "rollback", "safe_off", "rollback_flag"):
                    s = str(vv or "")
                    m = _SW_RE.search(s)
                    if m:
                        out.append(m.group(1))
                    elif _SW_NAME_RE.match(s.strip()):
                        out.append(s.strip())
                elif isinstance(vv, (dict, list)):
                    scan(vv)
        elif isinstance(v, list):
            for x in v:
                scan(x)

    scan(obj)
    seen = []
    for s in out:
        if s not in seen:
            seen.append(s)
    return seen


def _parse_targets(files, man):
    """[(target_path, candidate_bytes, base_sha, cand_sha)] — 후보 멤버가 없으면 candidate None."""
    rows = []
    if isinstance(man, list):
        rows = [r for r in man if isinstance(r, dict)]
    elif isinstance(man, dict):
        if isinstance(man.get("target") or man.get("target_file"), str):
            rows = [dict(man, path=(man.get("target") or man.get("target_file")))]
        elif isinstance(man.get("targets"), list):
            rows = [dict(r, path=(r.get("path") or r.get("target"))) for r in man["targets"] if isinstance(r, dict)]
        elif isinstance(man.get("targets"), dict):
            rows = [dict(v, path=k) for k, v in man["targets"].items() if isinstance(v, dict)]
    out = []
    for r in rows:
        tgt = str(r.get("path") or r.get("target") or "").strip().strip("`\"'")
        if not tgt or tgt.startswith("/") or ".." in tgt.split("/"):
            continue
        base = str(r.get("base_sha256") or r.get("observed_current_source_sha256") or "").strip().lower()
        cand = str(r.get("candidate_sha256") or "").strip().lower()
        member = ""
        for k in (r.get("file"), r.get("candidate_file"), tgt, tgt.rsplit("/", 1)[-1]):
            if k and k in files and not str(k).lower().endswith(".json"):
                member = k
                break
        if not member:
            base_name = tgt.rsplit("/", 1)[-1]
            for n in files:
                if n.rsplit("/", 1)[-1] == base_name:
                    member = n
                    break
        out.append({"target": tgt, "member": member,
                    "data": files.get(member) if member else None,
                    "base_sha256": base, "candidate_sha256": cand})
    return out


def _resolve_receipt(pack_sha, receipt_arg, receipts_dir):
    if receipt_arg:
        p = Path(receipt_arg)
        return p if p.is_file() else None
    d = Path(receipts_dir)
    if d.is_dir():
        direct = d / (pack_sha + ".json")
        if direct.is_file():
            return direct
        for p in sorted(d.glob("*.json")):
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            rs = str(obj.get("pack_sha256") or obj.get("pack_sha") or obj.get("sha256") or "").lower()
            if rs == pack_sha:
                return p
    return None


def _validate_receipt(path, pack_sha):
    if path is None:
        return False, "receipt_missing"
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as e:
        return False, "receipt_unreadable:" + type(e).__name__
    if not isinstance(obj, dict):
        return False, "receipt_not_object"
    rs = str(obj.get("pack_sha256") or obj.get("pack_sha") or obj.get("sha256") or "").lower()
    if rs != pack_sha:
        return False, "receipt_pack_sha_mismatch"
    if str(obj.get("verdict") or "").upper() != "PASS":
        return False, "receipt_verdict_not_pass"
    if obj.get("independent") is not True:
        return False, "receipt_not_independent"
    checks = obj.get("checks")
    if not isinstance(checks, dict) or not checks or not all(v is True for v in checks.values()):
        return False, "receipt_checks_not_all_pass"
    if not str(obj.get("checked_at") or "").strip():
        return False, "receipt_checked_at_missing"
    return True, "independent PASS receipt:%s" % Path(path).name


def _norm_target(tgt):
    t = str(tgt or "").replace("\\", "/").strip().strip("`\"'")
    if not t or t.startswith("/") or ".." in t.split("/"):
        return ""
    if t.startswith("~"):
        return ""
    parts = [p for p in t.split("/") if p and p != "."]
    return "/".join(parts)


def _evaluate(pack_path, receipt_arg="", receipts_dir=None, target_root=None, backup_root=None,
              apply=False):
    """3조건 평가 + (apply=True 면) 백업·적용까지. dict 반환."""
    files, sha, size = _read_pack(pack_path)
    mname, man = _find_manifest(files)
    if man is None:
        raise ValueError("manifest_missing_or_bad")
    targets = _parse_targets(files, man)
    if not targets:
        raise ValueError("no_targets")
    switches = _extract_switches(man)
    tr = Path(target_root or TARGET_ROOT)
    br = Path(backup_root or BACKUP_ROOT)
    res = {"v": 1, "ts": now_iso(), "mode": "apply" if apply else "dry-run",
           "pack": {"path": str(pack_path), "name": Path(pack_path).name, "sha256": sha,
                    "sha8": sha[:8], "size": size, "manifest": mname},
           "conditions": [], "targets": [], "switches": switches}
    # ── 조건 ① 독립 검사 PASS 영수증 ──
    rp = _resolve_receipt(sha, receipt_arg, receipts_dir or RECEIPTS_DIR)
    ok1, why1 = _validate_receipt(rp, sha)
    res["conditions"].append({"id": 1, "name": "independent_check_receipt", "ok": bool(ok1),
                              "detail": why1, "receipt": str(rp) if rp else ""})
    # ── 조건 ③ 롤백 스위치 존재 ──
    cand_text = b"\n".join((t["data"] or b"") for t in targets).decode("utf-8", "ignore")
    hit_sw = [s for s in switches if s in cand_text]
    ok3 = bool(switches) and bool(hit_sw)
    why3 = ("switch=%s in_candidate=%s" % (",".join(switches), ",".join(hit_sw))) if switches else "rollback_switch_not_declared"
    res["conditions"].append({"id": 3, "name": "rollback_switch", "ok": bool(ok3), "detail": why3})
    # 대상 해석 + 무결성 점검(기준선 drift·후보 sha)
    integ_errors = []
    for t in targets:
        rel = _norm_target(t["target"])
        if not rel:
            integ_errors.append("bad_path:" + str(t["target"])[:60])
            continue
        live = tr / rel
        try:
            live_res = live.resolve()
            if not str(live_res).startswith(str(tr.resolve()) + os.sep):
                integ_errors.append("path_escape:" + rel)
                continue
        except Exception:
            integ_errors.append("path_err:" + rel)
            continue
        item = {"target": rel, "live": str(live), "exists": live.is_file()}
        if t["data"] is None:
            integ_errors.append("candidate_member_missing:" + rel)
            continue
        csha = _sha(t["data"])
        item["candidate_sha256"] = csha
        if t["candidate_sha256"] and t["candidate_sha256"] != csha:
            integ_errors.append("candidate_sha_mismatch:" + rel)
        if live.is_file():
            lb = live.read_bytes()
            lsha = _sha(lb)
            item["before_sha256"] = lsha
            item["mode"] = oct(stat.S_IMODE(live.stat().st_mode))[2:]
            item["locked_readonly"] = (stat.S_IMODE(live.stat().st_mode) & 0o222) == 0
            if t["base_sha256"] and len(t["base_sha256"]) == 64 and lsha not in (t["base_sha256"], csha):
                integ_errors.append("base_drift:" + rel)
        else:
            item["before_sha256"] = ""
        res["targets"].append(item)
    res["integrity"] = {"ok": len(integ_errors) == 0, "errors": integ_errors[:10]}
    pre_ok = bool(ok1 and ok3 and res["integrity"]["ok"])
    # ── 조건 ② 백업 + SHA (apply 때만 실제 백업 · ①②③ 중 하나라도 실패면 백업도 하지 않고 즉시 차단) ──
    if apply and not pre_ok:
        res["conditions"].append({"id": 2, "name": "backup_plus_sha", "ok": False,
                                  "detail": "skipped: condition 1/3/integrity failed -> 즉시 차단(백업·적용 0)"})
        res["conditions"] = sorted(res["conditions"], key=lambda c: c["id"])
        res["all_ok"] = False
        res["blocked"] = [c["name"] for c in res["conditions"] if not c["ok"]]
        if not res["integrity"]["ok"]:
            res["blocked"].append("integrity:" + ",".join(integ_errors[:3]))
        res["rc"] = 2
        res["applied"] = []
        return res
    if apply:
        apply_id = time.strftime("%Y%m%d_%H%M%S") + "_" + sha[:8]
        bdir = br / apply_id
        man_files = []
        ok2, why2 = True, ""
        try:
            bdir.mkdir(parents=True, exist_ok=True)
            for item in res["targets"]:
                if not item["exists"]:
                    man_files.append({"target": item["target"], "existed": False,
                                      "orig_sha256": "", "backup_rel": "", "mode": ""})
                    continue
                src = Path(item["live"])
                orig = src.read_bytes()
                osha = _sha(orig)
                bp = bdir / "files" / item["target"]
                bp.parent.mkdir(parents=True, exist_ok=True)
                bp.write_bytes(orig)
                bsha = _sha(bp.read_bytes())
                if bsha != osha:
                    raise IOError("backup_sha_mismatch:" + item["target"])
                item["backup"] = str(bp)
                man_files.append({"target": item["target"], "existed": True, "orig_sha256": osha,
                                  "backup_rel": str(Path("files") / item["target"]),
                                  "mode": item.get("mode", "")})
            bm = {"schema": "APPROVED_PACK_APPLY_BACKUP_V1", "apply_id": apply_id,
                  "created_at": now_iso(), "pack_sha256": sha, "pack_name": Path(pack_path).name,
                  "files": man_files}
            (bdir / "backup_manifest.json").write_text(json.dumps(bm, ensure_ascii=False, indent=2),
                                                        encoding="utf-8")
            why2 = "backup_dir=%s files=%d sha_verified=true" % (bdir, sum(1 for f in man_files if f["existed"]))
            res.update({"apply_id": apply_id, "backup_dir": str(bdir),
                        "backup_manifest": str(bdir / "backup_manifest.json")})
        except Exception as e:
            ok2, why2 = False, "backup_fail:%s:%s" % (type(e).__name__, str(e)[:100])
        res["conditions"].append({"id": 2, "name": "backup_plus_sha", "ok": bool(ok2), "detail": why2})
    else:
        n_exist = sum(1 for t in res["targets"] if t["exists"])
        ok2 = res["integrity"]["ok"]
        why2 = "would_backup=%d (dry-run: 실제 백업 안 함) backup_root=%s" % (n_exist, br)
        res["conditions"].append({"id": 2, "name": "backup_plus_sha", "ok": bool(ok2), "detail": why2})
    res["conditions"] = sorted(res["conditions"], key=lambda c: c["id"])
    all_ok = all(c["ok"] for c in res["conditions"]) and res["integrity"]["ok"]
    res["all_ok"] = bool(all_ok)
    res["blocked"] = [c["name"] for c in res["conditions"] if not c["ok"]]
    if not res["integrity"]["ok"]:
        res["blocked"].append("integrity:" + ",".join(integ_errors[:3]))
    if not apply:
        res["would_apply"] = bool(all_ok)
        res["rc"] = 0
        return res
    if not all_ok:
        res["rc"] = 2
        res["applied"] = []
        return res
    # ── 3조건 통과 → 안전 적용 ──
    applied = []
    try:
        for item, t in zip(res["targets"], targets):
            live = Path(item["live"])
            data = t["data"]
            live.parent.mkdir(parents=True, exist_ok=True)
            tmp = live.parent / (".apa_tmp_" + str(os.getpid()) + "_" + live.name)
            tmp.write_bytes(data)
            old_mode = None
            if item["exists"]:
                old_mode = stat.S_IMODE(live.stat().st_mode)
                if old_mode & 0o222 == 0:
                    os.chmod(live, old_mode | 0o200)
            elif live.suffix.lower() in (".sh", ".bash"):
                old_mode = 0o755
            os.replace(tmp, live)
            if old_mode is not None:
                os.chmod(live, old_mode)
            new_sha = _sha(live.read_bytes())
            if new_sha != item["candidate_sha256"]:
                raise IOError("post_sha_mismatch:" + item["target"])
            item["after_sha256"] = new_sha
            applied.append({"target": item["target"], "before_sha256": item.get("before_sha256", ""),
                            "after_sha256": new_sha, "backup": item.get("backup", "")})
        res["applied"] = applied
        res["rc"] = 0
        res["rollback_cmd"] = ("python3 %s --rollback %s" % (Path(__file__).name, res["apply_id"]))
        _write_state(res)
    except Exception as e:
        res["applied"] = applied
        res["error"] = "apply_fail:%s:%s" % (type(e).__name__, str(e)[:120])
        res["rc"] = 2
        _write_state(res)
    return res


def _write_state(res):
    try:
        p = Path(STATE_LATEST)
        p.parent.mkdir(parents=True, exist_ok=True)
        latest = {"schema": "APPROVED_PACK_APPLY_LATEST_V1", "updated_at": now_iso()}
        latest.update({k: res.get(k) for k in ("mode", "pack", "conditions", "apply_id", "backup_dir",
                                               "backup_manifest", "applied", "rc", "blocked", "rollback_cmd",
                                               "integrity", "error")})
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass


def rollback(apply_id, backup_root=None, target_root=None):
    """백업 매니페스트의 원본 sha 를 대조하며 되돌린다."""
    br = Path(backup_root or BACKUP_ROOT)
    tr = Path(target_root or TARGET_ROOT)
    bdir = br / apply_id
    bm_p = bdir / "backup_manifest.json"
    out = {"schema": "APPROVED_PACK_APPLY_ROLLBACK_V1", "ts": now_iso(), "apply_id": apply_id,
           "ok": False, "restored": [], "errors": []}
    if not bm_p.is_file():
        out["errors"].append("backup_manifest_missing")
        return out
    try:
        bm = json.loads(bm_p.read_text(encoding="utf-8"))
    except Exception as e:
        out["errors"].append("manifest_bad:" + type(e).__name__)
        return out
    for f in bm.get("files", []):
        rel = _norm_target(f.get("target"))
        if not rel:
            out["errors"].append("bad_target")
            continue
        live = tr / rel
        if not f.get("existed"):
            # 새로 만든 파일은 삭제하지 않고 보관 폴더로 이동(delete=0)
            if live.is_file():
                dest = bdir / "_rolled_back" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.replace(live, dest)
            out["restored"].append({"target": rel, "action": "moved_new_file_to_backup"})
            continue
        bp = bdir / f.get("backup_rel", "")
        if not bp.is_file():
            out["errors"].append("backup_file_missing:" + rel)
            continue
        data = bp.read_bytes()
        if _sha(data) != f.get("orig_sha256"):
            out["errors"].append("backup_sha_mismatch:" + rel)
            continue
        live.parent.mkdir(parents=True, exist_ok=True)
        tmp = live.parent / (".apa_rb_" + str(os.getpid()) + "_" + live.name)
        tmp.write_bytes(data)
        old_mode = int(str(f.get("mode") or "644"), 8)
        os.replace(tmp, live)
        os.chmod(live, old_mode)
        got = _sha(live.read_bytes())
        if got != f.get("orig_sha256"):
            out["errors"].append("restore_sha_mismatch:" + rel)
            continue
        out["restored"].append({"target": rel, "sha256": got, "mode": oct(old_mode)[2:]})
    out["ok"] = len(out["errors"]) == 0
    out["rc"] = 0 if out["ok"] else 1
    return out


# ────────────────────────────── 자체시험 ──────────────────────────────
def _mk_zip(path, members, manifest):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in members.items():
            z.writestr(n, b)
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

    old = {k: os.environ.get(k) for k in (ENV_FLAG, "APA_TARGET_ROOT", "APA_BACKUP_ROOT",
                                           "APA_RECEIPTS_DIR", "APA_STATE_PATH")}
    try:
        with tempfile.TemporaryDirectory(prefix="apa_selftest_") as td:
            tdp = Path(td)
            home = tdp / "home"
            (home / "scripts").mkdir(parents=True)
            state = tdp / "state.json"
            receipts = tdp / "receipts"
            receipts.mkdir()
            backups = tdp / "backups"
            orig = b"VALUE = 1  # original\n"
            cand = b"VALUE = 2  # approved\nimport os\nFLAG = os.environ.get('DEMO_SW_V1', '1')\n"
            live = home / "scripts" / "demo_target.py"
            live.write_bytes(orig)
            os.chmod(live, 0o444)  # 444 잠금 파일도 승인 3조건이면 허용(모드 보존 확인)
            m = [{"id": "demoTarget", "path": "scripts/demo_target.py",
                  "base_sha256": _sha(orig), "candidate_sha256": _sha(cand),
                  "level": "approved_candidate", "rollback_env": "DEMO_SW_V1=0"}]
            z = tdp / "APPROVED_DEMO_v1.zip"
            _mk_zip(z, {"scripts/demo_target.py": cand}, m)
            zsha = _sha(z.read_bytes())

            env = dict(os.environ, CP_HERMES_HOME=str(home), APA_TARGET_ROOT=str(home),
                       APA_BACKUP_ROOT=str(backups), APA_RECEIPTS_DIR=str(receipts),
                       APA_STATE_PATH=str(state))
            env.pop(ENV_FLAG, None)

            # 1) 조건 누락(영수증 없음) → --apply → rc=2 차단 · 라이브 불변 · 백업 0
            r = subprocess.run([sys.executable, __file__, "--apply", str(z)], env=env,
                               capture_output=True, text=True, timeout=60)
            check("block_rc2_when_receipt_missing", r.returncode == 2,
                  "rc=%s out=%s" % (r.returncode, (r.stdout or "")[-300:]))
            check("block_live_unchanged", _sha(live.read_bytes()) == _sha(orig))
            check("block_no_backup_dir", not backups.exists() or not any(backups.iterdir()), list(backups.glob("*")))

            # 2) 기본 실행(--apply 없음) → dry-run 만 · rc=0 · 라이브 불변
            r = subprocess.run([sys.executable, __file__, str(z)], env=env,
                               capture_output=True, text=True, timeout=60)
            check("default_dryrun_rc0", r.returncode == 0, r.returncode)
            check("default_dryrun_unchanged", _sha(live.read_bytes()) == _sha(orig))

            # 3) 영수증 넣어도 롤백 스위치 누락이면 rc=2
            (receipts / (zsha + ".json")).write_text(json.dumps({
                "schema": "INDEPENDENT_CHECK_RECEIPT_V1", "pack_sha256": zsha, "pack_name": z.name,
                "verdict": "PASS", "independent": True, "checked_at": now_iso(),
                "checks": {"syntax": True, "selftest": True, "conflict": True}}), encoding="utf-8")
            z_no_sw = tdp / "APPROVED_DEMO_NOSW_v1.zip"
            cand2 = b"VALUE = 3  # no switch\n"
            m2 = [{"id": "demoTarget2", "path": "scripts/demo_target.py",
                   "base_sha256": _sha(orig), "candidate_sha256": _sha(cand2)}]
            _mk_zip(z_no_sw, {"scripts/demo_target.py": cand2}, m2)
            sh2 = _sha(z_no_sw.read_bytes())
            (receipts / (sh2 + ".json")).write_text(json.dumps({
                "schema": "INDEPENDENT_CHECK_RECEIPT_V1", "pack_sha256": sh2, "verdict": "PASS",
                "independent": True, "checked_at": now_iso(), "checks": {"syntax": True}}), encoding="utf-8")
            r = subprocess.run([sys.executable, __file__, "--apply", str(z_no_sw)], env=env,
                               capture_output=True, text=True, timeout=60)
            check("block_rc2_when_rollback_switch_missing", r.returncode == 2, r.returncode)
            check("block2_live_unchanged", _sha(live.read_bytes()) == _sha(orig))

            # 4) 3조건 충족 → --apply rc=0, 적용됨(444 모드 보존), 백업·매니페스트 존재
            r = subprocess.run([sys.executable, __file__, "--apply", str(z)], env=env,
                               capture_output=True, text=True, timeout=60)
            check("apply_rc0_when_all3_pass", r.returncode == 0,
                  "rc=%s out=%s" % (r.returncode, (r.stdout or "")[-400:]))
            check("apply_live_changed_to_candidate", _sha(live.read_bytes()) == _sha(cand), _sha(live.read_bytes()))
            check("apply_mode_444_preserved", stat.S_IMODE(live.stat().st_mode) == 0o444,
                  oct(stat.S_IMODE(live.stat().st_mode)))
            try:
                outj = json.loads(r.stdout)
            except Exception:
                outj = {}
            aid = outj.get("apply_id", "")
            bman = backups / aid / "backup_manifest.json"
            check("apply_backup_manifest_exists", bman.is_file(), str(bman))
            if bman.is_file():
                bmj = json.loads(bman.read_text(encoding="utf-8"))
                f0 = bmj["files"][0]
                check("apply_backup_sha_matches_original", f0.get("orig_sha256") == _sha(orig), f0)
                check("apply_backup_file_sha", _sha((backups / aid / f0["backup_rel"]).read_bytes()) == _sha(orig))
            check("apply_state_written", state.is_file(), str(state))

            # 5) --rollback <apply_id> → 원본 복원(sha 일치)
            r = subprocess.run([sys.executable, __file__, "--rollback", aid], env=env,
                               capture_output=True, text=True, timeout=60)
            check("rollback_rc0", r.returncode == 0, "rc=%s out=%s" % (r.returncode, (r.stdout or "")[-300:]))
            check("rollback_restored_original_sha", _sha(live.read_bytes()) == _sha(orig))
            check("rollback_mode_444_restored", stat.S_IMODE(live.stat().st_mode) == 0o444,
                  oct(stat.S_IMODE(live.stat().st_mode)))

            # 6) 1초 롤백 스위치 APPROVED_PACK_APPLY_V1=0 → 아무것도 안 함(rc=0, 불변)
            env0 = dict(env, APPROVED_PACK_APPLY_V1="0")
            r = subprocess.run([sys.executable, __file__, "--apply", str(z)], env=env0,
                               capture_output=True, text=True, timeout=60)
            check("env_flag_off_noop", r.returncode == 0 and _sha(live.read_bytes()) == _sha(orig),
                  "rc=%s" % r.returncode)
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print(json.dumps({"selftest": True, "passed": passed, "failed": failed, "ok": failed == 0},
                     ensure_ascii=False))
    return 0 if failed == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack", nargs="?", default="")
    ap.add_argument("--apply", dest="apply_pack", metavar="PACK", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--receipt", default="")
    ap.add_argument("--receipts-dir", default="")
    ap.add_argument("--backup-root", default="")
    ap.add_argument("--target-root", default="")
    ap.add_argument("--rollback", metavar="APPLY_ID", default="")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()
    if not enabled():
        print(json.dumps({"ok": True, "disabled": True, "flag": ENV_FLAG + "=0"}, ensure_ascii=False))
        return 0
    if args.rollback:
        out = rollback(args.rollback, backup_root=args.backup_root or None,
                       target_root=args.target_root or None)
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out.get("ok") else 1
    pack = args.apply_pack or args.pack
    if not pack:
        ap.error("pack 경로 또는 --apply <pack> 또는 --selftest 필요")
    apply = bool(args.apply_pack)
    try:
        res = _evaluate(pack, receipt_arg=args.receipt, receipts_dir=args.receipts_dir or None,
                        target_root=args.target_root or None, backup_root=args.backup_root or None,
                        apply=apply)
    except Exception as e:
        print(json.dumps({"ok": False, "mode": "apply" if apply else "dry-run",
                          "rc": 2, "error": type(e).__name__ + ":" + str(e)[:160],
                          "blocked": ["pack_error"]}, ensure_ascii=False))
        return 2
    # 요약 출력(상태파일을 위해 apply/rollback만 기록)
    if apply:
        res["ok"] = res.get("rc") == 0
        if res.get("rc") == 0:
            _write_state(res)
    else:
        res["ok"] = True
        res["rc"] = 0
    minimal = {k: res.get(k) for k in ("mode", "ok", "rc", "pack", "conditions", "blocked",
                                        "all_ok", "integrity", "targets", "apply_id", "backup_dir",
                                        "applied", "rollback_cmd", "error")}
    print(json.dumps(minimal, ensure_ascii=False))
    return int(res.get("rc", 0))


if __name__ == "__main__":
    raise SystemExit(main())
