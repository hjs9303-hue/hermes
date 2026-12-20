#!/usr/bin/env python3
"""Skill usage analytics registry.

Maintains a JSON registry of skill usage stats:
- calls
- success/failure
- last_used
- average_confidence

Designed to be updated by Hermes runtime and inspected by ops.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

REGISTRY_PATH = Path("/home/fred9303/.hermes/runtime/state/skill_usage.json")  # 갈래A: recorder와 같은 정본 파일


def _load() -> Dict[str, Any]:
    if REGISTRY_PATH.exists():
        try:
            return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"skills": {}}


def _save(data: Dict[str, Any]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def record(skill_name: str, success: bool = True, confidence: Optional[float] = None) -> Dict[str, Any]:
    if confidence is None:
        confidence = 0.5
    data = _load()
    skills = data.setdefault("skills", {})
    entry = skills.get(skill_name, {
        "name": skill_name,
        "calls": 0,
        "success": 0,
        "failure": 0,
        "last_used": None,
        "average_confidence": None,
        "confidence_sum": 0.0,
        "confidence_count": 0,
    })
    entry["calls"] = entry.get("calls", 0) + 1
    if success:
        entry["success"] = entry.get("success", 0) + 1
    else:
        entry["failure"] = entry.get("failure", 0) + 1
    entry["last_used"] = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    if confidence is not None:
        entry["confidence_sum"] = entry.get("confidence_sum", 0.0) + float(confidence)
        entry["confidence_count"] = entry.get("confidence_count", 0) + 1
        entry["average_confidence"] = entry["confidence_sum"] / entry["confidence_count"]
    skills[skill_name] = entry
    _save(data)
    return entry


def get(skill_name: str) -> Dict[str, Any]:
    data = _load()
    return data.get("skills", {}).get(skill_name, {
        "name": skill_name,
        "calls": 0,
        "success": 0,
        "failure": 0,
        "last_used": None,
        "average_confidence": None,
    })


def report() -> Dict[str, Any]:
    data = _load()
    skills = [dict(v, name=k) for k, v in data.get("skills", {}).items()]
    return {
        "total_tracked": len(skills),
        "total_calls": sum(int(s.get("calls", s.get("view_count", 0))) for s in skills),
        "total_success": sum(int(s.get("success", 0)) for s in skills),
        "total_failure": sum(int(s.get("failure", 0)) for s in skills),
        "skills": sorted(skills, key=lambda x: x.get("calls", x.get("view_count", 0)), reverse=True),
    }


def main() -> int:
    r = report()
    print(f"추적 스킬: {r['total_tracked']}개")
    print(f"총 호출: {r['total_calls']}건")
    print(f"성공: {r['total_success']}건")
    print(f"실패: {r['total_failure']}건")
    print("상위 스킬:")
    for s in r["skills"][:10]:
        print(f"- {s.get('name','?')}: calls={s.get('calls', s.get('view_count',0))}, success={s.get('success',0)}, last_used={s.get('last_used') or s.get('last_used_at')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
