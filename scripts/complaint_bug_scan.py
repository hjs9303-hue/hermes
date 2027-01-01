#!/usr/bin/env python3
"""Unified 0-token complaint box & finalizing lock scanner (shared standard: skills/complaint-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/complaint_bug_scan.py
  python3 ~/.hermes/scripts/complaint_bug_scan.py --json
"""
import collections
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import time


def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/state").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"


H = _resolve_hermes_home()
COMPLAINT_DIR = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/불만함")
QUEUE_DIR = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
SKIP_FILES = {"README_작성규칙.md", "수집요약.md"}


def _topic_key(name: str) -> str:
    stem = pathlib.Path(name).stem
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}_(?:keyring|pickle|muse|gemini|codex)_(?:[0-9]+_)*", "", stem)
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}_", "", stem)
    stem = re.sub(r"^총괄_", "", stem)
    for pat, label in (
        (r"done.*차단|done게이트|완료.*차단", "done_gate_block"),
        (r"브리지.*(502|타임아웃)", "bridge_timeout_502"),
    ):
        if re.search(pat, stem):
            return label
    parts = [p for p in stem.split("_") if len(p) >= 2]
    return "_".join(parts[:3]) if parts else stem


def _complaint_sig(topic: str) -> str:
    return hashlib.sha1(topic.encode("utf-8")).hexdigest()[:10]


def _sig_exists_in_queue(sig: str) -> bool:
    if not QUEUE_DIR.exists():
        return False
    for md in QUEUE_DIR.rglob("*.md"):
        try:
            if sig in md.read_text(encoding="utf-8", errors="ignore"):
                return True
        except OSError:
            continue
    return False


def _issue_p1_ticket(topic: str, sig: str, files: list[str]) -> str | None:
    wait_dir = QUEUE_DIR / "대기"
    if not wait_dir.exists() or _sig_exists_in_queue(sig):
        return None
    day = datetime.datetime.now().strftime("%y%m%d")
    tname = f"{day}-CMP-{sig[:6]}_불만함반복_{topic[:24]}.md"
    tpath = wait_dir / tname
    body = (
        f"# {day}-CMP-{sig[:6]} [불만함 자동 P1] {topic} ({len(files)}건 반복)\n\n"
        f"- priority: P1\n"
        f"- complaint_sig: {sig}\n"
        f"- 반복 건수: {len(files)}건\n"
        f"- 근거 파일:\n"
        + "\n".join(f"  - {fn}" for fn in files[:10])
        + "\n"
    )
    tmp = tpath.with_suffix(".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, tpath)
    return tname


def run_scan(apply_p1: bool = False) -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    issued = []

    # 1) Complaint box: same topic >= 2 -> P1 escalation candidate with complaint_sig
    if COMPLAINT_DIR.exists():
        by_topic = collections.defaultdict(list)
        for p in sorted(COMPLAINT_DIR.glob("*.md")):
            if p.name in SKIP_FILES or p.name.startswith("."):
                continue
            key = _topic_key(p.name)
            by_topic[key].append(p.name)
        for key, files in by_topic.items():
            if len(files) >= 2:
                sig = _complaint_sig(key)
                hits["complaint_dup_p1_escalation"].append(f"{key}(x{len(files)})[sig:{sig}]:{files[0]}")
                if apply_p1:
                    created = _issue_p1_ticket(key, sig, files)
                    if created:
                        issued.append(created)

    # 2) Finalizing 600s lock presence & expired lease check
    lease_path = H / "state/finalizing_leases.json"
    if not lease_path.exists():
        hits["finalizing_600s_lock_missing"].append("missing:state/finalizing_leases.json")
    else:
        try:
            leases = json.loads(lease_path.read_text(encoding="utf-8", errors="ignore"))
            now = time.time()
            if isinstance(leases, dict):
                for tid, info in leases.items():
                    if isinstance(info, dict):
                        exp = float(info.get("expires_at") or info.get("expire_ts") or (info.get("until") if os.getenv("FINALIZING_SCAN_UNTIL_V1", "1") != "0" else 0) or 0)
                        if exp > 0 and now > exp + 60:
                            hits["finalizing_600s_lock_missing"].append(f"stale_lease:{tid}")
        except Exception as e:
            hits["finalizing_600s_lock_missing"].append(f"parse_err:{str(e)[:40]}")

    zr_q = H / "scripts/zr_modules/zr_queue.py"
    if zr_q.exists():
        try:
            qtxt = zr_q.read_text(encoding="utf-8", errors="ignore")
            if "ENTRY4_FINALIZE_V1" not in qtxt or "finalizing_leases.json" not in qtxt:
                hits["finalizing_600s_lock_missing"].append("missing_guard_in_zr_queue.py")
        except OSError:
            pass

    keys = ("complaint_dup_p1_escalation", "finalizing_600s_lock_missing")
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        # 261231-786 체크2: 적발 있으면 ok=False (롤백 BUG_SCAN_HONEST_V1=0)
        "ok": os.getenv("BUG_SCAN_HONEST_V1", "1") == "0" or sum(len(hits[k]) for k in keys) == 0,
        "elapsed_ms": elapsed_ms,
        "issued_p1": issued,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    as_json = "--json" in sys.argv[1:]
    apply_p1 = "--apply" in sys.argv[1:]
    res = run_scan(apply_p1=apply_p1)
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"COMPLAINT_BUG_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
