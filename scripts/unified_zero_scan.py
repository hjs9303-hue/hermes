#!/usr/bin/env python3
"""261223-CORE-056: Unified 0-token 10-scanner hub (1 shared snapshot -> 10 plugins).

Usage:
  python3 ~/.hermes/scripts/unified_zero_scan.py            # human summary
  python3 ~/.hermes/scripts/unified_zero_scan.py --json     # JSON output
  python3 ~/.hermes/scripts/unified_zero_scan.py --skip-ui  # skip Playwright UI plugin
  python3 ~/.hermes/scripts/unified_zero_scan.py --apply    # apply ticket_bug_scan fixes
  python3 ~/.hermes/scripts/unified_zero_scan.py --only ast-bug-scan,perf-bug-scan
"""
import argparse
import collections
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/scripts").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"


H = _resolve_hermes_home()
SCRIPTS = H / "scripts"
STATE = H / "state"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _atomic_write_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _norm_title(t: str) -> str:
    t = re.sub(r"\[[^\]]+\]", " ", t or "")
    t = re.sub(r"[^\w가-힣]+", " ", t.lower()).strip()
    return re.sub(r"\s+", " ", t)


def collect_snapshot() -> dict:
    """Collect shared disk/DB/process snapshot ONCE for all 10 plugins."""
    t0 = time.monotonic()
    now = time.time()
    files_read = 0
    bytes_read = 0

    # 1) Scripts (*.py under scripts/, excluding backups/archives)
    scripts_text = {}
    skip_parts = {"_archive", "_archive_261222", "_backups", "__pycache__", "_staging"}
    if SCRIPTS.exists():
        for sp in sorted(SCRIPTS.rglob("*.py")):
            if any(part in skip_parts for part in sp.parts) or ".bak" in sp.name:
                continue
            try:
                rel = str(sp.relative_to(SCRIPTS))
                raw = sp.read_text(encoding="utf-8", errors="ignore")
                scripts_text[rel] = raw
                files_read += 1
                bytes_read += len(raw.encode("utf-8", errors="ignore"))
            except OSError:
                pass

    # 2) Recent logs (24h, tail 4KB)
    logs_tail = {}
    log_dir = H / "logs"
    if log_dir.exists():
        for lp in sorted(log_dir.glob("*.log")):
            try:
                st = lp.stat()
                if now - st.st_mtime > 86400:
                    continue
                txt = lp.read_text(encoding="utf-8", errors="ignore")[-4000:]
                logs_tail[lp.name] = {"mtime": st.st_mtime, "tail": txt}
                files_read += 1
                bytes_read += len(txt.encode("utf-8", errors="ignore"))
            except OSError:
                pass

    # 3) Shared state JSON files
    state_json = {}
    for fname in (
        "auth_health.json",
        "auth_expiry.json",
        "paths_contract.json",
        "study_goodnotes_sync.json",
        "finalizing_leases.json",
        "invest_4pillar_scores.json",
    ):
        fp = STATE / fname
        if fp.exists():
            try:
                raw = fp.read_text(encoding="utf-8", errors="ignore")
                state_json[fname] = json.loads(raw)
                files_read += 1
                bytes_read += len(raw.encode("utf-8", errors="ignore"))
            except Exception as e:
                state_json[fname] = {"_parse_err": str(e)[:80]}

    # 4) Core docs & active skills
    core_docs = {}
    core_p = H / "CORE.md"
    if core_p.exists():
        try:
            b = core_p.read_bytes()
            core_docs["CORE.md"] = {
                "text": b.decode("utf-8", errors="ignore"),
                "sha256": hashlib.sha256(b).hexdigest(),
            }
            files_read += 1
            bytes_read += len(b)
        except OSError:
            pass
    idx_p = H / "skills/INDEX.md"
    if idx_p.exists():
        try:
            t = idx_p.read_text(encoding="utf-8", errors="ignore")
            core_docs["skills/INDEX.md"] = {"text": t}
            files_read += 1
            bytes_read += len(t.encode("utf-8", errors="ignore"))
        except OSError:
            pass
    skills_dir = H / "skills"
    if skills_dir.exists():
        for sp in sorted(skills_dir.glob("*/SKILL.md")):
            if any(x in str(sp) for x in (".archive", "archive", "스킬_원본보관")):
                continue
            try:
                rel = str(sp.relative_to(H))
                t = sp.read_text(encoding="utf-8", errors="ignore")
                core_docs[rel] = {"text": t}
                files_read += 1
                bytes_read += len(t.encode("utf-8", errors="ignore"))
            except OSError:
                pass

    # 5) queue.db done index (single RO read)
    done_ids, done_titles = set(), set()
    db_path = pathlib.Path(os.environ.get("QUEUE_DB_PATH") or (STATE / "queue.db"))
    if db_path.exists() and db_path.stat().st_size > 0:
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=3)
            try:
                for tid, title in con.execute("SELECT id, title FROM tickets WHERE status='완료'"):
                    if tid:
                        done_ids.add(str(tid).strip())
                    if title:
                        nt = _norm_title(str(title))
                        if nt:
                            done_titles.add(nt)
            finally:
                con.close()
        except Exception:
            pass

    # 6) System loadavg
    try:
        import load_gate as _lg_uzs
        _uzs_raw = _lg_uzs.raw_loads()
        _uzs_g = _lg_uzs.check(persist=False)
        loadavg = (_uzs_raw[0], float(_uzs_g.get("load1") or _uzs_raw[1]), _uzs_raw[2])
    except OSError:
        loadavg = (0.0, 0.0, 0.0)

    return {
        "ts": now,
        "iso": datetime.now(KST).isoformat(timespec="seconds"),
        "scripts_text": scripts_text,
        "logs_tail": logs_tail,
        "state_json": state_json,
        "core_docs": core_docs,
        "queue_db": {"done_ids": done_ids, "done_titles": done_titles},
        "loadavg": loadavg,
        "stats": {
            "elapsed_ms": int((time.monotonic() - t0) * 1000),
            "files_read": files_read,
            "bytes_read": bytes_read,
            "scripts_count": len(scripts_text),
            "logs_count": len(logs_tail),
            "core_docs_count": len(core_docs),
            "done_ids_count": len(done_ids),
        },
    }


def _plugin_ast(snap: dict, apply: bool = False) -> dict:
    t0 = time.monotonic()
    import ast_bug_scan
    hits = collections.defaultdict(list)
    scanned = 0
    for rel, _src in snap["scripts_text"].items():
        p = SCRIPTS / rel
        if ast_bug_scan.is_active(p):
            ast_bug_scan.scan_file(p, hits)
            scanned += 1
    keys = (
        "syntax_error", "libs_no_syspath", "dead_board_path", "bare_except_pass",
        "duplicate_top_def", "requests_no_timeout", "plain_secret_literal",
        "empty_agent_header", "hardcoded_http_port",
    )
    return {
        "ok": True,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "scanned": scanned,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:5] for k in keys if hits[k]},
    }


def _plugin_perf(snap: dict, apply: bool = False) -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    l1, l5, l15 = snap["loadavg"]
    if l5 >= 15.0 or (l1 >= 15.0 and l15 >= 12.0):
        hits["sustained_high_load"].append(f"loadavg={l1:.2f},{l5:.2f},{l15:.2f}")
    exec_pat = re.compile(r"/exec\b.*?(?:50MB|50M|100MB|100M|\.zip|\.tar\.gz|\.img)", re.I)
    for rel, src in snap["scripts_text"].items():
        if "/" in rel:
            continue
        if "/exec" in src and exec_pat.search(src) and "rclone" not in src:
            hits["large_file_exec_transfer"].append(rel)
    for lname, info in snap["logs_tail"].items():
        if "bridge" in lname:
            tail = info["tail"]
            if "/exec" in tail and ("413" in tail or "too large" in tail.lower()):
                hits["large_file_exec_transfer"].append(f"log:{lname}")
    keys = ("sustained_high_load", "large_file_exec_transfer")
    return {
        "ok": True,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def _plugin_sec(snap: dict, apply: bool = False) -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    now = snap["ts"]
    ah = snap["state_json"].get("auth_health.json")
    if isinstance(ah, dict):
        for k, v in ah.items():
            if any(t in k.lower() for t in ("naver", "youtube", "yt", "cookie")):
                if isinstance(v, dict) and (v.get("expired") or v.get("ok") is False or str(v.get("status", "")).lower() in ("expired", "fail", "error")):
                    hits["naver_yt_cookie_expiry"].append(f"auth_health:{k}")
    ae = snap["state_json"].get("auth_expiry.json")
    if isinstance(ae, dict):
        for k, rec in ae.items():
            if isinstance(rec, dict) and any(t in k.lower() for t in ("naver", "youtube", "yt", "cookie")):
                exp = float(rec.get("expires_at") or 0)
                if exp > 0 and (exp - now) <= 3 * 86400:
                    hits["naver_yt_cookie_expiry"].append(f"auth_expiry:{k}")
    ssl_pat = re.compile(r"(SSL.*timeout|Tailscale.*timeout|bridge.*502|ConnectTimeoutError|ReadTimeoutError)", re.I)
    for lname, info in snap["logs_tail"].items():
        matches = ssl_pat.findall(info["tail"])
        if len(matches) >= 2:
            hits["bridge_tailscale_ssl_timeout"].append(f"{lname}:x{len(matches)}")
    keys = ("naver_yt_cookie_expiry", "bridge_tailscale_ssl_timeout")
    return {
        "ok": True,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def _plugin_sync(snap: dict, apply: bool = False) -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    core = snap["core_docs"].get("CORE.md", {})
    pc = snap["state_json"].get("paths_contract.json")
    if core and isinstance(pc, dict) and "_parse_err" not in pc:
        actual_sha = core.get("sha256", "")
        full_sha = pc.get("integrity", {}).get("core_md_sha256", "")
        short_sha = pc.get("core_md_sha256", "")
        if full_sha and full_sha != actual_sha:
            hits["core_contract_sha_drift"].append(f"integrity.core_md_sha256:{full_sha[:12]}!={actual_sha[:12]}")
        if short_sha and not actual_sha.startswith(short_sha):
            hits["core_contract_sha_drift"].append(f"core_md_sha256:{short_sha}!={actual_sha[:12]}")
    for bname in ("core", "immich", "shared"):
        matched = [n for n in snap["logs_tail"] if (bname in n and "backup" in n) or n == f"restic_backup_{bname}.log"]
        if not matched:
            hits["backup_4tb_timeout_or_missing"].append(f"{bname}:log_missing")
            continue
        for lname in matched[:2]:
            tail = snap["logs_tail"][lname]["tail"].upper()
            if any(w in tail for w in ("TIMEOUT", "ABORT", "SKIP", "FAILED")):
                hits["backup_4tb_timeout_or_missing"].append(f"{bname}:{lname}")
    nas_root = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업")
    for box in (H / "제미나이함", nas_root / "제미나이함"):
        if box.exists() and box.is_dir():
            for p in sorted(box.glob("*.md")):
                try:
                    if p.stat().st_size <= 3:
                        hits["gemini_box_empty_doc"].append(f"{box.name}/{p.name}:{p.stat().st_size}B")
                except OSError:
                    pass
    gs = snap["state_json"].get("study_goodnotes_sync.json")
    if isinstance(gs, dict) and (gs.get("unsynced_count", 0) > 0 or gs.get("ok") is False):
        hits["goodnotes_study_unsynced"].append(f"unsynced={gs.get('unsynced_count', 'err')}")
    keys = ("core_contract_sha_drift", "backup_4tb_timeout_or_missing", "gemini_box_empty_doc", "goodnotes_study_unsynced")
    return {
        "ok": True,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def _plugin_skill(snap: dict, apply: bool = False) -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    retired_pat = re.compile(r"\b(muse_3|gemini_2|gemini_3)\b|아카이브/")
    for rel, info in snap["core_docs"].items():
        m = retired_pat.search(info.get("text", ""))
        if m:
            hits["retired_names_residual"].append(f"{rel}:{m.group(0)}")
    nas_shared = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/00_공용스킬_통합.md")
    req_rules = ("지우님 체감 보고 규칙", "3단계 구조개혁 대원칙", "팀 릴레이 & 불만함 규약", "UI 6대 절대 검수 & 데이터 가드", "공부앱·투자앱 도메인 원칙")
    if not nas_shared.exists():
        hits["shared_skill_5rules_mismatch"].append("missing:00_공용스킬_통합.md")
    else:
        try:
            stxt = nas_shared.read_text(encoding="utf-8", errors="ignore")
            for rule in req_rules:
                if rule not in stxt:
                    hits["shared_skill_5rules_mismatch"].append(f"missing_rule:{rule}")
            if nas_shared.stat().st_size > 6000:
                hits["shared_skill_5rules_mismatch"].append(f"size_over_6000B:{nas_shared.stat().st_size}")
        except OSError as e:
            hits["shared_skill_5rules_mismatch"].append(f"read_err:{str(e)[:40]}")
    keys = ("retired_names_residual", "shared_skill_5rules_mismatch")
    return {
        "ok": True,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def _plugin_complaint(snap: dict, apply: bool = False) -> dict:
    t0 = time.monotonic()
    import complaint_bug_scan
    hits = collections.defaultdict(list)
    if complaint_bug_scan.COMPLAINT_DIR.exists():
        by_topic = collections.defaultdict(list)
        for p in sorted(complaint_bug_scan.COMPLAINT_DIR.glob("*.md")):
            if p.name in complaint_bug_scan.SKIP_FILES or p.name.startswith("."):
                continue
            by_topic[complaint_bug_scan._topic_key(p.name)].append(p.name)
        for key, files in by_topic.items():
            if len(files) >= 2:
                hits["complaint_dup_p1_escalation"].append(f"{key}(x{len(files)}):{files[0]}")
    leases = snap["state_json"].get("finalizing_leases.json")
    if leases is None:
        hits["finalizing_600s_lock_missing"].append("missing:state/finalizing_leases.json")
    elif isinstance(leases, dict):
        now = snap["ts"]
        for tid, info in leases.items():
            if isinstance(info, dict):
                exp = float(info.get("expires_at") or info.get("expire_ts") or (info.get("until") if os.getenv("FINALIZING_SCAN_UNTIL_V1", "1") != "0" else 0) or 0)
                if exp > 0 and now > exp + 60:
                    hits["finalizing_600s_lock_missing"].append(f"stale_lease:{tid}")
    qtxt = snap["scripts_text"].get("zr_modules/zr_queue.py", "")
    if qtxt and ("ENTRY4_FINALIZE_V1" not in qtxt or "finalizing_leases.json" not in qtxt):
        hits["finalizing_600s_lock_missing"].append("missing_guard_in_zr_queue.py")
    keys = ("complaint_dup_p1_escalation", "finalizing_600s_lock_missing")
    return {
        "ok": True,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def _plugin_ticket(snap: dict, apply: bool = False) -> dict:
    import ticket_bug_scan
    return ticket_bug_scan.run_scan(apply=apply, snapshot=snap["queue_db"])


def _plugin_data(snap: dict, apply: bool = False) -> dict:
    import data_bug_scan
    return data_bug_scan.run_scan()


def _plugin_api(snap: dict, apply: bool = False) -> dict:
    import api_route_scan
    return api_route_scan.run_scan()


def _plugin_ui(snap: dict, apply: bool = False) -> dict:
    t0 = time.monotonic()
    py_ui = H / "venvs/ui-check/bin/python3"
    py_bin = str(py_ui) if py_ui.exists() else sys.executable
    try:
        r = subprocess.run(
            [py_bin, str(SCRIPTS / "ui_bug_scan.py"), "--json"],
            capture_output=True, text=True, timeout=150,
        )
        out = (r.stdout or "").strip()
        # 261231-786 체크2: ui 적발 rc1이어도 JSON 상세를 버리지 않는다(롤백 UI_PLUGIN_HONEST_V1=0).
        if out and (r.returncode == 0 or os.getenv("UI_PLUGIN_HONEST_V1", "1") != "0"):
            try:
                data = json.loads(out.splitlines()[-1])
            except Exception:
                data = None
            if isinstance(data, dict):
                failed = [k for k, v in data.items() if isinstance(v, dict) and (v.get("err") or (v.get("console_err") or 0) > 0 or (v.get("http_fail") or 0) > 0)]
                res = {"ok": r.returncode == 0, "rc": r.returncode,
                       "elapsed_ms": int((time.monotonic() - t0) * 1000),
                       "apps": data, "failed_apps": failed}
                if r.returncode != 0:
                    res["err"] = "ui_scan_rc=%s failed=%s" % (r.returncode, failed)
                return res
        return {"ok": False, "elapsed_ms": int((time.monotonic() - t0) * 1000), "rc": r.returncode, "err": (r.stderr or out)[-200:]}
    except Exception as e:
        return {"ok": False, "elapsed_ms": int((time.monotonic() - t0) * 1000), "err": str(e)[:120]}


PLUGINS = collections.OrderedDict([
    ("ast-bug-scan", _plugin_ast),
    ("ui-bug-scan", _plugin_ui),
    ("data-bug-scan", _plugin_data),
    ("ticket-bug-scan", _plugin_ticket),
    ("api-route-scan", _plugin_api),
    ("sec-bug-scan", _plugin_sec),
    ("sync-bug-scan", _plugin_sync),
    ("perf-bug-scan", _plugin_perf),
    ("skill-bug-scan", _plugin_skill),
    ("complaint-bug-scan", _plugin_complaint),
])


def run_unified_scan(only: list[str] = None, skip_ui: bool = False, apply: bool = False) -> dict:
    t0 = time.monotonic()
    snap = collect_snapshot()
    results = {}
    alerts = []

    for pid, fn in PLUGINS.items():
        if only and pid not in only:
            continue
        if skip_ui and pid == "ui-bug-scan":
            results[pid] = {"ok": True, "skipped": "skip_ui"}
            continue
        try:
            res = fn(snap, apply=apply)
        except Exception as e:
            res = {"ok": False, "err": str(e)[:160]}
        results[pid] = res
        if not res.get("ok") and not isinstance(res.get("counts"), dict):
            alerts.append({"scanner": pid, "kind": "plugin_error", "detail": res.get("err", "failed")})
            continue
        cnt = res.get("counts", {})
        if isinstance(cnt, dict):
            for k, v in cnt.items():
                if isinstance(v, (int, float)) and v > 0:
                    alerts.append({"scanner": pid, "kind": k, "count": v})

    payload = {
        "ok": os.getenv("UNIFIED_HONEST_V1", "1") == "0" or len(alerts) == 0,
        "ts": snap["iso"],
        "total_elapsed_ms": int((time.monotonic() - t0) * 1000),
        "plugin_count": len(results),
        "snapshot_stats": snap["stats"],
        "alerts_count": len(alerts),
        "alerts": alerts[:50],
        "plugins": results,
    }
    _atomic_write_json(STATE / "unified_zero_scan_latest.json", payload)
    return payload


ALERT_DEDUP_STATE = STATE / "unified_zero_scan_alert_dedup.json"


def _alert_fingerprint(res):
    alerts = res.get("alerts") or []
    key = sorted(json.dumps([a.get("scanner"), a.get("kind"), a.get("count", a.get("detail", ""))], ensure_ascii=False) for a in alerts)
    return hashlib.sha1("|".join(key).encode("utf-8")).hexdigest()[:16]


def _alert_should_emit(res, gap_hours=24):
    """24h 지문 디듀프: 같은 경보 지문이면 24시간 안에는 사람용 요약을 출력하지 않는다(변동 시에만 1회)."""
    fp = _alert_fingerprint(res)
    now = time.time()
    try:
        st = json.loads(ALERT_DEDUP_STATE.read_text(encoding="utf-8"))
    except Exception:
        st = {}
    same = st.get("fp") == fp and (now - float(st.get("ts") or 0)) < gap_hours * 3600
    if same:
        st["suppressed"] = int(st.get("suppressed") or 0) + 1
        st["note"] = "24h fingerprint dedupe state (261224-QDB-ID-BACKFILL 2, keyring_4 2026-12-25)"
        st["gap_hours"] = gap_hours
        try:
            _atomic_write_json(ALERT_DEDUP_STATE, st)
        except Exception:
            pass
        return False
    _atomic_write_json(ALERT_DEDUP_STATE, {"fp": fp, "ts": now, "suppressed": 0, "alerts": len(res.get("alerts") or []), "note": "24h fingerprint dedupe state (261224-QDB-ID-BACKFILL 2, keyring_4 2026-12-25)", "gap_hours": gap_hours})
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="10대 0토큰 검사기 1회 스냅샷 통합 허브")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--skip-ui", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--only", default="", help="comma-separated plugin IDs")
    args = ap.parse_args()
    only = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else None
    res = run_unified_scan(only=only, skip_ui=args.skip_ui, apply=args.apply)
    if not args.json and not _alert_should_emit(res):
        return 0
    if args.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        st = res["snapshot_stats"]
        print(
            f"UNIFIED_ZERO_SCAN ok={res['ok']} plugins={res['plugin_count']} "
            f"snap={st['files_read']}files/{st['bytes_read']//1024}KB({st['elapsed_ms']}ms) "
            f"total={res['total_elapsed_ms']}ms alerts={res['alerts_count']}"
        )
        for pid, pr in res["plugins"].items():
            cnt = pr.get("counts") or {}
            nonzero = {k: v for k, v in cnt.items() if v}
            print(f"  [{pid}] ok={pr.get('ok')} {pr.get('elapsed_ms', 0)}ms hits={nonzero or 0}")
    # 261231-786 체크2: 경보 있는데 rc0 거짓통과 금지. 비JSON은 24h 지문 디듀프 억제 시 위에서 rc0(경보 1회만 rc1),
    #   JSON은 항상 정직 rc. 롤백 UNIFIED_HONEST_V1=0 (기존 payload ok와 같은 스위치).
    if os.getenv("UNIFIED_HONEST_V1", "1") == "0" or res.get("ok"):
        return 0
    return 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
