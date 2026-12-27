#!/usr/bin/env python3
"""compound_bypass_audit.py — 0토큰 코어 우회 + 대시보드 고립·정체 전수 감지기 + 래칫 (261227)."""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import time

HOME = pathlib.Path.home()
ROOT = HOME / ".hermes/scripts"
DASH = HOME / ".hermes/services/runtime/dashboard"
STATE = HOME / ".hermes/state/compound_bypass_audit.json"
BASELINE = HOME / ".hermes/state/compound_bypass_baseline.json"

RULES = {
    "direct_loadavg_bypass": {
        "core": "load_gate.py",
        "rx": re.compile(r"os\.getloadavg\(|/proc/loadavg"),
        "allow": {"load_gate.py", "before_after_stats.py", "daily_scorecard.py", "evidence_metrics.py", "compound_bypass_audit.py"},  # 261227: 감지기 자신의 정규식 문자열
    },
    "direct_ntfy_bypass": {
        "core": "ntfy_core_push.py",
        "rx": re.compile(r"ntfy\.sh|127\.0\.0\.1:8093|/ntfy|send_ntfy\("),
        "allow": {"ntfy_core_push.py", "compound_bypass_audit.py"},
    },
    "direct_telegram_bypass": {
        "core": "telegram_sender.py",
        "rx": re.compile(r"api\.telegram\.org/bot"),
        # 261227 슬롯E: send_telegram_alert.py 는 telegram_sender 가 load_token/direct_send/
        # direct_send_file 로 직접 쓰는 저수준 전송 정본(같은 코어 가족)이라 allow 한다.
        "allow": {"telegram_sender.py", "briefings/telegram_sender.py", "send_telegram_alert.py"},
    },
    "top_level_relative_import": {
        "core": "absolute_import",
        "rx": re.compile(r"^from \.", re.M),
        "allow": {"chart_delivery.py"},
    },
    "direct_llm_url_bypass": {
        "core": "free_llm_helper.py",
        "rx": re.compile(r"generativelanguage\.googleapis|api\.groq\.com|api\.cerebras\.ai|integrate\.api\.nvidia"),
        "allow": {"free_llm_helper.py"},
    },
    # 261227 INVEST READ_ONLY 래칫: 실제 주문/매매 API 엔드포인트(키스·알파카·업비트 등)가
    # 스크립트 어디에도 들어오면 실패한다. 2026-12-27 전수 검사 0건(투자 스크립트 전부 조회 전용).
    # 다시 켜야 하면 사용자 승인 후 이 규칙과 허용 목록을 고친다(조용히 우회 금지).
    "invest_order_endpoint_bypass": {
        "core": "quant_zero_math.py (INVEST READ_ONLY)",
        "rx": re.compile(
            r"TTTC080[0-9]U|TTTS03[0-9]{2}U|VTTC08[0-9]{2}U|VTTS03[0-9]{2}U"
            r"|/uapi/(?:domestic|overseas)-stock/order|order-cash|/uapi/domestic-futureoption/order"
            r"|api\.upbit\.com[^\n]{0,60}/orders"
            r"|/v2/orders|alpaca[^\n]{0,60}/orders"
            r"|create_order\(|create_market_order\(|create_limit_order\(|create_stop_order\("
            r"|place_order\(|submit_order\(|cancel_order\(|modify_order\("
        ),
        # app_builder.py 는 금지 함수 이름을 검사하는 가드 자신(문자열 "place_order(1)")이라 허용.
        "allow": {"compound_bypass_audit.py", "app_builder.py"},
    },
}


def _scan_dashboard() -> dict:
    if not DASH.exists():
        return {}
    now = time.time()
    jsons = sorted(DASH.glob("*.json"))
    htmls = sorted(DASH.glob("*.html"))
    html_js = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in htmls + list(DASH.glob("*.js")) + list((DASH / "static/shared").glob("*.js")) + list((DASH / "routes").glob("*.py")) + ([ROOT / "work_core.py"] if (ROOT / "work_core.py").is_file() else [])
    )
    home_blob = ""
    for hn in ("home3.html", "index.html", "collab.html"):
        hp = DASH / hn
        if hp.exists():
            home_blob += hp.read_text(encoding="utf-8", errors="ignore")

    stale = [j.name for j in jsons if now - j.stat().st_mtime > 7 * 86400]
    orphan_j = [j.name for j in jsons if j.name not in html_js]
    orphan_h = [h.name for h in htmls if h.name not in home_blob and h.name not in ("home3.html", "index.html")]
    return {
        "stale_dashboard_json": {"core": "dashboard/refresh", "count": len(stale), "files": stale},
        "orphan_dashboard_json": {"core": "dashboard/wire", "count": len(orphan_j), "files": orphan_j},
        "orphan_dashboard_html": {"core": "home3.html", "count": len(orphan_h), "files": orphan_h},
    }


def scan() -> dict:
    files = [
        p for p in ROOT.rglob("*.py")
        if not any(x in p.parts for x in ("backup", "backups", "_archive", "archive_unused", "__pycache__", "bak"))
    ]
    out = {"ts": int(time.time()), "scanned_files": len(files), "total_hits": 0, "rules": {}}
    # 261227 COMPOUND_BYPASS_SCAN_ONCE_V1: 파일마다 7개 규칙을 돌려 읽던 것을 파일 1회 읽기로 바꾼다.
    #   판정 규칙·allow 목록·출력 모양은 그대로. 롤백: COMPOUND_BYPASS_SCAN_ONCE_V1=0 → 예전 규칙별 재읽기.
    _once = os.environ.get("COMPOUND_BYPASS_SCAN_ONCE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    if _once:
        hits_by_rule = {rname: [] for rname in RULES}
        for p in sorted(files):
            rel = str(p.relative_to(ROOT))
            txt = None
            for rname, cfg in RULES.items():
                if rel in cfg["allow"] or p.name in cfg["allow"]:
                    continue
                if txt is None:
                    try:
                        txt = p.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        txt = ""
                if txt and cfg["rx"].search(txt):
                    hits_by_rule[rname].append(rel)
        for rname, cfg in RULES.items():
            hits = hits_by_rule[rname]
            out["rules"][rname] = {"core": cfg["core"], "count": len(hits), "files": hits}
            out["total_hits"] += len(hits)
    else:
        for rname, cfg in RULES.items():
            hits = []
            for p in sorted(files):
                rel = str(p.relative_to(ROOT))
                if rel in cfg["allow"] or p.name in cfg["allow"]:
                    continue
                try:
                    txt = p.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                if cfg["rx"].search(txt):
                    hits.append(rel)
            out["rules"][rname] = {"core": cfg["core"], "count": len(hits), "files": hits}
            out["total_hits"] += len(hits)

    dash_rules = _scan_dashboard()
    for rname, info in dash_rules.items():
        out["rules"][rname] = info
        out["total_hits"] += info["count"]

    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def _scope_files() -> list:
    """이번 티켓 변경 파일 범위(--files · QUALITY_TICKET_FILES · GATE_SCOPE_FILES) — policy_gate 와 같은 규칙."""
    raw = [os.environ.get("QUALITY_TICKET_FILES", ""), os.environ.get("GATE_SCOPE_FILES", "")]
    for i, a in enumerate(sys.argv):
        if a in ("--files", "--ticket-files") and i + 1 < len(sys.argv):
            raw.append(sys.argv[i + 1])
        elif a.startswith("--files=") or a.startswith("--ticket-files="):
            raw.append(a.split("=", 1)[1])
    out = []
    for r in raw:
        for x in re.split(r"[,\s]+", str(r or "")):
            x = x.strip().strip("`'\"")
            if x and x not in out:
                out.append(x)
    return out


def _in_scope(item: str, scope) -> bool:
    """위반 항목(스크립트 상대경로 또는 대시보드 파일명)이 이번 티켓 범위 안인지 — policy_gate.file_in_scope 와 동일."""
    if not scope:
        return True
    p = str(item or "").replace("\\", "/").strip().strip("`'\"").lstrip("./")
    if not p:
        return False
    base = p.rsplit("/", 1)[-1]
    for s in scope:
        s2 = str(s or "").replace("\\", "/").strip().strip("`'\"").lstrip("./")
        if not s2:
            continue
        if base == s2.rsplit("/", 1)[-1]:
            return True
        if "/" in s2 and (p == s2 or p.endswith("/" + s2) or s2.endswith("/" + p)):
            return True
    return False


def ratchet(res: dict) -> int:
    cur = {k: set(v["files"]) for k, v in res["rules"].items()}
    if not BASELINE.exists():
        base_data = {k: sorted(v) for k, v in cur.items()}
        BASELINE.write_text(json.dumps(base_data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"RATCHET_BASELINE_INIT total={res['total_hits']}")
        return 0
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    new_violations = {}
    shrunk = {}
    for k, files in cur.items():
        if k not in base:
            shrunk[k] = sorted(files)
            continue
        bset = set(base.get(k, []))
        added = sorted(files - bset)
        if added:
            new_violations[k] = added
        shrunk[k] = sorted(files & bset)
    if new_violations:
        # 261227 L9 스코프 격리(touched-files-only): 이번 티켓이 만진 파일(--files/QUALITY_TICKET_FILES) 안의
        #   신규 위반만 HARD FAIL. 범위 밖 신규(무관 파일·타 팀 orphan)는 WARN 만 남기고 done 을 막지 않는다.
        #   스코프가 비어 있는 전역 검사(files 빈 티켓 포함)도 같은 원칙 — 만진 파일이 없으니 전역 차단 금지(WARN).
        #   범위 밖/전역 신규는 기준선에 넣지 않는다(그 파일을 만진 티켓이 닫을 때 잡히게).
        #   롤백: COMPOUND_BYPASS_SCOPE_V1=0 이면 예전처럼 전부 실패.
        if os.environ.get("COMPOUND_BYPASS_SCOPE_V1", "1") != "0":
            scope = _scope_files()
            in_scope, out_scope = {}, {}
            for k, added in new_violations.items():
                ins = [x for x in added if _in_scope(x, scope)] if scope else []
                outs = [x for x in added if x not in ins]
                if ins:
                    in_scope[k] = ins
                if outs:
                    out_scope[k] = outs
            if out_scope:
                print("RATCHET_WARN_OUT_OF_SCOPE:", json.dumps(out_scope, ensure_ascii=False))
            if in_scope:
                print("RATCHET_FAIL_NEW_BYPASS:", json.dumps(in_scope, ensure_ascii=False))
                return 1
            BASELINE.write_text(json.dumps(shrunk, ensure_ascii=False, indent=2), encoding="utf-8")
            print((f"RATCHET_PASS_SCOPE_ISOLATED total={res['total_hits']} "
                   f"out_of_scope={sum(len(v) for v in out_scope.values())}") if scope else
                  (f"RATCHET_PASS_NO_SCOPE total={res['total_hits']} "
                   f"out_of_scope={sum(len(v) for v in out_scope.values())}"))
            return 0
        print("RATCHET_FAIL_NEW_BYPASS:", json.dumps(new_violations, ensure_ascii=False))
        return 1
    BASELINE.write_text(json.dumps(shrunk, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"RATCHET_PASS total={res['total_hits']}")
    return 0


if __name__ == "__main__":
    res = scan()
    if "--ratchet" in sys.argv:
        sys.exit(ratchet(res))
    print(json.dumps({
        "scanned_files": res["scanned_files"],
        "total_hits": res["total_hits"],
        "counts": {k: v["count"] for k, v in res["rules"].items()},
    }, ensure_ascii=False))
