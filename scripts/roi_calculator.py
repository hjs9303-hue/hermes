#!/usr/bin/env python3

import sys
from pathlib import Path
try:
    from scripts.validation.output_contract import emit, ok, fail, warn
except ModuleNotFoundError:
    from validation.output_contract import emit, ok, fail, warn

"""
ROI Calculator(투자효율 계산기) — 작업별 개발시간, 유지보수시간, 절약효과를 계산한다.

원칙:
  - "좋은 아이디어"보다 "효율이 높은 아이디어"를 선택한다.
  - 입력: harvest_findings.json (작업 로그)
  - 계산: (절약 시간) / (개발 + 유지보수 시간)
  - 출력: 작업별 ROI, 카테고리별 집계

사용법:
  python3 roi_calculator.py                      # 텍스트 출력
  python3 roi_calculator.py --json               # JSON 출력
  python3 roi_calculator.py --weekly-summary      # 주간 요약
"""

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERMES = Path(__file__).resolve().parent.parent
PROFILE = os.environ.get("HERMES_PROFILE", "jiwoo_hermes_bot")
HARVEST_PATH = HERMES / "profiles" / PROFILE / "runtime" / "harvest_findings.json"

# ROI = (절약시간) / (개발 + 유지보수)
# 기본 개발/유지보수 시간은 작업 카테고리별로 추정
DEV_TIME_BY_CATEGORY = {
    "브리핑": 180,      # 분 (개발 3시간)
    "요약": 120,
    "유지보수": 60,
    "정비": 90,
    "API": 30,
    "프롬프트": 20,
    "승인대기": 0,
}
MAINT_PER_WEEK_BY_CATEGORY = {
    "브리핑": 10,
    "요약": 10,
    "유지보수": 5,
    "정비": 5,
    "API": 5,
    "프롬프트": 2,
    "승인대기": 0,
}
# 성공한 작업은 매회 절약하는 시간 (자동화 전 대비)
AUTO_SAVE_MINUTES = {
    "브리핑": 15,
    "요약": 20,
    "유지보수": 3,
    "정비": 2,
    "API": 1,
    "프롬프트": 2,
    "승인대기": 0,
}
# 실패한 작업은 매회 낭비되는 시간 (수동 개입 시간)
FAIL_COST_MINUTES = {
    "환경설정": 5,
    "API": 10,
    "프롬프트": 5,
    "사용자승인대기": 5,
    "default": 3,
}


def _fail_category(reason: str) -> str:
    if not reason:
        return "default"
    r = reason.lower()
    for k in ["환경설정", "config", "env", "setting"]:
        if k in r:
            return "환경설정"
    for k in ["api", "openai", "anthropic", "llm", "모델"]:
        if k in r:
            return "API"
    for k in ["프롬프트", "prompt", "출력"]:
        if k in r:
            return "프롬프트"
    for k in ["승인", "사용자", "confirm", "approval"]:
        if k in r:
            return "사용자승인대기"
    return "default"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_findings() -> list[dict]:
    if not HARVEST_PATH.exists():
        return []
    try:
        data = json.loads(HARVEST_PATH.read_text(encoding="utf-8", errors="ignore"))
        findings = data.get("findings", [])
        if not isinstance(findings, list):
            return []
        return findings
    except Exception:
        return []


def compute_roi(items: list[dict]) -> list[dict]:
    results = []
    for item in items:
        category = item.get("category", "기타")
        dev_min = DEV_TIME_BY_CATEGORY.get(category, 60)
        maint_week = MAINT_PER_WEEK_BY_CATEGORY.get(category, 5)
        success = item.get("success", False)
        time_min = item.get("time_min", 0)

        if success:
            save_per_run = AUTO_SAVE_MINUTES.get(category, 5)
            runs_per_week = 7  # 기본 가정
            weekly_save = save_per_run * runs_per_week
            # ROI = (주간 절약) / (개발 + 주간 유지보수)
            denominator = dev_min + (maint_week * 4)  # 월간 유지보수 환산
            roi = weekly_save / denominator if denominator > 0 else 0
            item["weekly_save_min"] = weekly_save
            item["fail_reason_display"] = ""
        else:
            fail_cat = _fail_category(item.get("fail_reason", ""))
            fail_cost = FAIL_COST_MINUTES.get(fail_cat, FAIL_COST_MINUTES["default"])
            weekly_cost = fail_cost * 7
            # 실패 시 ROI는 음수 (비용만 발생)
            denominator = dev_min + (maint_week * 4)
            roi = -weekly_cost / denominator if denominator > 0 else 0
            item["weekly_save_min"] = 0
            item["fail_reason_display"] = f"{fail_cat} (-{fail_cost}분/회)"

        results.append({
            "task": item.get("task", "미제목"),
            "category": category,
            "success": success,
            "time_min": time_min,
            "dev_min": dev_min,
            "maint_week": maint_week,
            "weekly_save_min": item.get("weekly_save_min", 0),
            "roi": round(roi, 3),
            "fail_reason": item.get("fail_reason_display", ""),
        })
    results.sort(key=lambda x: x["roi"], reverse=True)
    return results


def category_summary(roi_items: list[dict]) -> dict:
    summary = defaultdict(lambda: {"count": 0, "success": 0, "fail": 0, "total_roi": 0.0})
    for item in roi_items:
        cat = item["category"]
        summary[cat]["count"] += 1
        if item["success"]:
            summary[cat]["success"] += 1
        else:
            summary[cat]["fail"] += 1
        summary[cat]["total_roi"] += item["roi"]
    result = {}
    for cat, v in summary.items():
        result[cat] = {
            "count": v["count"],
            "success_rate": round(v["success"] / v["count"], 2) if v["count"] > 0 else 0,
            "avg_roi": round(v["total_roi"] / v["count"], 3) if v["count"] > 0 else 0,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description="ROI Calculator")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--weekly-summary", action="store_true")
    args = parser.parse_args()

    findings = load_findings()
    if not findings:
        msg = "작업 로그가 없습니다. harvest_findings.json을 확인해주세요."
        if args.json:
            sys.exit(emit({"message": msg}))
        else:
            print(msg)
        sys.exit(1)

    roi_items = compute_roi(findings)
    cat_summary = category_summary(roi_items)

    total_success = sum(1 for i in roi_items if i["success"])
    total_fail = sum(1 for i in roi_items if not i["success"])
    total_time_saved = sum(i["weekly_save_min"] for i in roi_items)

    output = {
        "generated_at": _utcnow(),
        "total_tasks": len(roi_items),
        "success": total_success,
        "fail": total_fail,
        "weekly_time_saved_min": total_time_saved,
        "category_summary": cat_summary,
        "roi_rankings": roi_items,
    }

    if args.json:
        sys.exit(emit(output))
    else:
        print("ROI 계산 결과")
        print(f"  총 작업: {len(roi_items)} | 성공: {total_success} | 실패: {total_fail}")
        print(f"  주간 절약 시간: {total_time_saved}분")
        print()
        print("카테고리별 평균 ROI:")
        for cat, v in sorted(cat_summary.items(), key=lambda x: x[1]["avg_roi"], reverse=True):
            print(f"  {cat}: 성공률 {v['success_rate']*100:.0f}% | 평균 ROI {v['avg_roi']:.3f}")
        print()
        print("작업별 ROI 순위:")
        for item in roi_items:
            status = "PASS" if item["success"] else f"FAIL({item['fail_reason']})"
            print(f"  #{item['task'][:40]} | ROI={item['roi']:.3f} | {status}")
        if args.weekly_summary:
            print()
            print("주간 요약:")
            print(f"  총 절약: {total_time_saved}분/주")
            print(f"  예상 월 절약: {total_time_saved * 4}분/월 ({total_time_saved * 4 // 60}시간)")

    sys.exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
