#!/usr/bin/env python3
"""Unified 0-token data quality scanner (shared standard: skills/data-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/data_bug_scan.py
  python3 ~/.hermes/scripts/data_bug_scan.py --json
"""
import collections
import datetime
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
    )
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "quarantined": quarantined,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    as_json = "--json" in sys.argv[1:]
    quarantine = "--quarantine" in sys.argv[1:]
    res = run_scan(quarantine=quarantine)
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"DATA_BUG_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
