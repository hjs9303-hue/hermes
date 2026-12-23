#!/usr/bin/env python3

import sys
from pathlib import Path
try:
    from scripts.validation.output_contract import emit, ok, fail, warn
except ModuleNotFoundError:
    from validation.output_contract import emit, ok, fail, warn

"""
Priority Recommender(우선순위 추천기) — 오늘 가장 가치 있는 작업, 가장 위험한 문제, 가장 빨리 해결 가능한 문제를 제안한다.

원칙:
  - AI가 스스로 우선순위를 제안한다.
  - 3축 스코어링: 영향도 / 위험도 / 소요시간
  - 입력: task_queue, OBSERVATION_BACKLOG, 백로그 디렉터리
  - 출력: 추천 리스트 (이유 + 예상 시간 + 효과 포함)

사용법:
  python3 priority_recommender.py          # 텍스트 출력
  python3 priority_recommender.py --json   # JSON 출력
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERMES = Path(__file__).resolve().parent.parent
PROFILE = os.environ.get("HERMES_PROFILE", "jiwoo_hermes_bot")

# 입력 소스
SOURCES = [
    HERMES / "profiles" / PROFILE / "OBSERVATION_BACKLOG.md",
    HERMES / "profiles" / PROFILE / "governance" / "knowledge" / "BACKLOG(백로그)",
    HERMES / "backlogs",
    HERMES / "profiles" / PROFILE / "governance" / "knowledge" / "tasks",
]

# PREFIX 별 영향도 가중치
PREFIX_WEIGHT = {
    "P0": 10,
    "P1": 8,
    "P2": 5,
    "P3": 2,
}


def _parse_md_backlog(file_path: Path) -> list[dict]:
    """마크다운 백로그 파일에서 항목 추출."""
    items = []
    if not file_path.exists():
        return items
    text = file_path.read_text(encoding="utf-8", errors="ignore")
    # 형식: - [P2] 항목 제목 / 설명
    pattern = re.compile(r"^[ \t]*[-*][ \t]*\[(P\d)\][ \t]*(.+?)(?:\n|$)", re.MULTILINE)
    for m in pattern.finditer(text):
        priority = m.group(1)
        title = m.group(2).strip()
        if not title:
            continue
        items.append({
            "id": f"{file_path.stem}-{len(items)+1}",
            "title": title,
            "priority": priority,
            "source": str(file_path),
            "impact_score": PREFIX_WEIGHT.get(priority, 1),
            "risk_score": 0,
            "time_score": 0,
            "reason": f"백로그 [{priority}] 항목",
        })
    return items


def _parse_json_task(file_path: Path) -> list[dict]:
    """JSON 태스크 파일에서 항목 추출."""
    items = []
    if not file_path.exists() or not file_path.suffix == ".json":
        return items
    try:
        data = json.loads(file_path.read_text(encoding="utf-8", errors="ignore"))
        if isinstance(data, dict):
            items.append({
                "id": data.get("id", file_path.stem),
                "title": data.get("title", file_path.stem),
                "priority": data.get("priority", "P2"),
                "source": str(file_path),
                "impact_score": PREFIX_WEIGHT.get(data.get("priority", "P2"), 1),
                "risk_score": 0,
                "time_score": 0,
                "reason": data.get("benefit", "태스크 레코드"),
            })
        elif isinstance(data, list):
            for i, entry in enumerate(data):
                if not isinstance(entry, dict):
                    continue
                items.append({
                    "id": entry.get("id", f"{file_path.stem}-{i+1}"),
                    "title": entry.get("title", file_path.stem),
                    "priority": entry.get("priority", "P2"),
                    "source": str(file_path),
                    "impact_score": PREFIX_WEIGHT.get(entry.get("priority", "P2"), 1),
                    "risk_score": 0,
                    "time_score": 0,
                    "reason": entry.get("benefit", "태스크 레코드"),
                })
    except Exception:
        import traceback; traceback.print_exc()
    return items


def _estimate_time_from_title(title: str) -> int:
    """제목에서 예상 소요시간(분) 추정 (간이 휴리스틱)."""
    t = title.lower()
    if any(k in t for k in ["3분", "quick", "fast", "간단", "simple"]):
        return 3
    if any(k in t for k in ["10분", "10min", "정리", "cleanup"]):
        return 10
    if any(k in t for k in ["30분", "30min", "분석", "analyze"]):
        return 30
    if any(k in t for k in ["1시간", "1h", "hour", "설계", "design"]):
        return 60
    return 20  # 기본값


def _estimate_risk_from_source(source: str, title: str) -> int:
    """소스와 제목으로 위험도 추정 (1~10)."""
    t = title.lower()
    s = source.lower()
    if any(k in t for k in ["critical", "긴급", "fail", "오류", "에러", "장애", "outage", "down"]):
        return 10
    if any(k in t for k in ["db", "state.db", "데이터", "database", "corruption"]):
        return 7
    if any(k in t for k in ["security", "보안", "침해", "유출"]):
        return 9
    if any(k in s for k in ["task_queue", "backlog", "observation"]):
        return 5
    if any(k in t for k in ["개선", "optimize", "정리", "cleanup"]):
        return 3
    return 2  # 기본값


def collect_items() -> list[dict]:
    """모든 소스에서 항목 수집."""
    items = []
    seen_ids = set()
    for source_dir in SOURCES:
        if not source_dir.exists():
            continue
        if source_dir.is_file():
            # 단일 파일
            for parser in [_parse_md_backlog, _parse_json_task]:
                for item in parser(source_dir):
                    if item["id"] not in seen_ids:
                        seen_ids.add(item["id"])
                        items.append(item)
            continue
        for f in sorted(source_dir.rglob("*")):
            if not f.is_file():
                continue
            if f.suffix == ".md":
                for item in _parse_md_backlog(f):
                    if item["id"] not in seen_ids:
                        seen_ids.add(item["id"])
                        items.append(item)
            elif f.suffix == ".json":
                for item in _parse_json_task(f):
                    if item["id"] not in seen_ids:
                        seen_ids.add(item["id"])
                        items.append(item)
    # 시간·위험도 보강 (이미 값이 있으면 유지, 0이면 재계산)
    for item in items:
        if item.get("time_score", 0) == 0:
            item["time_score"] = _estimate_time_from_title(item["title"])
        if item.get("risk_score", 0) == 0:
            item["risk_score"] = _estimate_risk_from_source(item["source"], item["title"])
    return items


def score_item(item: dict) -> float:
    """3축 스코어링: 영향도 * 2 + 위험도 * 1.5 + 시간절약 * 1 (빠를수록 높음)"""
    impact = item.get("impact_score", 1)
    risk = item.get("risk_score", 1)
    time_min = item.get("time_score", 20)
    time_bonus = max(0, 20 - time_min)  # 20분 기준, 빠를수록 높음
    return impact * 2.0 + risk * 1.5 + time_bonus * 1.0


def recommend(top_n: int = 5) -> dict:
    items = collect_items()
    if not items:
        return {"generated_at": _utcnow(), "items": [], "message": "백로그 항목이 없습니다."}
    scored = [(item, score_item(item)) for item in items]
    scored.sort(key=lambda x: x[1], reverse=True)
    ranked = []
    for rank, (item, score) in enumerate(scored[:top_n], 1):
        ranked.append({
            "rank": rank,
            "id": item["id"],
            "title": item["title"],
            "priority": item["priority"],
            "score": round(score, 2),
            "estimated_minutes": item.get("time_score", 20),
            "risk": item.get("risk_score", 1),
            "reason": item.get("reason", ""),
            "source": item["source"],
        })
    return {
        "generated_at": _utcnow(),
        "total_items": len(items),
        "recommendations": ranked,
    }


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def main():
    parser = argparse.ArgumentParser(description="Priority Recommender")
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = recommend(args.top)
    if args.json:
        sys.exit(emit(result))
    else:
        print(f"우선순위 추천 ({result.get('generated_at', '')})")
        print(f"총 항목: {result.get('total_items', 0)}")
        if not result.get("recommendations"):
            print("  추천할 항목이 없습니다.")
            return
        for item in result["recommendations"]:
            print(f"\n  #{item['rank']} [{item['priority']}] {item['title']}")
            print(f"      점수: {item['score']} | 예상: {item['estimated_minutes']}분 | 위험: {item['risk']}/10")
            print(f"      이유: {item['reason']}")
            print(f"      출처: {item['source']}")
    sys.exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
