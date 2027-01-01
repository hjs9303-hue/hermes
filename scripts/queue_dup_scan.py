#!/usr/bin/env python3
"""0-token queue & OSS future blind-spot scanner (8 patterns, registered in scan_registry.json)."""
import collections, json, os, pathlib, re, sys

H = pathlib.Path.home() / ".hermes"
QDIR = H / "local_queue/백로그_큐"

def _field(txt: str, key: str) -> str:
    prefix = key + ":"
    for ln in txt.splitlines():
        if ln.startswith(prefix):
            return ln.split(":", 1)[1].strip().strip(chr(34)).strip(chr(39))
    return ""

def main() -> int:
    by_wait = collections.defaultdict(list)
    by_active = collections.defaultdict(list)
    deps_map = {}
    korail_leaks = []
    for bucket, store in (("대기", by_wait), ("진행중", by_active)):
        bdir = QDIR / bucket
        if not bdir.exists():
            continue
        for p in sorted(bdir.rglob("*.md")):
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError as e:
                print(f"ERR_READ {p}: {e}", file=sys.stderr)
                continue
            tf = _field(txt, "target_file")
            tid = _field(txt, "id") or p.stem
            dep = _field(txt, "depends_on")
            if dep and bucket == "대기":
                deps_map[tid] = dep
            if tf:
                store[tf].append(tid)
            # Pattern 8: korail leak inside study tickets (ignoring explicit exclusion rules)
            if any(k in (tid + " " + tf).upper() for k in ("STUDY", "공부", "부교공")):
                for i, ln in enumerate(txt.splitlines(), 1):
                    if ("코레일" in ln or "KORAIL" in ln.upper()):
                        if not any(ok in ln for ok in ("0건", "제외", "금지", "차단", "포함 금지", "없어야")):
                            korail_leaks.append(f"{tid}:L{i}")

    wait_dups = {}
    for k, v in by_wait.items():
        if len(v) <= 1:
            continue
        vset = set(v)
        unserialized = [t for t in v if not any(d in deps_map.get(t, "") for d in vset if d != t)]
        if len(unserialized) > 1:
            wait_dups[k] = unserialized
    active_wait = {k: {"active": by_active[k], "wait": by_wait[k]} for k in by_wait if k in by_active}

    # Patterns 3, 5, 6: OSS docker-compose safety (127.0.0.1 bind, port collisions, mem_limit)
    non_local_ports = []
    port_owners = collections.defaultdict(list)
    missing_mem_limit = []
    for cp in sorted((H / "services").glob("*/docker-compose.yml")):
        svc = cp.parent.name
        if svc == "runtime":
            continue
        txt = cp.read_text(encoding="utf-8", errors="ignore")
        if "mem_limit" not in txt and "memory:" not in txt:
            missing_mem_limit.append(svc)
        for i, ln in enumerate(txt.splitlines(), 1):
            s = ln.strip()
            m = re.search(r"(?:127\.0\.0\.1:)?(\d{2,5}):\d{2,5}", s)
            if s.startswith("- ") and m:
                hp = m.group(1)
                port_owners[hp].append(svc)
                if "127.0.0.1:" not in s:
                    non_local_ports.append(f"{svc}:L{i}:{s[:60]}")
    port_collisions = {k: v for k, v in port_owners.items() if len(v) > 1}

    # Pattern 4: shift.html legacy 4교대 label
    shift_legacy = False
    shp = H / "services/runtime/dashboard/shift.html"
    if shp.exists():
        shift_legacy = "광안 · 4교대" in shp.read_text(encoding="utf-8", errors="ignore")

    # Pattern 7: 보류/입구우회/ re-accumulation guard
    bypass_dir = QDIR / "보류/입구우회"
    bypass_stuck = []
    if bypass_dir.exists():
        for p in sorted(bypass_dir.glob("*.md")):
            if p.name == "index.md" or p.name.startswith("auto_doc_lint_"):
                continue
            bypass_stuck.append(p.name)

    # Pattern 9: root-level tickets inside 보류/ with no reason/depends_on
    hold_root_no_reason = []
    hroot = QDIR / "보류"
    if hroot.exists():
        for p in sorted(hroot.glob("*.md")):
            if p.name == "index.md":
                continue
            htxt = p.read_text(encoding="utf-8", errors="ignore")
            if not re.search(r"^(hold_reason|blocked_reason|resume_after|park_reason|depends_on):\s*\S+", htxt, re.M):
                hold_root_no_reason.append(p.stem)

    out = {
        "scanner": "queue-dup-scan",
        "pattern_count": 9,
        "wait_collision_count": len(wait_dups),
        "wait_target_collisions": wait_dups,
        "active_vs_wait_count": len(active_wait),
        "active_vs_wait_overlap": active_wait,
        "oss_non_local_bind": non_local_ports,
        "oss_port_collisions": port_collisions,
        "oss_missing_mem_limit": missing_mem_limit,
        "oss_host_ports_map": dict(port_owners),
        "shift_legacy_4shift": shift_legacy,
        "bypass_stuck": bypass_stuck,
        "korail_in_study_ticket": korail_leaks,
        "hold_root_no_reason_count": len(hold_root_no_reason),
    }
    # SSOT invariants (10~12): shift_src legacy 4shift, CORE SHA drift, pool_config load_hard_limit
    import hashlib as _hl
    _ss_hits = []
    _ss_dir = H / "services/runtime/dashboard/shift_src"
    if _ss_dir.exists():
        for _jp in sorted(_ss_dir.rglob("*.js")):
            try:
                if "4교대" in _jp.read_text(encoding="utf-8", errors="ignore"):
                    _ss_hits.append(str(_jp.relative_to(H)))
            except OSError:
                pass
    _sh_html = H / "services/runtime/dashboard/shift.html"
    if _sh_html.exists() and "4교대" in _sh_html.read_text(encoding="utf-8", errors="ignore"):
        _ss_hits.append("services/runtime/dashboard/shift.html")
    out["ssot_shift_4shift_hits"] = _ss_hits

    _core_sha = _hl.sha256((H / "CORE.md").read_bytes()).hexdigest()[:12] if (H / "CORE.md").exists() else ""
    _pc_sha = ""
    _pc_p = H / "state/paths_contract.json"
    if _pc_p.exists():
        try:
            _pc = json.loads(_pc_p.read_text(encoding="utf-8"))
            _pc_sha = str((_pc.get("integrity") or {}).get("core_md_sha256") or _pc.get("core_md_sha256") or "")[:12]
        except Exception:
            pass
    out["ssot_core_sha_mismatch"] = bool(_core_sha and _pc_sha and _core_sha != _pc_sha)

    _pl_bad = False
    try:
        import sys as _sys_uc
        _td_uc = str(H / "scripts/tools")
        if _td_uc not in _sys_uc.path:
            _sys_uc.path.insert(0, _td_uc)
        from unified_config import get_config as _uc_get
        _pl, _pl_src = _uc_get("pool_config")
        if isinstance(_pl, dict) and _pl:
            _pl_bad = (float(_pl.get("load_hard_limit", 0)) != 15.0)
    except Exception:
        _pl_bad = True
    out["ssot_pool_load_drift"] = _pl_bad

    # 261231-786 체크2: 중복·바인드·잔여 적발이 있어도 ok 없음+rc0 거짓통과 금지.
    # 롤백 QUEUE_DUP_HONEST_V1=0 (구 상시 rc0, ok/status/hits 필드는 유지). JSON 상세는 그대로.
    seen_dirs = sum(1 for b in ("대기", "진행중") if (QDIR / b).is_dir())
    hits = (len(wait_dups) + len(active_wait) + len(non_local_ports) + len(port_collisions)
            + len(missing_mem_limit) + (1 if shift_legacy else 0) + len(bypass_stuck)
            + len(korail_leaks) + len(hold_root_no_reason) + len(_ss_hits)
            + (1 if out.get("ssot_core_sha_mismatch") else 0) + (1 if _pl_bad else 0))
    honest = os.getenv("QUEUE_DUP_HONEST_V1", "1") != "0"
    out["ok"] = (hits == 0 and seen_dirs > 0) if honest else True
    out["status"] = ("NOT_SEEN" if seen_dirs == 0 else ("HITS" if hits else "OK")) if honest else "OK"
    out["hits"] = hits
    print(json.dumps(out, ensure_ascii=False))
    if not honest:
        return 0
    return 2 if seen_dirs == 0 else (1 if hits else 0)

if __name__ == "__main__":
    raise SystemExit(main())
