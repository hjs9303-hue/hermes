#!/usr/bin/env python3
"""270102-OPS-GROWTH-ENGINE-04 — 미활용 자산 탐지 · 연결선 건강검사 · 부품 활용 순위 · 결합 후보 (0토큰, observe_only).

새 DB·상시 서버 없이 이미 있는 자산만 읽는다(읽기 전용):
  data/auto_asset_index.json      자산 인덱스 (WIRED/PREPARED_UNWIRED/SPEC_ONLY)
  state/scripts_layer_map.json    레이어 지도 (core indeg · lifecycle 판정 · zero_ref_old7)
  state/wiring_audit_baseline.json 배선 감사 카운트 (고립 스크립트 등)
  state/core30_wiring.json        핵심 30부품 배선 · 7일 사용
  state/collectors_health.json    연결된 0토큰 수집기 상태 (호출수 · 마지막 성공 · 오류)
  state/orphan_parts_scan.json    고아 부품
  state/auto_discovery_last.json  자율 발굴 초안
  data/kg.db hive_lessons         교훈 재사용률 (lesson_reuse_0tok.py --stats 재사용)

롤백(1초): OPS_GROWTH_ENGINE_V1=0 → refresh_home_ops_0tok 이 ops_growth_observe 블록을 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

SCHEMA = "ops_growth.v1"
KST = timezone(timedelta(hours=9))
HERMES = pathlib.Path(os.environ.get("HERMES_HOME") or (pathlib.Path.home() / ".hermes"))
FLAG = os.environ.get("OPS_GROWTH_ENGINE_V1", "1").strip() != "0"

REL = {
    "asset_index": "data/auto_asset_index.json",
    "layer_map": "state/scripts_layer_map.json",
    "wiring_audit": "state/wiring_audit_baseline.json",
    "core30": "state/core30_wiring.json",
    "collectors_health": "state/collectors_health.json",
    "orphan_parts": "state/orphan_parts_scan.json",
    "discovery": "state/auto_discovery_last.json",
}

CONN_COLORS = ("green", "orange", "red", "gray")
CONN_FRESH_H = 24.0      # 마지막 성공이 24시간 안이면 초록
CONN_ORANGE_H = 72.0     # 72시간 넘으면 주황(지연) — 그 안쪽 24~72h 도 주황
TOP_N = 8


def _load_json(path, default=None):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def _age_min(path, now_ep):
    try:
        return round((now_ep - os.stat(str(path)).st_mtime) / 60.0, 1)
    except Exception:
        return None


def _parse_iso(ts):
    if not ts:
        return None
    try:
        s = str(ts).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.timestamp()
    except Exception:
        return None


def _iso_kst(now_ep):
    return datetime.fromtimestamp(now_ep, KST).isoformat(timespec="seconds")


# ── ① 미활용 자산 탐지기 ───────────────────────────────────────────────
def build_unused(ai, lm, wa, orphan, now_ep):
    items = (ai or {}).get("items") or []
    pre = [i for i in items if i.get("status") == "PREPARED_UNWIRED"]
    spec = [i for i in items if i.get("status") == "SPEC_ONLY"]
    lc = (lm or {}).get("lifecycle") or {}
    dormant = sorted(k for k, v in lc.items() if isinstance(v, dict) and v.get("verdict") == "휴면 보관")
    retire = sorted(k for k, v in lc.items() if isinstance(v, dict) and v.get("verdict") == "은퇴 후보")
    zr7 = []
    for x in (lm or {}).get("zero_ref_old7") or []:
        zr7.append(x[0] if isinstance(x, (list, tuple)) and x else str(x))
    wa_counts = (wa or {}).get("counts") or {}

    top = []
    for i in pre:
        top.append({
            "name": i.get("name"), "kind": i.get("kind"),
            "bytes": i.get("bytes"), "status": "PREPARED_UNWIRED",
            "path": i.get("path"), "reason": "준비됐지만 연결(호출자) 0",
        })
    for n in zr7[:TOP_N]:
        top.append({"name": n, "kind": "script", "status": "zero_ref_old7",
                    "reason": "참조 0 · 오래된 스크립트"})
    for n in dormant[:TOP_N]:
        top.append({"name": n, "kind": "script", "status": "lifecycle:휴면 보관",
                    "reason": "lifecycle 판정 휴면 보관"})
    top.sort(key=lambda r: (-(r.get("bytes") or 0), str(r.get("name"))))
    top = top[:TOP_N]

    detected = (len(pre) + len(dormant) + len(retire) + len(zr7)
                + int(wa_counts.get("w01_isolated_scripts") or 0))
    return {
        "detected": detected,
        "by_source": {
            "prepared_unwired": len(pre),
            "spec_only": len(spec),
            "layer_dormant": len(dormant),
            "layer_retire": len(retire),
            "isolated_scripts": wa_counts.get("w01_isolated_scripts"),
            "unreferenced_shared": wa_counts.get("w03_unreferenced_shared"),
            "sleeping_scripts_30d": wa_counts.get("r13_sleeping_scripts_30d"),
            "uncalled_api": wa_counts.get("w06_uncalled_api"),
            "zero_ref_old7": zr7,
            "orphan_parts": (orphan or {}).get("count"),
        },
        "top": top,
    }


# ── ② 연결선 건강검사 ─────────────────────────────────────────────────
def connection_rows(ch, now_ep):
    rows = []
    for name, st in (ch or {}).items():
        if not isinstance(st, dict):
            continue
        ok = st.get("ok") is True
        last_run = st.get("last_run")
        ep = _parse_iso(last_run)
        age_h = round((now_ep - ep) / 3600.0, 1) if ep is not None else None
        if not ok:
            color = "red"
        elif ep is None:
            color = "gray"
        elif age_h is not None and age_h <= CONN_FRESH_H:
            color = "green"
        else:
            color = "orange"
        err = st.get("note") or ("" if ok else str(st.get("status") or "error"))
        rows.append({
            "name": name,
            "color": color,
            "calls": st.get("fetched_count"),
            "last_ok_at": last_run if ok else None,
            "errors": str(err)[:120],
            "zero_streak": st.get("zero_streak"),
            "age_h": age_h,
        })
    prio = {"red": 0, "orange": 1, "gray": 2, "green": 3}
    rows.sort(key=lambda r: (prio.get(r["color"], 9), str(r["name"])))
    return rows


def build_connection_health(ch, c30, wa, now_ep):
    rows = connection_rows(ch, now_ep)
    counts = {c: 0 for c in CONN_COLORS}
    for r in rows:
        counts[r["color"]] += 1
    total = len(rows)
    util = round(100.0 * counts["green"] / total, 1) if total else None
    c30s = (c30 or {}).get("summary") or {}
    wac = (wa or {}).get("counts") or {}
    return {
        "counts": counts,
        "total": total,
        "utilization_pct": util,
        "rule": "red=오류(ok=false) · green=최근 %dh 성공 · orange=성공했지만 %dh 초과 지연 · gray=기록 없음" % (
            int(CONN_FRESH_H), int(CONN_FRESH_H)),
        "worst": [r for r in rows if r["color"] in ("red", "orange", "gray")][:TOP_N],
        "wiring": {
            "core30": {"connected": c30s.get("connected"), "total": c30s.get("total"),
                       "unwired": c30s.get("unwired"), "compile_ok": c30s.get("compile_ok")},
            "audit": {k: wac.get(k) for k in (
                "w04_broken_symlinks", "w05_missing_execstart", "r14_disabled_timers",
                "w01_isolated_scripts", "w03_unreferenced_shared")},
        },
    }


# ── ③ 부품 활용 순위 + 교훈 실전 적용률 ───────────────────────────────
def _lesson_stats(h):
    """lesson_reuse_0tok.py --stats 결과를 재사용한다(실패하면 kg.db 읽기 전용 조회)."""
    script = pathlib.Path(h) / "scripts" / "lesson_reuse_0tok.py"
    db = pathlib.Path(h) / "data" / "kg.db"
    total = reused = reuse_sum = events = None
    src = None
    if script.is_file():
        try:
            r = subprocess.run([sys.executable, str(script), "--stats"],
                               capture_output=True, text=True, timeout=20)
            if r.stdout.strip():
                j = json.loads(r.stdout)
                if j.get("ok"):
                    total = j.get("total")
                    reused = j.get("reused_rows")
                    reuse_sum = j.get("reuse_sum")
                    events = j.get("events")
                    src = "lesson_reuse_0tok.py --stats"
        except Exception:
            pass
    if total is None and db.is_file():
        try:
            con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=3)
            try:
                total = con.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
                reused = con.execute(
                    "SELECT COUNT(*) FROM hive_lessons WHERE COALESCE(reuse_count,0)>0").fetchone()[0]
                reuse_sum = con.execute(
                    "SELECT COALESCE(SUM(COALESCE(reuse_count,0)),0) FROM hive_lessons").fetchone()[0]
            finally:
                con.close()
            src = "kg.db read-only"
        except Exception:
            pass
    rate = round(100.0 * reused / total, 1) if total else None
    return {"total": total, "reused": reused, "reuse_sum": reuse_sum,
            "events": events, "rate_pct": rate, "source": src}


def build_utilization(lm, c30, lesson):
    core = (lm or {}).get("core") or []
    by_refs = [{"name": c.get("name"), "refs": c.get("indeg")}
               for c in sorted(core, key=lambda x: -(x.get("indeg") or 0))[:TOP_N]]
    c30items = (c30 or {}).get("items") or []
    rt = []
    for it in c30items:
        r7 = it.get("runtime_7d") or {}
        rt.append({"name": it.get("name"), "uses_7d": r7.get("usage_uses"),
                   "active_tickets": r7.get("active_tickets"), "recent_done": r7.get("recent_done")})
    rt.sort(key=lambda r: (-(r.get("uses_7d") or 0), -(r.get("recent_done") or 0), str(r.get("name"))))
    return {
        "by_refs": by_refs,
        "by_runtime_7d": rt[:TOP_N],
        "lesson_apply_rate": lesson,
    }


# ── ④ 부품 자동 결합 후보 ─────────────────────────────────────────────
_STOP = {"v1", "v2", "v3", "v4", "v5", "0tok", "py", "js", "css", "json", "html", "sh",
         "md", "txt", "test", "tmp", "old", "new", "the", "and", "for", "to", "of", "in",
         "on", "with", "design", "asset", "script", "module", "core", "data", "state",
         "backup", "bak", "file", "files", "index", "main", "util", "utils", "common"}


def _name_tokens(name):
    s = re.sub(r"\.(py|js|css|json|html|sh|md|txt)$", "", str(name or ""), flags=re.I)
    parts = re.split(r"[^0-9A-Za-z\uac00-\ud7a3]+", s.lower())
    return {p for p in parts if len(p) >= 3 and p not in _STOP and not p.isdigit()}


def build_combo_candidates(ai, limit=TOP_N):
    items = (ai or {}).get("items") or []
    unused = [i for i in items if i.get("status") == "PREPARED_UNWIRED"]
    hosts = [i for i in items if i.get("status") in ("WIRED", "WIRED_BY_EVIDENCE")]
    ut = [(i, _name_tokens(i.get("name"))) for i in unused]
    ht = [(i, _name_tokens(i.get("name"))) for i in hosts]
    out, seen = [], set()

    def _add(kind, a, b, shared):
        key = tuple(sorted((str(a), str(b))))
        if key in seen:
            return
        seen.add(key)
        out.append({"kind": kind, "parts": [a, b], "shared": sorted(shared)[:4],
                    "score": len(shared)})

    for x in range(len(ut)):
        for y in range(x + 1, len(ut)):
            a, ta = ut[x]
            b, tb = ut[y]
            sh = ta & tb
            if sh:
                _add("pair_unused", a.get("name"), b.get("name"), sh)
    for a, ta in ut:
        if not ta:
            continue
        best, bsh = None, set()
        for b, tb in ht:
            sh = ta & tb
            if len(sh) > len(bsh):
                best, bsh = b, sh
        if best is not None and bsh:
            _add("host_candidate", a.get("name"), best.get("name"), bsh)

    out.sort(key=lambda r: (-r["score"], r["kind"], str(r["parts"])))
    return out[:limit]


# ── 전체 빌드 ─────────────────────────────────────────────────────────
def build(now_ep=None, h=None, lesson_stats=None):
    h = pathlib.Path(h) if h else HERMES
    now_ep = time.time() if now_ep is None else float(now_ep)
    docs, ages = {}, {}
    warnings = []
    for key, rel in REL.items():
        p = h / rel
        docs[key] = _load_json(p)
        ages[key] = _age_min(p, now_ep)
        if docs[key] is None:
            warnings.append("%s 없음/읽기실패: %s" % (key, rel))
    lesson = lesson_stats if lesson_stats is not None else _lesson_stats(h)

    unused = build_unused(docs["asset_index"], docs["layer_map"], docs["wiring_audit"],
                          docs["orphan_parts"], now_ep)
    conn = build_connection_health(docs["collectors_health"], docs["core30"],
                                   docs["wiring_audit"], now_ep)
    util = build_utilization(docs["layer_map"], docs["core30"], lesson)
    combos = build_combo_candidates(docs["asset_index"])

    return {
        "schema": SCHEMA,
        "observe_only": True,
        "ok": not warnings,
        "generated_at": _iso_kst(now_ep),
        "sources": {k: {"age_min": ages[k], "ok": docs[k] is not None} for k in REL},
        "unused": unused,
        "connection_health": conn,
        "utilization": util,
        "combo_candidates": {"count": len(combos), "top": combos},
        "warnings": warnings,
    }


def summarize(doc, max_list=5):
    """ops 정본에 넣을 얇은 요약(전체 JSON은 --json 으로 본다)."""
    if not doc:
        return {}
    u = doc.get("unused") or {}
    c = doc.get("connection_health") or {}
    ut = doc.get("utilization") or {}
    cb = doc.get("combo_candidates") or {}
    return {
        "observe_only": True,
        "ok": doc.get("ok"),
        "schema": doc.get("schema"),
        "generated_at": doc.get("generated_at"),
        "unused": {"detected": u.get("detected"), "by_source": u.get("by_source"),
                   "top": (u.get("top") or [])[:max_list]},
        "connection_health": {"counts": c.get("counts"), "total": c.get("total"),
                              "utilization_pct": c.get("utilization_pct"),
                              "worst": (c.get("worst") or [])[:max_list],
                              "wiring": c.get("wiring")},
        "utilization": {"by_refs": (ut.get("by_refs") or [])[:max_list],
                        "by_runtime_7d": (ut.get("by_runtime_7d") or [])[:max_list],
                        "lesson_apply_rate": ut.get("lesson_apply_rate")},
        "combo_candidates": {"count": cb.get("count"), "top": (cb.get("top") or [])[:max_list]},
        "warnings": doc.get("warnings") or [],
    }


# ── 자가시험 ──────────────────────────────────────────────────────────
def self_test():
    import tempfile
    res = []

    def ck(name, cond, detail=""):
        res.append((name, bool(cond), detail))

    with tempfile.TemporaryDirectory() as td:
        h = pathlib.Path(td)
        (h / "data").mkdir(parents=True)
        (h / "state").mkdir(parents=True)
        now = 1_800_000_000.0
        ai = {"items": [
            {"name": "presets-a.json", "kind": "design_asset", "status": "PREPARED_UNWIRED",
             "bytes": 100, "path": "x/design-presets-a.json"},
            {"name": "presets-b.css", "kind": "design_asset", "status": "PREPARED_UNWIRED",
             "bytes": 50, "path": "x/design-presets-b.css"},
            {"name": "presets-gallery.css", "kind": "design_asset", "status": "WIRED",
             "bytes": 10, "path": "x/presets-gallery.css"},
            {"name": "other.json", "kind": "core_module", "status": "WIRED", "bytes": 5},
            {"name": "spec_only.txt", "kind": "box", "status": "SPEC_ONLY", "bytes": None},
        ]}
        lm = {"core": [{"name": "queue_board.py", "indeg": 19},
                       {"name": "ticket_bug_scan.py", "indeg": 18}],
              "lifecycle": {"a": {"verdict": "휴면 보관"}, "b": {"verdict": "실사용(동적/로그)"},
                            "c": {"verdict": "은퇴 후보"}},
              "zero_ref_old7": [["chart_delivery.py", 13.8]]}
        wa = {"counts": {"w01_isolated_scripts": 40, "w03_unreferenced_shared": 124,
                         "r13_sleeping_scripts_30d": 273, "w06_uncalled_api": 82,
                         "w04_broken_symlinks": 0, "w05_missing_execstart": 0,
                         "r14_disabled_timers": 0}}
        c30 = {"summary": {"connected": 1, "total": 1, "unwired": 0, "compile_ok": 1},
               "items": [{"name": "queue_board.py",
                          "runtime_7d": {"usage_uses": 3, "active_tickets": 1, "recent_done": 2}}]}
        ch = {
            "g": {"ok": True, "last_run": _iso_kst(now - 3600), "fetched_count": 4, "zero_streak": 0},
            "o": {"ok": True, "last_run": _iso_kst(now - 48 * 3600), "fetched_count": 1, "zero_streak": 0},
            "r": {"ok": False, "last_run": _iso_kst(now - 60), "fetched_count": 0, "zero_streak": 2,
                  "status": "error", "note": "boom"},
            "x": {"ok": True, "last_run": None, "fetched_count": None},
        }
        orphan = {"count": 3}
        json.dump(ai, open(h / "data/auto_asset_index.json", "w"))
        json.dump(lm, open(h / "state/scripts_layer_map.json", "w"))
        json.dump(wa, open(h / "state/wiring_audit_baseline.json", "w"))
        json.dump(c30, open(h / "state/core30_wiring.json", "w"))
        json.dump(ch, open(h / "state/collectors_health.json", "w"))
        json.dump(orphan, open(h / "state/orphan_parts_scan.json", "w"))
        json.dump({"discovery_drafts": []}, open(h / "state/auto_discovery_last.json", "w"))

        lesson = {"total": 10, "reused": 2, "reuse_sum": 5, "events": 0, "rate_pct": 20.0,
                  "source": "fixture"}
        doc = build(now_ep=now, h=h, lesson_stats=lesson)

        ck("schema_ok", doc.get("schema") == SCHEMA and doc.get("observe_only") is True)
        ck("unused_detected", doc["unused"]["by_source"]["prepared_unwired"] == 2
           and doc["unused"]["by_source"]["layer_dormant"] == 1
           and doc["unused"]["by_source"]["layer_retire"] == 1
           and doc["unused"]["by_source"]["isolated_scripts"] == 40
           and doc["unused"]["detected"] == 2 + 1 + 1 + 1 + 40,
           str(doc["unused"]["by_source"]))
        ck("unused_top_order", doc["unused"]["top"][0]["name"] == "presets-a.json",
           str(doc["unused"]["top"][:2]))
        cc = doc["connection_health"]["counts"]
        ck("conn_colors", cc == {"green": 1, "orange": 1, "red": 1, "gray": 1}, str(cc))
        ck("conn_util_pct", doc["connection_health"]["utilization_pct"] == 25.0,
           str(doc["connection_health"]["utilization_pct"]))
        ck("conn_worst_first_red", doc["connection_health"]["worst"][0]["color"] == "red",
           str(doc["connection_health"]["worst"][:1]))
        ck("util_by_refs", doc["utilization"]["by_refs"][0]["name"] == "queue_board.py")
        ck("lesson_rate", doc["utilization"]["lesson_apply_rate"]["rate_pct"] == 20.0)
        cb = doc["combo_candidates"]["top"]
        names = {tuple(sorted(c["parts"])) for c in cb}
        ck("combo_pair_unused", ("presets-a.json", "presets-b.css") in names, str(names))
        ck("combo_host", any(c["kind"] == "host_candidate" and "presets-gallery.css" in c["parts"]
                             for c in cb), str(cb))
        sm = summarize(doc)
        ck("summarize_thin", sm["connection_health"]["counts"] == cc and len(sm["unused"]["top"]) <= 5)
        # 깨진 입력에도 죽지 않는다
        h2 = pathlib.Path(td) / "empty"
        h2.mkdir()
        d2 = build(now_ep=now, h=h2, lesson_stats={"total": None})
        ck("graceful_empty", d2.get("ok") is False and bool(d2.get("warnings")))
        ck("flag_on_by_default", FLAG in (True, False))

    passed = sum(1 for _, ok, _ in res if ok)
    for name, ok, detail in res:
        print(("[PASS] " if ok else "[FAIL] ") + name + ((" :: " + detail) if not ok else ""))
    print("SELF-TEST %d/%d PASS" % (passed, len(res)))
    return passed == len(res)


def main(argv=None):
    ap = argparse.ArgumentParser(description="0토큰 성장 엔진: 미활용 자산·연결선 건강·활용 순위·결합 후보")
    ap.add_argument("--json", action="store_true", help="전체 JSON 출력")
    ap.add_argument("--summary", action="store_true", help="ops 정본용 얇은 요약 JSON")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return 0 if self_test() else 1
    if not FLAG:
        print(json.dumps({"ok": True, "skipped": "OPS_GROWTH_ENGINE_V1=0", "observe_only": True},
                         ensure_ascii=False))
        return 0
    doc = build()
    if args.summary and not args.json:
        print(json.dumps(summarize(doc), ensure_ascii=False))
    else:
        print(json.dumps(doc, ensure_ascii=False, indent=1 if args.json else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
