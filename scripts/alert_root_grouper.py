#!/usr/bin/env python3
"""경보 원인 묶음 — 0토큰 경보 다발 → 근본 원인 1개·발생 횟수·대표 처방·롤백 env (261228, 50선 #48).

여러 경고 줄 목록을 넣으면 기존 zero_token_diag_matcher.py(0원 진단 매처)로 원인을 판정하고,
같은 근본 원인끼리 묶어 [근본 원인 · 발생 횟수 · 대표 처방 · 롤백 env · 영향 범위]만 남긴다.
  예) 장애 1건으로 경고 20줄 → 근본 원인 1묶음 (20줄 → 1묶음, 압축 95%).

원칙: LLM 0회 · 읽기 전용(파일 쓰기 0 · 삭제 0) · stdlib만 · 네트워크 0 · 새 데몬/타이머/DB 0.
롤백: ALERT_ROOT_GROUPER_V1=0 (즉시 비활성 — 묶지 않고 빈 groups + 안내만 반환)
      ZERO_DIAG_MATCHER_V1=0 이면 매처가 꺼진 상태 그대로 정직하게 미매칭으로 묶는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

_zdm_error = ""
try:
    import zero_token_diag_matcher as ZDM
except Exception as _e:  # pragma: no cover - 배치 사고 시에도 죽지 않게
    ZDM = None
    _zdm_error = "%s: %s" % (type(_e).__name__, _e)

ROLLBACK_ENV = "ALERT_ROOT_GROUPER_V1"
ROLLBACK_SPEC = "ALERT_ROOT_GROUPER_V1=0"
SCHEMA = "alert_root_grouper_v1"
CAUSE_UNKNOWN = "UNKNOWN"
MAX_INPUT_LINES = 2000
SAMPLE_MAX_CHARS = 220
SAMPLES_PER_GROUP = 3

_ISO_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(?:[.,]\d+)?(?:[+-]\d{2}:?\d{2}|Z)?")
_CLOCK_RE = re.compile(r"(?<!\d)(\d{2}:\d{2}:\d{2})(?!\d)")
_NORM_SUBS = (
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:[+-]\d{2}:?\d{2}|Z)?"), "<ts>"),
    (re.compile(r"(?<!\d)\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?!\d)"), "<time>"),
    (re.compile(r"\b[0-9a-fA-F]{8,}\b"), "<hex>"),
    (re.compile(r"(?<![0-9A-Za-z])\d+(?:\.\d+)?(?![0-9A-Za-z])"), "<n>"),
    (re.compile(r"\s+"), " "),
)
USAGE = """alert_root_grouper.py — 경보 원인 묶음 (0토큰 · LLM 0회 · 읽기 전용)

사용:
  python3 alert_root_grouper.py group --stdin                 # 표준입력 경고 줄 → JSON
  python3 alert_root_grouper.py group --file <로그파일>        # 파일의 경고 줄 → JSON
  python3 alert_root_grouper.py group "줄1" "줄2" ...          # 인자로 바로
  python3 alert_root_grouper.py group --stdin --text           # 사람용 요약
  python3 alert_root_grouper.py status                         # 상태 요약 JSON
  python3 alert_root_grouper.py selftest                       # 내장 시험

롤백: ALERT_ROOT_GROUPER_V1=0
출력: {schema, enabled, input_count, group_count, groups:[{rank, root_cause, matched, count,
       confidence, source, fix_hint, rollback_env, impact, samples}]}
"""


def enabled():
    """롤백 스위치. ALERT_ROOT_GROUPER_V1=0 이면 False."""
    return os.environ.get(ROLLBACK_ENV, "1").strip() != "0"


def _clean_line(line):
    return str(line).replace("\x00", " ").strip()


def normalize_message(text):
    """같은 모양의 경고 줄을 비교하기 위한 정규화(시각·hex·숫자만 지운다)."""
    s = _clean_line(text)
    for rx, rep in _NORM_SUBS:
        s = rx.sub(rep, s)
    return s.strip()


def message_signature(text):
    """정규화 메시지의 짧은 지문(미매칭 경고끼리 같은 모양인지 묶는 데만 사용)."""
    norm = normalize_message(text).lower()
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]


def _extract_times(line):
    """줄에서 ISO 타임스탬프(우선)와 HH:MM:SS 시각을 뽑는다."""
    iso = [m.group(1).replace(" ", "T") for m in _ISO_TS_RE.finditer(line)]
    if iso:
        return iso, []
    clock = [m.group(1) for m in _CLOCK_RE.finditer(line)]
    return [], clock


def _unknown_fallback(hint):
    return {
        "matched": False,
        "cause": CAUSE_UNKNOWN,
        "fix_hint": hint,
        "rollback_env": "",
        "source": "none",
        "confidence": 0.0,
    }


def _disabled_result(input_count):
    return {
        "schema": SCHEMA,
        "enabled": False,
        "rollback_env": ROLLBACK_SPEC,
        "input_count": input_count,
        "group_count": 0,
        "groups": [],
        "llm_calls": 0,
        "readonly": True,
        "note": "ALERT_ROOT_GROUPER_V1=0 롤백 상태 — 경보 묶음을 건너뜁니다.",
    }


def group_alert_lines(lines, matcher=None, state_dir=None):
    """경고 줄 목록 → 근본 원인별 묶음 dict. 파일 쓰기 0, LLM 호출 0."""
    clean = [_clean_line(l) for l in (lines or [])]
    clean = [l for l in clean if l]
    if not enabled():
        return _disabled_result(len(clean))
    truncated = 0
    if len(clean) > MAX_INPUT_LINES:
        truncated = len(clean) - MAX_INPUT_LINES
        clean = clean[:MAX_INPUT_LINES]
    if not clean:
        return {
            "schema": SCHEMA,
            "enabled": True,
            "rollback_env": ROLLBACK_SPEC,
            "matcher_enabled": bool(ZDM and ZDM.enabled()),
            "input_count": 0,
            "group_count": 0,
            "groups": [],
            "llm_calls": 0,
            "readonly": True,
            "note": "입력된 경보 줄이 없습니다.",
        }

    if matcher is None:
        if ZDM is not None:
            matcher = ZDM.DiagMatcher(state_dir=state_dir) if state_dir else ZDM.DiagMatcher()
        else:
            matcher = None
    fallback_hint = ("zero_token_diag_matcher.py 를 불러오지 못해 원인 판정 없이 모양이 같은 줄만 묶었어요(%s)."
                     % (_zdm_error or "missing"))

    groups = {}
    for line in clean:
        if matcher is not None:
            res = matcher.diagnose(line)
        else:
            res = _unknown_fallback(fallback_hint)
        matched = bool(res.get("matched"))
        if matched:
            cause = str(res.get("cause") or CAUSE_UNKNOWN)
            key = "cause:" + cause.lower()
        else:
            cause = CAUSE_UNKNOWN
            key = "unknown:" + message_signature(line)
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "root_cause": cause,
                "matched": matched,
                "count": 0,
                "signatures": set(),
                "sample_norms": set(),
                "samples": [],
                "iso": [],
                "clock": [],
                "confidence": 0.0,
                "source": "",
                "fix_hint": "",
                "rollback_env": "",
            }
        g["count"] += 1
        norm = normalize_message(line)
        g["signatures"].add(hashlib.sha1(norm.lower().encode("utf-8")).hexdigest()[:12])
        if norm not in g["sample_norms"] and len(g["samples"]) < SAMPLES_PER_GROUP:
            g["sample_norms"].add(norm)
            g["samples"].append(line[:SAMPLE_MAX_CHARS])
        iso, clock = _extract_times(line)
        g["iso"].extend(iso)
        g["clock"].extend(clock)
        conf = float(res.get("confidence") or 0.0)
        # 대표 처방은 그 묶음에서 가장 확신도 높은 줄의 판정을 쓴다.
        if not g["fix_hint"] or conf > g["confidence"]:
            g["confidence"] = conf
            g["source"] = str(res.get("source") or "")
            g["fix_hint"] = str(res.get("fix_hint") or "")
            g["rollback_env"] = str(res.get("rollback_env") or "")

    out = []
    for g in groups.values():
        if g["iso"]:
            first_seen, last_seen = min(g["iso"]), max(g["iso"])
        elif g["clock"]:
            first_seen, last_seen = min(g["clock"]), max(g["clock"])
        else:
            first_seen, last_seen = "", ""
        distinct = len(g["signatures"])
        out.append({
            "root_cause": g["root_cause"],
            "matched": g["matched"],
            "count": g["count"],
            "distinct_messages": distinct,
            "confidence": round(float(g["confidence"]), 2),
            "source": g["source"],
            "fix_hint": g["fix_hint"],
            "rollback_env": g["rollback_env"],
            "impact": {
                "occurrences": g["count"],
                "distinct_messages": distinct,
                "first_seen": first_seen,
                "last_seen": last_seen,
            },
            "samples": g["samples"],
        })
    out.sort(key=lambda x: (-x["count"], 0 if x["matched"] else 1, -x["confidence"], x["root_cause"]))
    ranked = []
    for i, g in enumerate(out, 1):
        ranked.append(dict([("rank", i)] + list(g.items())))

    result = {
        "schema": SCHEMA,
        "enabled": True,
        "rollback_env": ROLLBACK_SPEC,
        "matcher_enabled": bool(ZDM and ZDM.enabled()),
        "input_count": len(clean),
        "group_count": len(ranked),
        "unknown_line_count": sum(g["count"] for g in ranked if not g["matched"]),
        "compression": {
            "from_lines": len(clean),
            "to_groups": len(ranked),
            "reduced": len(clean) - len(ranked),
            "ratio": round(float(len(ranked)) / float(len(clean)), 3),
        },
        "groups": ranked,
        "llm_calls": 0,
        "readonly": True,
    }
    if truncated:
        result["truncated_input"] = truncated
    return result


def format_summary(result):
    """사람이 읽는 짧은 요약(핵심 결론 → 묶음별 원인·횟수·처방·롤백)."""
    if not result.get("enabled"):
        return "ALERT_ROOT_GROUPER_V1=0 롤백 상태 — 경보 묶음을 건너뜁니다. (입력 %d줄)" % result.get("input_count", 0)
    n = int(result.get("input_count") or 0)
    if n == 0:
        return "경보 0줄 — 묶을 것이 없습니다."
    gc = int(result.get("group_count") or 0)
    pct = int(round((1.0 - float(gc) / float(n)) * 100))
    lines = ["경보 %d줄 → 근본 원인 %d묶음 (압축 %d%%)" % (n, gc, pct)]
    for g in result.get("groups") or []:
        rb = (" · 롤백 %s" % g["rollback_env"]) if g.get("rollback_env") else " · 롤백 스위치 없음"
        miss = "" if g.get("matched") else " (미매칭)"
        lines.append("%d) [%d회] %s%s — 처방: %s (원인 %s%s)"
                     % (g["rank"], g["count"], g["root_cause"], miss, g["fix_hint"], g["source"], rb))
    return "\n".join(lines)


def status(state_dir=None):
    """읽기 전용 상태 요약."""
    d = {
        "schema": SCHEMA,
        "enabled": enabled(),
        "rollback_env": ROLLBACK_SPEC,
        "matcher": None,
        "llm_calls": 0,
        "readonly": True,
    }
    if ZDM is None:
        d["matcher_error"] = _zdm_error or "zero_token_diag_matcher.py missing"
    else:
        try:
            m = ZDM.DiagMatcher(state_dir=state_dir) if state_dir else ZDM.DiagMatcher()
            ms = m.status()
            d["matcher"] = {
                "schema": ms.get("schema"),
                "enabled": ms.get("enabled"),
                "pattern_count": ms.get("pattern_count"),
                "learned": ms.get("learned"),
            }
        except Exception as e:
            d["matcher_error"] = "%s: %s" % (type(e).__name__, e)
    if not d["enabled"]:
        d["note"] = "ALERT_ROOT_GROUPER_V1=0 — 경보 묶기 꺼짐"
    return d


# ────────────────────────────── selftest ──────────────────────────────

def _sample_lock_lines(n):
    out = []
    for i in range(n):
        out.append("2026-12-28T11:%02d:%02d+09:00 ERROR queue_board.py: OperationalError: database is locked (queue.db retry %d)"
                   % (20 + (i // 4), (i * 7) % 60, i + 1))
    return out


def _sample_429_lines(n):
    out = []
    for i in range(n):
        out.append("2026-12-28T11:3%d:%02d WARN llm_proxy.py job=%d HTTP 429 Too Many Requests"
                   % (i % 5, (i * 11) % 60, 100 + i))
    return out


def _sample_unknown_lines(n):
    out = []
    for i in range(n):
        out.append("2026-12-28T11:4%d:%02d weird_gadget: 색상표 %d번 줄이 이상해요" % (i % 5, (i * 13) % 60, i + 1))
    return out


def run_selftest():
    import tempfile
    passed = 0
    failed = 0

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("[PASS] " + name)
        else:
            failed += 1
            print("[FAIL] %s :: %s" % (name, str(detail)[:300]))

    old = {k: os.environ.get(k) for k in (ROLLBACK_ENV, "ZERO_DIAG_MATCHER_V1")}
    try:
        os.environ.pop(ROLLBACK_ENV, None)
        os.environ.pop("ZERO_DIAG_MATCHER_V1", None)

        check("default_enabled", enabled() is True)

        with tempfile.TemporaryDirectory() as td:
            m = ZDM.DiagMatcher(state_dir=td) if ZDM else None

            # 20줄(같은 장애) → 근본 원인 1묶음
            lock20 = _sample_lock_lines(20)
            r = group_alert_lines(lock20, matcher=m)
            g = r["groups"][0] if r.get("groups") else {}
            check("twenties_to_one_group",
                  r["input_count"] == 20 and r["group_count"] == 1 and g.get("count") == 20
                  and g.get("root_cause") == "sqlite_locked" and g.get("matched") is True, r)
            check("representative_fix_and_rollback",
                  "SQLite" in (g.get("fix_hint") or "")
                  and g.get("rollback_env") == "RESEARCH_DB_BUSY_TIMEOUT_V1=0"
                  and g.get("confidence", 0) >= 0.9, g)
            check("impact_span_and_samples",
                  g.get("distinct_messages") == 1 and g.get("impact", {}).get("first_seen")
                  and g.get("impact", {}).get("last_seen") and len(g.get("samples") or []) == 1, g)

            # 혼합 20줄 → 3묶음 (12 sqlite + 5 429 + 3 같은모양 미매칭)
            mixed = _sample_lock_lines(12) + _sample_429_lines(5) + _sample_unknown_lines(3)
            r2 = group_alert_lines(mixed, matcher=m)
            by = {x["root_cause"]: x for x in r2["groups"]}
            check("mixed_20_to_3_groups",
                  r2["input_count"] == 20 and r2["group_count"] == 3, r2.get("groups"))
            check("mixed_counts_sorted",
                  [x["count"] for x in r2["groups"]] == [12, 5, 3]
                  and r2["groups"][0]["root_cause"] == "sqlite_locked"
                  and r2["groups"][1]["root_cause"] == "http_429_rate_limit"
                  and r2["groups"][1]["rollback_env"] == "FREE_LLM_CIRCUIT_V1=0", r2["groups"])
            unk = by.get(CAUSE_UNKNOWN) or {}
            check("unknown_grouped_for_same_shape_only",
                  unk.get("matched") is False and unk.get("count") == 3
                  and unk.get("confidence") == 0 and unk.get("source") == "none"
                  and r2.get("unknown_line_count") == 3, unk)

            # 모양이 다른 미매칭 줄은 서로 합치지 않는다(정직)
            r3 = group_alert_lines(["2026-12-28 11:00:00 foo gadget alpha",
                                    "2026-12-28 11:00:01 bar thing beta",
                                    "2026-12-28 11:00:02 foo gadget alpha"], matcher=m)
            check("different_unknown_shapes_not_merged",
                  r3["group_count"] == 2 and [x["count"] for x in r3["groups"]] == [2, 1]
                  and all(not x["matched"] for x in r3["groups"]), r3["groups"])

            # 빈 입력
            r4 = group_alert_lines([], matcher=m)
            check("empty_input", r4["input_count"] == 0 and r4["group_count"] == 0 and r4["groups"] == [], r4)

            # 롤백 ALERT_ROOT_GROUPER_V1=0
            os.environ[ROLLBACK_ENV] = "0"
            off = enabled()
            r5 = group_alert_lines(lock20, matcher=m)
            os.environ.pop(ROLLBACK_ENV, None)
            check("rollback_disabled",
                  off is False and r5["enabled"] is False and r5["group_count"] == 0
                  and r5["groups"] == [] and "ALERT_ROOT_GROUPER_V1=0" in (r5.get("note") or ""), r5)
            r6 = group_alert_lines(lock20, matcher=m)
            check("rollback_reenable_works",
                  r6["enabled"] is True and r6["group_count"] == 1
                  and r6["groups"][0]["root_cause"] == "sqlite_locked", r6["groups"])

            # 매처 롤백(ZERO_DIAG_MATCHER_V1=0)은 정직하게 미매칭으로 남긴다
            os.environ["ZERO_DIAG_MATCHER_V1"] = "0"
            r7 = group_alert_lines(_sample_lock_lines(5), matcher=m)
            os.environ.pop("ZERO_DIAG_MATCHER_V1", None)
            g7 = r7["groups"][0] if r7["groups"] else {}
            check("matcher_rollback_honest_unknown",
                  r7["matcher_enabled"] is False and r7["group_count"] == 1
                  and g7.get("matched") is False and g7.get("root_cause") == CAUSE_UNKNOWN
                  and "ZERO_DIAG_MATCHER_V1=0" in (g7.get("fix_hint") or ""), g7)
            r8 = group_alert_lines(_sample_lock_lines(5), matcher=m)
            check("matcher_rollback_reenable",
                  r8["group_count"] == 1 and r8["groups"][0]["root_cause"] == "sqlite_locked", r8["groups"])

            # 사람용 요약
            s = format_summary(r2)
            check("summary_text",
                  "경보 20줄" in s and "근본 원인 3묶음" in s and "sqlite_locked" in s
                  and "RESEARCH_DB_BUSY_TIMEOUT_V1=0" in s, s)

            # 속도(콜드 1회 + 웜) — 무겁지 않다
            t0 = time.time()
            m2 = ZDM.DiagMatcher(state_dir=td) if ZDM else None
            group_alert_lines(mixed, matcher=m2)
            cold_ms = (time.time() - t0) * 1000.0
            t1 = time.time()
            for _ in range(20):
                group_alert_lines(mixed, matcher=m2)
            avg_ms = (time.time() - t1) * 1000.0 / 20.0
            check("speed_under_500ms", cold_ms < 500 and avg_ms < 100, (cold_ms, avg_ms))

            st = status(state_dir=td)
            check("status_fields",
                  st["schema"] == SCHEMA and st["enabled"] is True
                  and st["rollback_env"] == ROLLBACK_SPEC and st["readonly"] is True
                  and st["matcher"] is not None and st["matcher"]["pattern_count"] >= 15, st)
            check("llm_zero_readonly",
                  r2.get("llm_calls") == 0 and r2.get("readonly") is True, r2.get("llm_calls"))

        print("\nSELFTEST_SUMMARY: pass=%d fail=%d rc=%d" % (passed, failed, 0 if failed == 0 else 1))
        return 0 if failed == 0 else 1
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        sys.stdout.write(USAGE)
        return 0
    cmd = args[0]
    rest = args[1:]

    if cmd == "selftest" or cmd == "--selftest":
        return run_selftest()
    if cmd == "status":
        sd = ""
        if "--state-dir" in rest:
            i = rest.index("--state-dir")
            sd = rest[i + 1] if i + 1 < len(rest) else ""
        print(json.dumps(status(state_dir=sd or None), ensure_ascii=False))
        return 0

    # group (명령을 생략하고 줄만 넘긴 경우도 group 으로)
    if cmd == "group":
        gargs = rest
    else:
        gargs = args
    ap = argparse.ArgumentParser(prog="alert_root_grouper.py group")
    ap.add_argument("lines", nargs="*")
    ap.add_argument("--stdin", action="store_true")
    ap.add_argument("--file", type=str, default="")
    ap.add_argument("--state-dir", type=str, default="")
    ap.add_argument("--text", action="store_true", help="JSON 대신 사람용 요약")
    ns = ap.parse_args(gargs)

    lines = list(ns.lines or [])
    if ns.file:
        try:
            with open(ns.file, "r", encoding="utf-8", errors="replace") as fh:
                lines.extend(fh.read().splitlines())
        except OSError as e:
            sys.stderr.write("파일을 읽지 못했습니다: %s (%s)\n" % (ns.file, e))
            return 2
    if ns.stdin or (not lines and not sys.stdin.isatty()):
        lines.extend(sys.stdin.read().splitlines())

    matcher = None
    if ZDM is not None:
        matcher = ZDM.DiagMatcher(state_dir=ns.state_dir) if ns.state_dir else ZDM.DiagMatcher()
    result = group_alert_lines(lines, matcher=matcher)
    if ns.text:
        print(format_summary(result))
    else:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
