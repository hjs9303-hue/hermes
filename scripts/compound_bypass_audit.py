#!/usr/bin/env python3
"""compound_bypass_audit.py — 0토큰 코어 우회 + 대시보드 고립·정체 전수 감지기 + 래칫 (261227)."""
from __future__ import annotations

import hashlib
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
            # 261228 SLOT3: 함수이름 호출은 식별자 경계를 본다 — `def test_cancel_order(self)` 같은
            #   unittest 메서드(test_ 접두)까지 주문 API 호출로 오탐하던 것을 막는다(실측: codepack_modules/
            #   keyring_contracts_v1/DEPENDENCY_CONTRACT_V1/test_contract.py). broker.create_order( 처럼
            #   점(.) 뒤 메서드 호출은 종전대로 잡는다. 롤백(1초): COMPOUND_BYPASS_ORDER_RX_V1=0 → 예전 정규식.
            + (r"|(?<![A-Za-z0-9_])(?:create_order|create_market_order|create_limit_order|create_stop_order"
               r"|place_order|submit_order|cancel_order|modify_order)\("
               if os.getenv("COMPOUND_BYPASS_ORDER_RX_V1", "1").strip() != "0" else
               r"|create_order\(|create_market_order\(|create_limit_order\(|create_stop_order\("
               r"|place_order\(|submit_order\(|cancel_order\(|modify_order\(")
        ),
        # app_builder.py 는 금지 함수 이름을 검사하는 가드 자신(문자열 "place_order(1)")이라 허용.
        "allow": {"compound_bypass_audit.py", "app_builder.py"},
    },
}


def _dash_extra_referrers() -> list:
    """261228 정적경계 매니페스트 오탐 수리: 대시보드 JSON 을 실제로 읽는 443 브리지(pickle_bridge.py)와
    dashboard/server.py 도 참조 원문으로 본다(static_boundary_manifest.json 이 orphan 으로 잡히던 것).
    롤백(1초): COMPOUND_BYPASS_MANIFEST_REF_V1=0 → 예전처럼 html/js/routes/work_core 만 본다."""
    if os.getenv("COMPOUND_BYPASS_MANIFEST_REF_V1", "1").strip() == "0":
        return []
    out = []
    for _p in (DASH / "server.py", HOME / "pickle_bridge.py"):
        try:
            if _p.is_file():
                out.append(_p)
        except Exception:
            pass
    return out


def _pkg_rel_ok() -> bool:
    """261228 top_level_relative_import 오탐 수리: __init__.py 가 있는 패키지 폴더의 모듈은
    `from .x import y` 가 정상 문법이다(패키지로 import 되는 모듈 — build_hub_board.py 의 hub_board_modules 등).
    스크립트를 __main__ 으로 실행할 때만 깨지는 top-level 상대 import 만 위반으로 잡는다.
    롤백(1초): COMPOUND_BYPASS_PKG_REL_V1=0 → 예전처럼 패키지 모듈도 위반으로 센다."""
    return os.getenv("COMPOUND_BYPASS_PKG_REL_V1", "1").strip() != "0"


def _is_pkg_module(p: pathlib.Path) -> bool:
    try:
        return (p.parent / "__init__.py").is_file()
    except Exception:
        return False


def _dash_app_files() -> list:
    """261229 SLOT4: index.html 을 가진 하위 앱 폴더(home-v2/ 등)의 *.js·*.html.
    home-v2/home-v2.js 가 homev2_shift_brief.json·homev2_ops_summary.json 을 fetch 한다.
    롤백(1초): COMPOUND_BYPASS_APPDIR_V1=0 → 빈 목록(예전처럼 루트만).
    """
    if os.getenv("COMPOUND_BYPASS_APPDIR_V1", "1").strip() == "0":
        return []
    out = []
    try:
        for sub in sorted(DASH.iterdir()):
            if not sub.is_dir() or sub.name.startswith((".", "_")):
                continue
            if not (sub / "index.html").is_file():
                continue
            out += [p for p in sorted(sub.glob("*.js")) if ".bak" not in p.name and p.is_file()]
            out += [p for p in sorted(sub.glob("*.html")) if ".bak" not in p.name and p.is_file()]
    except Exception:
        pass
    return out


def _scan_dashboard() -> dict:
    if not DASH.exists():
        return {}
    now = time.time()
    jsons = sorted(DASH.glob("*.json"))
    htmls = sorted(DASH.glob("*.html"))
    html_js = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in htmls + list(DASH.glob("*.js")) + list((DASH / "static/shared").glob("*.js")) + list((DASH / "routes").glob("*.py")) + _dash_app_files() + ([ROOT / "work_core.py"] if (ROOT / "work_core.py").is_file() else []) + _dash_extra_referrers()
    )
    home_blob = ""
    for hn in ("home3.html", "index.html", "collab.html"):
        hp = DASH / hn
        if hp.exists():
            home_blob += hp.read_text(encoding="utf-8", errors="ignore")
    # 261229 SLOT4: 서버 라우트가 직접 서빙하는 html(예: reading.html ← server.py /reading 리다이렉트)은
    #   홈에서 링크하지 않아도 고아가 아니다. 롤백(1초): COMPOUND_BYPASS_SERVED_HTML_V1=0
    if os.getenv("COMPOUND_BYPASS_SERVED_HTML_V1", "1").strip() != "0":
        for _rp in _dash_extra_referrers():
            try:
                home_blob += _rp.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                pass

    stale = [j.name for j in jsons if now - j.stat().st_mtime > 7 * 86400]
    orphan_j = [j.name for j in jsons if j.name not in html_js]
    # 261231 L6-SET2: 고아 JSON 이(stale)에도 이중 집계돼 new_hits 가 부풀려지는 것 방지(기본 OFF).
    #   롤백(1초): COMPOUND_BYPASS_STALE_DEDUP_V1=0 → 예전처럼 이중 집계.
    if os.getenv("COMPOUND_BYPASS_STALE_DEDUP_V1", "0").strip().lower() in ("1", "true", "on", "yes"):
        _orphan_set = set(orphan_j)
        stale = [x for x in stale if x not in _orphan_set]
    orphan_h = [h.name for h in htmls if h.name not in home_blob and h.name not in ("home3.html", "index.html")]
    return {
        "stale_dashboard_json": {"core": "dashboard/refresh", "count": len(stale), "files": stale},
        "orphan_dashboard_json": {"core": "dashboard/wire", "count": len(orphan_j), "files": orphan_j},
        "orphan_dashboard_html": {"core": "home3.html", "count": len(orphan_h), "files": orphan_h},
    }


# 261228 구조개선-19: codepack_modules/ 는 REVIEW_ONLY 보관소(자동 적용·import 0, README_적용메모_261228.md)라
#   라이브 스크립트 L9 감지 스코프에서 분리한다 — 보관된 계약·테스트의 주문 API 패턴(test_cancel_order 등) 오탐 방지.
#   롤백(1초): COMPOUND_BYPASS_CODEPACK_ARCHIVE_V1=0 → 예전처럼 감지 대상에 포함.
_SKIP_DIRS = ("backup", "backups", "_archive", "archive_unused", "__pycache__", "bak")


def _codepack_archive_scope_v1() -> bool:
    return os.environ.get("COMPOUND_BYPASS_CODEPACK_ARCHIVE_V1", "1").strip() != "0"


def _skip_tests_scope_v1() -> bool:
    """261231 261231-277: tests/ 디렉터리(합성 테스트 픽스처)는 라이브 L9 우회 감지 스코프에서 분리.
    롤백(1초): COMPOUND_BYPASS_SKIP_TESTS_V1=0 → 예전처럼 포함."""
    return os.environ.get("COMPOUND_BYPASS_SKIP_TESTS_V1", "1").strip() != "0"


def _scan_skip_parts() -> tuple:
    extra = ()
    if _codepack_archive_scope_v1():
        extra += ("codepack_modules",)
    if _skip_tests_scope_v1():
        extra += ("tests",)
    return _SKIP_DIRS + extra


def scan() -> dict:
    _skip = _scan_skip_parts()

    def _is_draft_scope(pth):
        # 261229 HERMES355: 라이브가 아닌 초안 사본(split_drafts_*/, *.draft.py)은 L9 우회 스코프에서 분리.
        #   롤백(1초): COMPOUND_BYPASS_DRAFTS_SCOPE_V1=0 → 예전처럼 포함
        return os.environ.get("COMPOUND_BYPASS_DRAFTS_SCOPE_V1", "1").strip() != "0" and (
            any(str(x).startswith("split_drafts_") for x in pth.parts) or pth.name.endswith(".draft.py"))

    files = [
        p for p in ROOT.rglob("*.py")
        if not any(x in p.parts for x in _skip) and not _is_draft_scope(p)
    ]
    out = {"ts": int(time.time()), "scanned_files": len(files), "total_hits": 0, "rules": {}}
    # 261227 COMPOUND_BYPASS_SCAN_ONCE_V1: 파일마다 7개 규칙을 돌려 읽던 것을 파일 1회 읽기로 바꾼다.
    #   판정 규칙·allow 목록·출력 모양은 그대로. 롤백: COMPOUND_BYPASS_SCAN_ONCE_V1=0 → 예전 규칙별 재읽기.
    _once = os.environ.get("COMPOUND_BYPASS_SCAN_ONCE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    #
    # 261228 CBA_INC_CACHE_V1(=0 롤백): 공유 증분 캐시(scan_memo) — 파일 (mtime_ns, size) 서명이 그대로면
    #   지난번에 뽑아 둔 '규칙별 매치 목록'을 그대로 재사용한다(1,234파일 재읽기·정규식 반복 제거).
    #   캐시 값은 allow 필터 전 '원시 매치'라 allow 목록·패키지 규칙이 바뀌어도 사용 시점 필터로 그대로 동작한다.
    #   규칙 정규식이 바뀌면 _kind(규칙 서명)가 달라져 옛 항목을 보지 않는다.
    _inc = os.environ.get("CBA_INC_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    _sm = None
    _memo = None
    _kind = "cba"
    if _inc:
        try:
            from zr_modules import scan_memo as _sm
            if _sm.enabled():
                _memo = _sm.light()
                _rules_sig = hashlib.sha1(json.dumps(
                    {k: [v["rx"].pattern, sorted(v.get("allow") or [])] for k, v in RULES.items()},
                    ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:10]
                _kind = "cba_" + _rules_sig
        except Exception:
            _sm = None
            _memo = None
    if _once:
        hits_by_rule = {rname: [] for rname in RULES}
        for p in sorted(files):
            rel = str(p.relative_to(ROOT))
            matched = None
            _sig = None
            if _memo is not None:
                _sig = _sm.file_sig(p)
                _hit = _memo.get(_kind + "|" + str(p), _sig)
                if _hit is not _sm.MISS:
                    matched = _hit
            if matched is None:
                txt = ""
                try:
                    txt = p.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    txt = ""
                matched = [rname for rname, cfg in RULES.items() if txt and cfg["rx"].search(txt)]
                if _memo is not None:
                    _memo.put(_kind + "|" + str(p), _sig, matched)
            for rname in matched:
                cfg = RULES.get(rname)
                if cfg is None:
                    continue
                if rel in cfg["allow"] or p.name in cfg["allow"]:
                    continue
                if rname == "top_level_relative_import" and _pkg_rel_ok() and _is_pkg_module(p):
                    continue
                hits_by_rule[rname].append(rel)
        if _memo is not None:
            _memo.save()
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
                if rname == "top_level_relative_import" and _pkg_rel_ok() and _is_pkg_module(p):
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


def _proven_disjoint_orphan_json(item: str, scope: list) -> bool:
    """Conservative E2: only unrelated, explicit root dashboard data files.

    The existing scanner's referrers are HTML/JS/routes/scripts, not root JSON
    siblings. Ambiguous scope, executable/shared files, symlinks and absent
    files cannot prove isolation. The official caller must supply the actual
    complete touched-file scope; mere ticket target metadata is not evidence.
    """
    if not scope or not isinstance(item, str) or "/" in item or "\\" in item:
        return False
    try:
        dash = DASH.resolve(strict=True)
        def root_json(raw):
            p = pathlib.Path(raw)
            if not p.is_absolute() or ".." in p.parts:
                return None
            resolved = p.resolve(strict=True)
            if (resolved != p or resolved.parent != dash or
                    resolved.suffix != ".json" or not resolved.is_file()):
                return None
            return resolved

        orphan = root_json(str(dash / item))
        changed = [root_json(raw) for raw in scope]
        return bool(orphan is not None and all(x is not None for x in changed)
                    and orphan not in changed)
    except (OSError, RuntimeError, ValueError, TypeError):
        return False


def ratchet(res: dict, *, verified_touched_files=None) -> int:
    # E2: CLI/env/argv is declared scope, not actual complete touched proof.
    # verified_touched_files may only be provided by the official caller after
    # binding its complete set to this ticket/lease generation and attempt.
    # Current CLI has no such proof source and cannot isolate under E2.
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
                # E2 opt-in replaces broad scope filtering, not the L9 gate.
                # Unknown scope and real bypass rules remain globally hard.
                if os.environ.get("POLICY_TOUCHED_ONLY_V1", "0").strip() == "1":
                    proven = (isinstance(verified_touched_files, (list, tuple))
                              and all(isinstance(x, str) and x for x in verified_touched_files)
                              and bool(scope) and set(scope) == set(verified_touched_files))
                    outs = [x for x in added
                            if k == "orphan_dashboard_json" and proven
                            and _proven_disjoint_orphan_json(x, verified_touched_files)]
                    ins = [x for x in added if x not in outs]
                else:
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
