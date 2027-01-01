#!/usr/bin/env python3
"""Unified 0-token data quality scanner (shared standard: skills/data-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/data_bug_scan.py
  python3 ~/.hermes/scripts/data_bug_scan.py --json
"""
import collections
import datetime
import hashlib
import json
import os
import pathlib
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
DATA_DIR = H / "services/runtime/dashboard/data"
OFF_SCOPE_KEYWORDS = ("산안산기", "플랜트", "산업안전기사", "산업안전산업기사")
OFF_SCOPE_EXEMPT_FILES = {"study_interview_keywords.json"}


def _safe_json(p: pathlib.Path):
    try:
        return json.loads(p.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return None


def _check_music_metadata(hits: dict) -> None:
    if not DATA_DIR.exists():
        return
    for mp in sorted(DATA_DIR.glob("music_*.json")):
        data = _safe_json(mp)
        if data is None:
            hits["music_broken_metadata"].append(f"{mp.name}:invalid_json")
            continue
        items = data if isinstance(data, list) else data.get("items") or data.get("tracks") or []
        if isinstance(items, list):
            for idx, it in enumerate(items[:200]):
                if isinstance(it, dict) and not str(it.get("title") or it.get("name") or "").strip():
                    hits["music_broken_metadata"].append(f"{mp.name}#{idx}:missing_title")
                    break


def _quarantine_zero_byte_files(rel_paths: list[str]) -> list[str]:
    qdir = H / "state/quarantine_0b"
    qdir.mkdir(parents=True, exist_ok=True)
    moved = []
    for rel in rel_paths:
        if rel.endswith(".lock") or ".lock." in rel:
            continue
        src = DATA_DIR / rel
        if not src.exists() or src.stat().st_size != 0:
            continue
        dst = qdir / rel.replace("/", "__")
        os.replace(src, dst)
        moved.append(rel)
    return moved


def classify_opened_db(con, expected_path, reader_intent="monitor"):
    """Use SQLite's actual connection identity, not a configured filename."""
    try:
        items=con.execute("PRAGMA database_list").fetchall()
        main=next(str(r[2]) for r in items if r[1]=="main")
        if not main or not pathlib.Path(expected_path).is_file():
            return {"status":"unknown","reason":"main_or_expected_missing"}
        same=os.path.samefile(main, expected_path)
        status=("expected_archive" if reader_intent=="archive" else "pass") if same else "drift"
        return {"status":status,"opened_main":main,
                "attached":[str(r[2]) for r in items if r[1] not in ("main","temp")],
                "reader_intent":reader_intent}
    except (OSError, ValueError, StopIteration):
        return {"status":"unknown","reason":"identity_unavailable"}


def observe_queue_db_ref(h=None):
    """0-token read-only detector: legacy WAL vs canonical MD and SQLite mirror.
    Observation only, never a gate, notification, reclaim or ticket creation.
    """
    import sqlite3
    import re
    h = pathlib.Path(h or H)
    if os.getenv("QUEUE_DB_REF_PATTERN_V1", "1") == "0":
        return {"mode": "observe_only", "status": "skipped", "rollback": True, "release_allowed":False}
    cap = 512
    keys = {"id", "claimed_by", "lease_until"}
    tz = datetime.timezone(datetime.timedelta(hours=9))
    def lease(value):
        raw = str(value or "").strip().strip('"').strip("'")
        if not raw:
            return ""
        try:
            d = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return str(int((d if d.tzinfo else d.replace(tzinfo=tz)).timestamp()))
        except (ValueError, OverflowError, OSError):
            return "unknown"
    def md_snapshot():
        rows = {}
        p = h / "local_queue/백로그_큐/대기"
        if not p.is_dir():
            raise ValueError("canonical_wait_missing")
        paths = list(p.glob("*.md"))
        if len(paths) > cap:
            raise ValueError("canonical_wait_over_cap")
        for fp in paths:
            if not fp.is_file():
                continue
            b = fp.stat()
            fields = {}
            with fp.open(encoding="utf-8") as f:
                if f.readline(512).strip() != "---":
                    raise ValueError("frontmatter_missing")
                for i in range(256):
                    ln = f.readline(4096)
                    if ln.strip() == "---":
                        break
                    if not ln:
                        raise ValueError("frontmatter_truncated")
                    k, _, v = ln.partition(":")
                    if k in keys:
                        if k in fields:
                            raise ValueError("duplicate_frontmatter_key")
                        fields[k] = v.strip().strip('"').strip("'")
                else:
                    raise ValueError("frontmatter_over_cap")
            a = fp.stat()
            tid = fields.get("id")
            if not tid or tid in rows or (a.st_mtime_ns,a.st_size)!=(b.st_mtime_ns,b.st_size):
                raise ValueError("canonical_snapshot_unstable")
            rows[tid]=(fields.get("claimed_by",""), lease(fields.get("lease_until")))
        return rows
    identities = {}
    def db_snapshot(name):
        p = h / "state" / name
        if not p.is_file():
            raise ValueError("database_missing:"+name)
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro", uri=True, timeout=1) as con:
            con.execute("PRAGMA query_only=1")
            identities[name]=classify_opened_db(con,h / "state/queue.db")
            rows = con.execute("SELECT id,claimed_by,lease_until FROM tickets WHERE folder='대기' LIMIT ?",(cap+1,)).fetchall()
        if len(rows)>cap:
            raise ValueError("database_wait_over_cap:"+name)
        out={}
        for k,o,l in rows:
            if not k or k in out:
                raise ValueError("database_duplicate_id:"+name)
            out[k]=(str(o or ""),lease(l))
        return out
    def unknown_result(reason, **extra):
        return dict({"mode":"observe_only","status":"unknown","reason":reason,
                     "generation_evidence":"unavailable_in_mirror_schema",
                     "release_allowed":False}, **extra)
    try:
        md=md_snapshot()
        if not md:
            return unknown_result("canonical_wait_empty_unverified")
        mirror=db_snapshot("queue.db")
        if identities["queue.db"].get("status")!="pass":
            return unknown_result("canonical_source_identity_unverified",source_identity=identities)
        current_drift=sorted(k for k in set(md)|set(mirror) if md.get(k)!=mirror.get(k))
        if current_drift:
            return unknown_result("canonical_mirror_cohort_mismatch",mirror_drift_ids=current_drift[:10],source_identity=identities)
        if any(v[1]=="unknown" for v in md.values()):
            return unknown_result("canonical_lease_unverified",source_identity=identities)
        legacy=db_snapshot("tickets_wal.db")
        if md!=md_snapshot() or mirror!=db_snapshot("queue.db") or legacy!=db_snapshot("tickets_wal.db"):
            return unknown_result("concurrent_snapshot_change")
        if identities["queue.db"].get("status")!="pass" or identities["tickets_wal.db"].get("status")=="unknown":
            return unknown_result("source_identity_unverified",source_identity=identities)
        union=set(md)|set(mirror)|set(legacy)
        unknown=sorted(k for k in union if any(k in r and r[k][1]=="unknown" for r in (md,mirror,legacy)))
        mirror_drift=sorted(k for k in union if md.get(k)!=mirror.get(k))
        legacy_drift=sorted(k for k in union if md.get(k)!=legacy.get(k))
        confirmed=sorted(k for k in md if k in mirror and md[k]==mirror[k] and md[k][0] and md[k][1] not in ("","unknown") and legacy.get(k)!=md[k])
        return {"mode":"observe_only","status":"observed","counts":{
            "canonical_wait":len(md),"mirror_wait":len(mirror),"legacy_wait":len(legacy),
            "canonical_claimed_wait":sum(bool(v[0]) for v in md.values()),
            "mirror_claimed_wait":sum(bool(v[0]) for v in mirror.values()),
            "legacy_claimed_wait":sum(bool(v[0]) for v in legacy.values()),
            "mirror_drift":len(mirror_drift),"legacy_ref_mismatch":len(legacy_drift),
            "confirmed_legacy_lease_ref_mismatch":len(confirmed),"unknown_lease":len(unknown),"canonical_claimed_wait_missing_lease":sum(bool(v[0]) and v[1]=="" for v in md.values()),"legacy_id_missing":len(set(md)-set(legacy)),"legacy_id_extra":len(set(legacy)-set(md)),"legacy_owner_mismatch":sum(md[k][0]!=legacy[k][0] for k in set(md)&set(legacy)),"legacy_lease_mismatch":sum(md[k][1]!=legacy[k][1] for k in set(md)&set(legacy))},
            "source_identity":identities,"generation_evidence":"unavailable_in_mirror_schema","legacy_data_relation":"drift" if legacy_drift else "match","confirmed_ids":confirmed[:10],"claimed_missing_lease_ids":sorted(k for k,v in md.items() if v[0] and v[1]=="")[:10],"mirror_drift_ids":mirror_drift[:10],
            "unknown_lease_ids":unknown[:10],"release_allowed":False}
    except (OSError, sqlite3.Error, ValueError) as e:
        return unknown_result(type(e).__name__)


# 261226-PREVENTIVE-3GUARDS: 고아 .bak* 증가 자동 감지 (BAK_COUNT_WATCH_V1=0 이면 끔)
BAK_WATCH_ROOT_RELS = ("services/runtime/dashboard", "scripts", "state")
BAK_WATCH_EXCLUDE_DIRS = {"core_relock", "backups", "_backups", "backup_evidence", "node_modules",
                          "venvs", "__pycache__", ".git", ".ruff_cache", "_staging", "_archive",
                          "_bak_archive", "_legacy_bak_archive", "_archive_groups"}
BAK_COUNT_THRESHOLD_DEFAULT = 50


def _bak_watch_excluded_dir(name: str) -> bool:
    ln = name.lower()
    if name.startswith("."):
        return True
    if ln in BAK_WATCH_EXCLUDE_DIRS:
        return True
    return ("archive" in ln) or ("backup" in ln) or ln.startswith("_bak") or ln.endswith("_bak") or ln.startswith("bak_")


def bak_count_watch(h=None, threshold=None, roots=None):
    """비아카이브 .bak* 파일 수를 싼 값에 세어 임계값 초과만 경보한다(상태 없음 — 줄면 바로 조용).
    BAK_COUNT_WATCH_V1=0 이면 skipped. 기본 임계 50(BAK_COUNT_WATCH_THRESHOLD 로 조정)."""
    if os.getenv("BAK_COUNT_WATCH_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return {"status": "skipped", "rollback": True, "total": 0, "threshold": BAK_COUNT_THRESHOLD_DEFAULT,
                "breakdown": {}, "warn": False}
    h = pathlib.Path(h or H)
    try:
        thr = int(threshold if threshold is not None else os.getenv("BAK_COUNT_WATCH_THRESHOLD", BAK_COUNT_THRESHOLD_DEFAULT))
    except (TypeError, ValueError):
        thr = BAK_COUNT_THRESHOLD_DEFAULT
    rels = tuple(roots) if roots else BAK_WATCH_ROOT_RELS
    breakdown = {}
    total = 0
    for rel in rels:
        root = h / rel
        if not root.is_dir():
            breakdown[rel] = 0
            continue
        n = 0
        for dp, dn, fn in os.walk(root):
            dn[:] = [d for d in dn if not _bak_watch_excluded_dir(d)]
            for f in fn:
                if ".bak" in f:
                    n += 1
        breakdown[rel] = n
        total += n
    return {"status": "warn" if total > thr else "ok", "rollback": False, "total": total,
            "threshold": thr, "breakdown": breakdown, "warn": total > thr}


# 261226-ZG-B2-SELECT4: Z93 Silent Upsert Overwrite Detector (롤백: SILENT_UPSERT_GUARD=0)
def _z93_row_digest(row: dict) -> str:
    canonical = json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def check_z93_silent_upsert(rows=None, key_field: str = "id") -> dict:
    """Detect duplicate primary keys with conflicting row payloads (Z93)."""
    if (
        os.environ.get("ZERO_GUARDS_TOP10_B2_V1", "1").strip() == "0"
        or os.environ.get("SILENT_UPSERT_GUARD", "1").strip() == "0"
    ):
        return {
            "id": "Z93",
            "status": "SKIPPED_ROLLBACK",
            "finding_count": 0,
            "excluded_count": 0,
            "findings": [],
            "excluded": [],
            "details": {"reason": "SILENT_UPSERT_GUARD=0"},
        }
    items = rows or []
    seen = {}
    findings = []
    excluded = []
    for idx, row in enumerate(items):
        if not isinstance(row, dict) or key_field not in row:
            continue
        pk = json.dumps(row[key_field], sort_keys=True, ensure_ascii=False)
        digest = _z93_row_digest(row)
        if pk not in seen:
            seen[pk] = digest
        elif seen[pk] == digest:
            excluded.append({"key": row[key_field], "row_index": idx, "reason": "identical_hash_idempotent"})
        else:
            findings.append({
                "key": row[key_field],
                "row_index": idx,
                "first_hash": seen[pk][:12],
                "conflict_hash": digest[:12],
                "reason": "conflicting_duplicate_pk",
            })
    return {
        "id": "Z93",
        "status": "ALERT" if findings else "OK",
        "finding_count": len(findings),
        "excluded_count": len(excluded),
        "findings": findings,
        "excluded": excluded,
        "details": {"total_rows": len(items), "unique_keys": len(seen), "key_field": key_field},
    }


def run_scan(quarantine: bool = False) -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)

    # 1) 0-byte files in data/
    if DATA_DIR.exists():
        for p in sorted(DATA_DIR.rglob("*")):
            if p.is_file() and not p.name.startswith("."):
                try:
                    if p.stat().st_size == 0:
                        hits["zero_byte_data_file"].append(str(p.relative_to(DATA_DIR)))
                except OSError:
                    pass

    # 2) Study app checks: off-scope subject, OCR 0 chars, missing/dup answers
    study_candidates = []
    if DATA_DIR.exists():
        study_candidates.extend(DATA_DIR.glob("*study*.json"))
    study_html = H / "services/runtime/dashboard/study.html"
    if study_html.exists():
        txt = study_html.read_text(encoding="utf-8", errors="ignore")
        for kw in OFF_SCOPE_KEYWORDS:
            if kw in txt:
                hits["study_off_scope_subject"].append(f"study.html:{kw}")

    for sp in study_candidates:
        data = _safe_json(sp)
        if data is None:
            continue
        raw = json.dumps(data, ensure_ascii=False)
        if sp.name not in OFF_SCOPE_EXEMPT_FILES:
            for kw in OFF_SCOPE_KEYWORDS:
                if kw in raw:
                    hits["study_off_scope_subject"].append(f"{sp.name}:{kw}")
        if "코레일" in raw:
            hits["study_korail_leak"].append(f"{sp.name}:코레일")
        items = data if isinstance(data, list) else data.get("items", data.get("questions", []))
        if isinstance(items, list):
            seen_ids = set()
            for idx, it in enumerate(items):
                if not isinstance(it, dict):
                    continue
                ocr_txt = it.get("ocr_text")
                if ocr_txt is not None and len(str(ocr_txt).strip()) == 0:
                    hits["study_ocr_zero_chars"].append(f"{sp.name}#{idx}")
                has_note = bool(str(it.get("answer_note") or "").strip())
                if "answer" in it and (it.get("answer") is None or str(it.get("answer")).strip() == "") and not has_note:
                    hits["study_answer_missing_or_dup"].append(f"{sp.name}#{idx}:missing")
                choices = it.get("choices")
                if isinstance(choices, list):
                    norm_c = [str(c).strip() for c in choices if str(c).strip()]
                    if len(norm_c) >= 2 and len(norm_c) != len(set(norm_c)):
                        hits["study_answer_missing_or_dup"].append(f"{sp.name}#{idx}:dup_choice")
                item_id = str(it.get("id") or "").strip()
                if item_id:
                    if item_id in seen_ids:
                        hits["study_answer_missing_or_dup"].append(f"{sp.name}#{idx}:dup_id")
                    seen_ids.add(item_id)
            _z93_study = check_z93_silent_upsert([it for it in items if isinstance(it, dict)], key_field="id")
            if _z93_study.get("status") == "ALERT":
                for _zf in (_z93_study.get("findings") or [])[:10]:
                    hits["silent_upsert_overwrite"].append(f"{sp.name}:{_zf['key']}#{_zf['row_index']}")

    # 3) Invest app checks: dup ticker values, 0 vs uncollected, stale chart >=12d, dup asset card
    for ip in (H / "state/invest_4pillar_scores.json", DATA_DIR / "invest_4pillar_scores.json"):
        if not ip.exists():
            continue
        idata = _safe_json(ip)
        if not isinstance(idata, dict):
            continue
        items = idata.get("tickers") or idata.get("scores") or idata.get("items") or {}
        if isinstance(items, dict):
            sig_map = collections.defaultdict(list)
            for sym, val in items.items():
                if not isinstance(val, dict):
                    continue
                sig = json.dumps({k: val.get(k) for k in sorted(val.keys()) if k not in ("symbol", "ticker", "name", "updated_at")}, sort_keys=True)
                sig_map[sig].append(sym)
                st = str(val.get("status") or "").lower()
                sc = val.get("score")
                if st in ("uncollected", "missing", "미수신", "미집계") and sc == 0:
                    hits["invest_zero_vs_uncollected"].append(f"{ip.name}:{sym}")
            for sig, syms in sig_map.items():
                if len(syms) > 1:
                    hits["invest_dup_ticker_values"].append(f"{ip.name}:{'='.join(syms[:4])}")
        elif isinstance(items, list):
            seen_sym = set()
            for idx, val in enumerate(items):
                if not isinstance(val, dict):
                    continue
                sym = str(val.get("symbol") or val.get("ticker") or "").strip()
                if sym:
                    if sym in seen_sym:
                        hits["invest_dup_asset_card"].append(f"{ip.name}:{sym}")
                    seen_sym.add(sym)
                if val.get("sample_count") is not None:
                    try:
                        if int(val["sample_count"]) < 10:
                            hits["invest_stale_chart_or_small_sample"].append(f"{ip.name}:{sym}:n={val['sample_count']}")
                    except (TypeError, ValueError):
                        pass

    cf_path = DATA_DIR / "chart_freshness.json"
    if cf_path.exists():
        cf = _safe_json(cf_path)
        if isinstance(cf, dict):
            today = datetime.date.today()
            for k, v in cf.items():
                if isinstance(v, dict):
                    d_str = str(v.get("as_of") or v.get("date") or "")[:10]
                    if len(d_str) == 10:
                        try:
                            age = (today - datetime.date.fromisoformat(d_str)).days
                            if age >= 12:
                                hits["invest_stale_chart_or_small_sample"].append(f"{k}:{age}d")
                        except ValueError:
                            pass

    # 4) Invest JSON NaN / null / stale timestamp check
    for inv_name in ("invest_daily_guide.json", "invest_cockpit_snapshot.json", "invest_4pillar_scores.json"):
        inv_p = DATA_DIR / inv_name
        if inv_p.exists():
            raw_txt = inv_p.read_text(encoding="utf-8", errors="ignore")
            if ": NaN" in raw_txt or ":NaN" in raw_txt:
                hits["invest_zero_vs_uncollected"].append(f"{inv_name}:NaN")

    # 4b) Invest READ_ONLY invariant check
    inv_pil = DATA_DIR / "invest_pillars.json"
    if inv_pil.exists():
        pdata = _safe_json(inv_pil)
        if isinstance(pdata, dict) and pdata.get("mode") != "READ_ONLY":
            hits["invest_readonly_violation"].append(f"invest_pillars.json:mode={pdata.get('mode')}")

    # 5) Music app broken metadata check
    _check_music_metadata(hits)

    # 6) 고아 .bak* 증가 감시 (비아카이브 dashboard/scripts/state)
    bak_watch = bak_count_watch()
    if bak_watch.get("warn"):
        hits["orphan_bak_bloat"].append(
            "total=%d>threshold=%d (%s)" % (bak_watch["total"], bak_watch["threshold"],
                                            " ".join("%s=%d" % (k.split("/")[-1], v) for k, v in bak_watch["breakdown"].items())))

    quarantined = _quarantine_zero_byte_files(hits["zero_byte_data_file"]) if quarantine else []

    keys = (
        "study_off_scope_subject",
        "study_korail_leak",
        "study_ocr_zero_chars",
        "study_answer_missing_or_dup",
        "invest_dup_ticker_values",
        "invest_zero_vs_uncollected",
        "invest_stale_chart_or_small_sample",
        "invest_dup_asset_card",
        "invest_readonly_violation",
        "music_broken_metadata",
        "zero_byte_data_file",
        "orphan_bak_bloat",
        "silent_upsert_overwrite",
    )
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        # 261231-786 체크2: 적발 있으면 ok=False (롤백 BUG_SCAN_HONEST_V1=0)
        "ok": os.getenv("BUG_SCAN_HONEST_V1", "1") == "0" or sum(len(hits[k]) for k in keys) == 0,
        "elapsed_ms": elapsed_ms,
        "quarantined": quarantined,
        "bak_count_watch": bak_watch,
        "queue_db_ref_observation": observe_queue_db_ref(),
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    if "--queue-db-ref-only" in sys.argv[1:]:
        print(json.dumps(observe_queue_db_ref(), ensure_ascii=False))
        return 0
    as_json = "--json" in sys.argv[1:]
    quarantine = "--quarantine" in sys.argv[1:]
    res = run_scan(quarantine=quarantine)
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"DATA_BUG_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
