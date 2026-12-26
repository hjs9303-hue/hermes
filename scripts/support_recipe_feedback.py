#!/usr/bin/env python3
"""support_recipe_feedback.py — SUPPORT_RECIPES_100 0토큰 피드백 집계기 (읽기 전용)

읽는 파일
  - 레시피 정본: ~/.hermes/skills/core-queue-ops/references/support_recipes_100.json
  - 통계 원장 : ~/.hermes/state/support_recipe_stats.json

3줄 리포트 (LLM·네트워크 0회)
  1) 승급 후보(실패율 20%+, 호출 5회+): fast→bulk→smart 상위 등급 승급 후보
  2) 정리 후보(30일 호출 0회): 관측 30일이 지난 뒤에만 판정
  3) 신규 레시피 후보(unmatched 3회+)

롤백: SUPPORT_RECIPES_100_V1=0 → 즉시 비활성(rc=0, 아무 것도 하지 않음)

사용:
  python3 support_recipe_feedback.py            # 3줄 리포트, rc=0
  python3 support_recipe_feedback.py --json     # 구조화 출력
  python3 support_recipe_feedback.py --selftest # 합성 데이터 자체 시험
"""
import argparse
import datetime as dt
import json
import os
import sys
import tempfile
from collections import Counter

RECIPES_DEFAULT = os.path.expanduser(
    "~/.hermes/skills/core-queue-ops/references/support_recipes_100.json"
)
STATS_DEFAULT = os.path.expanduser("~/.hermes/state/support_recipe_stats.json")

FAIL_RATE = 0.20
MIN_CALLS = 5
STALE_DAYS = 30
UNMATCHED_MIN = 3
NEXT_TIER = {"fast": "bulk", "bulk": "smart", "smart": "사람검토"}
TOP_N = 10


def parse_ts(v):
    if not v:
        return None
    try:
        s = str(v).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d
    except Exception:
        return None


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def _catalog(recipes_doc):
    if isinstance(recipes_doc, dict):
        items = recipes_doc.get("recipes", [])
        meta = recipes_doc.get("meta", {}) or {}
    elif isinstance(recipes_doc, list):
        items = recipes_doc
        meta = {}
    else:
        items, meta = [], {}
    cat = {}
    for r in items:
        if not isinstance(r, dict):
            continue
        key = r.get("stats_key") or r.get("recipe_id")
        if key:
            cat[key] = r
    return cat, meta


def evaluate(recipes_doc, stats, now, min_calls=MIN_CALLS, fail_rate=FAIL_RATE,
             stale_days=STALE_DAYS, unmatched_min=UNMATCHED_MIN):
    """집계 본체. 순수 함수(파일·네트워크 없음)."""
    catalog, meta = _catalog(recipes_doc)
    stats = stats if isinstance(stats, dict) else {}
    srec = stats.get("recipes") if isinstance(stats.get("recipes"), dict) else {}

    promote = []
    cleanup = []

    for key in sorted(catalog):
        r = catalog[key]
        st = srec.get(key) if isinstance(srec.get(key), dict) else {}
        calls = int(st.get("calls", 0) or 0)
        fail = int(st.get("fail", 0) or 0)
        if calls >= min_calls and calls > 0 and (fail / calls) >= fail_rate:
            tier = str(r.get("tier", "") or "")
            promote.append({
                "stats_key": key,
                "tier": tier,
                "next_tier": NEXT_TIER.get(tier, "사람검토"),
                "calls": calls,
                "fail": fail,
                "rate": round(fail / calls, 4),
                "title": r.get("title_ko", ""),
            })

    created = parse_ts(stats.get("created_at")) or parse_ts(meta.get("created_at"))
    observed_days = (now - created).days if created else 0
    if created is not None and observed_days >= stale_days:
        cutoff = now - dt.timedelta(days=stale_days)
        for key in sorted(catalog):
            r = catalog[key]
            st = srec.get(key) if isinstance(srec.get(key), dict) else {}
            last = parse_ts(st.get("last_called_at"))
            if last is None or last < cutoff:
                cleanup.append({
                    "stats_key": key,
                    "tier": r.get("tier", ""),
                    "calls": int(st.get("calls", 0) or 0),
                    "last_called_at": st.get("last_called_at"),
                    "title": r.get("title_ko", ""),
                })

    new_recipe = []
    raw_unm = stats.get("unmatched")
    if isinstance(raw_unm, dict):
        items = [{"label": k, **({"count": v} if not isinstance(v, dict) else v)}
                 for k, v in raw_unm.items()]
    elif isinstance(raw_unm, list):
        items = raw_unm
    else:
        items = []
    for it in items:
        if not isinstance(it, dict):
            continue
        cnt = int(it.get("count", 0) or 0)
        if cnt >= unmatched_min:
            new_recipe.append({
                "label": str(it.get("label", it.get("key", "")) or ""),
                "count": cnt,
                "last_seen": it.get("last_seen"),
            })
    new_recipe.sort(key=lambda x: (-x["count"], x["label"]))

    totals = Counter()
    reason_totals = Counter()
    for st in srec.values():
        if isinstance(st, dict):
            totals["calls"] += int(st.get("calls", 0) or 0)
            totals["fail"] += int(st.get("fail", 0) or 0)
            totals["need_human"] += int(st.get("need_human", 0) or 0)
            totals["precheck"] += int(st.get("precheck", 0) or 0)
            totals["unmatched"] += int(st.get("unmatched", 0) or 0)
            per_reasons = st.get("reason_codes")
            if isinstance(per_reasons, dict):
                for code, cnt in per_reasons.items():
                    try:
                        reason_totals[str(code)] += int(cnt or 0)
                    except (TypeError, ValueError):
                        continue
    top_reasons = stats.get("reason_codes")
    if isinstance(top_reasons, dict) and top_reasons:
        reason_totals = Counter()
        for code, cnt in top_reasons.items():
            try:
                reason_totals[str(code)] += int(cnt or 0)
            except (TypeError, ValueError):
                continue
    need_human_reasons = {
        k: v for k, v in sorted(reason_totals.items(), key=lambda kv: (-kv[1], kv[0]))
    }

    return {
        "now": now.isoformat(),
        "recipe_count": len(catalog),
        "observed_days": observed_days,
        "observation_ready": bool(created is not None and observed_days >= stale_days),
        "totals": {
            "calls": totals["calls"],
            "fail": totals["fail"],
            "need_human": totals["need_human"],
            "precheck": totals["precheck"],
        },
        "need_human_reasons": need_human_reasons,
        "promote": promote,
        "cleanup": cleanup,
        "new_recipe": new_recipe,
        "thresholds": {
            "fail_rate": fail_rate, "min_calls": min_calls,
            "stale_days": stale_days, "unmatched_min": unmatched_min,
        },
    }


def _cap(items, fmt):
    parts = [fmt(x) for x in items[:TOP_N]]
    if len(items) > TOP_N:
        parts.append("외 %d건" % (len(items) - TOP_N))
    return ", ".join(parts)


def format_report(res):
    """정확히 3줄 리포트."""
    th = res["thresholds"]
    p = res["promote"]
    c = res["cleanup"]
    n = res["new_recipe"]

    l1 = "1) 승급 후보(실패율 %d%%+, 호출 %d회+): %s" % (
        int(round(th["fail_rate"] * 100)), th["min_calls"],
        _cap(p, lambda x: "%s %s→%s %d/%d(%.1f%%)" % (
            x["stats_key"], x["tier"], x["next_tier"], x["fail"], x["calls"], x["rate"] * 100),
             ) if p else "없음")

    if not res["observation_ready"]:
        l2 = "2) 정리 후보(30일 호출 0회): 없음 (관측 %d/%d일 미경과)" % (
            res["observed_days"], th["stale_days"])
    else:
        l2 = "2) 정리 후보(30일 호출 0회): %s" % (
            _cap(c, lambda x: "%s(%s, 누적 %d회)" % (x["stats_key"], x["tier"], x["calls"]))
            if c else "없음")

    l3 = "3) 신규 레시피 후보(unmatched %d회+): %s" % (
        th["unmatched_min"],
        _cap(n, lambda x: '"%s"(%d회)' % (x["label"], x["count"])) if n else "없음")
    return "\n".join([l1, l2, l3])


def _selftest():
    now = dt.datetime(2026, 12, 26, 6, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=9)))
    recipes_doc = {
        "meta": {"version": "SUPPORT_RECIPES_100_V1", "created_at": now.isoformat()},
        "recipes": [
            {"recipe_id": "R001", "stats_key": "R001", "tier": "fast", "title_ko": "a"},
            {"recipe_id": "R002", "stats_key": "R002", "tier": "bulk", "title_ko": "b"},
            {"recipe_id": "R003", "stats_key": "R003", "tier": "smart", "title_ko": "c"},
            {"recipe_id": "R004", "stats_key": "R004", "tier": "fast", "title_ko": "d"},
            {"recipe_id": "R005", "stats_key": "R005", "tier": "bulk", "title_ko": "e"},
            {"recipe_id": "R006", "stats_key": "R006", "tier": "bulk", "title_ko": "f"},
            {"recipe_id": "R007", "stats_key": "R007", "tier": "fast", "title_ko": "g"},
        ],
    }
    created_60d = (now - dt.timedelta(days=60)).isoformat()
    recent = (now - dt.timedelta(days=5)).isoformat()
    old40 = (now - dt.timedelta(days=40)).isoformat()
    stats = {
        "version": "SUPPORT_RECIPE_STATS_V1",
        "created_at": created_60d,
        "recipes": {
            "R001": {"calls": 10, "fail": 3, "last_called_at": recent},   # 30% → 승급 fast→bulk
            "R002": {"calls": 10, "fail": 1, "last_called_at": recent},   # 10% → 아님
            "R003": {"calls": 8, "fail": 4, "last_called_at": recent},    # 50% → smart→사람검토
            "R004": {"calls": 2, "fail": 1, "last_called_at": recent},    # 호출 5회 미만 → 아님
            "R005": {"calls": 0, "fail": 0, "last_called_at": None},      # 30일 0회 → 정리
            "R006": {"calls": 4, "fail": 0, "last_called_at": old40},     # 40일 전 → 정리
            "R007": {"calls": 5, "fail": 0, "last_called_at": recent},    # 최근 → 아님
        },
        "unmatched": [
            {"label": "새 요청 유형 A", "count": 4},
            {"label": "드문 유형 B", "count": 1},
        ],
    }
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + msg)
        if not cond:
            ok = False

    # 1) 승급 판정
    res = evaluate(recipes_doc, stats, now)
    pkeys = [x["stats_key"] for x in res["promote"]]
    check(pkeys == ["R001", "R003"], "승급 후보 == [R001, R003] (실제 %s)" % pkeys)
    by = {x["stats_key"]: x for x in res["promote"]}
    check(by.get("R001", {}).get("next_tier") == "bulk" and by.get("R003", {}).get("next_tier") == "사람검토",
          "승급 방향 fast→bulk, smart→사람검토")
    check("R004" not in pkeys, "호출 5회 미만(R004)은 승급 제외")

    # 2) 정리 판정
    ckeys = [x["stats_key"] for x in res["cleanup"]]
    check(ckeys == ["R005", "R006"], "정리 후보 == [R005, R006] (실제 %s)" % ckeys)
    check("R007" not in ckeys, "최근 호출(R007)은 정리 제외")

    # 3) 신규 레시피 판정
    labels = [x["label"] for x in res["new_recipe"]]
    check(labels == ["새 요청 유형 A"], "신규 후보 == ['새 요청 유형 A'] (실제 %s)" % labels)

    # 4) 3줄 리포트 형식
    rep = format_report(res)
    lines = rep.split("\n")
    check(len(lines) == 3, "리포트 정확히 3줄")
    check("R001 fast→bulk" in lines[0] and "R003 smart→사람검토" in lines[0], "1줄 승급 표기")
    check("R005" in lines[1] and "R006" in lines[1], "2줄 정리 표기")
    check('"새 요청 유형 A"(4회)' in lines[2], "3줄 신규 표기")

    # 5) 관측 30일 미경과 → 정리 후보 없음
    stats_young = dict(stats, created_at=(now - dt.timedelta(days=5)).isoformat())
    res_young = evaluate(recipes_doc, stats_young, now)
    check(res_young["cleanup"] == [] and "미경과" in format_report(res_young).split("\n")[1],
          "관측 5일 경과 시 정리 후보 없음(미경과 표시)")

    # 6) 빈 통계(실제 초기 파일 모양) → 3줄 모두 없음
    stats_empty = {"version": "SUPPORT_RECIPE_STATS_V1", "created_at": now.isoformat(),
                   "recipes": {}, "unmatched": []}
    res_empty = evaluate(recipes_doc, stats_empty, now)
    check(not res_empty["promote"] and not res_empty["cleanup"] and not res_empty["new_recipe"],
          "빈 통계 → 후보 0건")

    # 7) 파일 경로 로딩(임시 폴더) + 통계 파일 없음 허용
    with tempfile.TemporaryDirectory() as td:
        rp = os.path.join(td, "recipes.json")
        sp = os.path.join(td, "stats.json")
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(recipes_doc, f)
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(stats, f)
        rdoc = load_json(rp)
        sdoc = load_json(sp)
        res_file = evaluate(rdoc, sdoc, now)
        check([x["stats_key"] for x in res_file["promote"]] == ["R001", "R003"],
              "파일 로딩 경로 승급 판정 일치")
        res_missing = evaluate(rdoc, load_json(os.path.join(td, "no_such.json")), now)
        check(res_missing["promote"] == [] and res_missing["cleanup"] == [], "통계 파일 없음도 rc=0")

    # 8) 100건 초과 후보 상한 표기
    big_stats = {"created_at": created_60d,
                 "recipes": {"R%03d" % i: {"calls": 0, "last_called_at": None} for i in range(1, 101)},
                 "unmatched": []}
    big_recipes = {"meta": {"created_at": created_60d},
                   "recipes": [{"recipe_id": "R%03d" % i, "stats_key": "R%03d" % i, "tier": "fast",
                                "title_ko": "t"} for i in range(1, 101)]}
    rep_big = format_report(evaluate(big_recipes, big_stats, now))
    check("외 90건" in rep_big.split("\n")[1], "후보 상한 표기(상위 10건 + 외 90건)")

    # 9) 261226-2250: reason_code 집계 노출 (스키마 하위호환: 기존 키 그대로)
    stats_reason = dict(stats, reason_codes={"PRECHECK_ONLY_UNVERIFIED": 7, "MISSING_REQUIRED_ARG": 2})
    res_reason = evaluate(recipes_doc, stats_reason, now)
    check(res_reason.get("need_human_reasons", {}).get("PRECHECK_ONLY_UNVERIFIED") == 7,
          "reason_code 집계 노출")
    check("calls" in res_reason["totals"] and "need_human" in res_reason["totals"],
          "totals 스키마 하위호환")

    print("SELFTEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="SUPPORT_RECIPES_100 0토큰 피드백 집계기")
    ap.add_argument("--recipes", default=RECIPES_DEFAULT)
    ap.add_argument("--stats", default=STATS_DEFAULT)
    ap.add_argument("--now", default=None, help="ISO 시각(기본: 현재)")
    ap.add_argument("--min-calls", type=int, default=MIN_CALLS)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    if os.environ.get("SUPPORT_RECIPES_100_V1", "1") == "0":
        print("SUPPORT_RECIPES_100_V1=0 — 비활성")
        return 0

    now = parse_ts(args.now) if args.now else dt.datetime.now(dt.timezone.utc).astimezone()
    recipes_doc = load_json(args.recipes)
    if recipes_doc is None:
        print("레시피 정본 없음: %s" % args.recipes, file=sys.stderr)
        return 1
    stats = load_json(args.stats)
    if stats is None:
        stats = {"version": "SUPPORT_RECIPE_STATS_V1", "created_at": now.isoformat(),
                 "recipes": {}, "unmatched": []}

    res = evaluate(recipes_doc, stats, now, min_calls=args.min_calls)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(format_report(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
