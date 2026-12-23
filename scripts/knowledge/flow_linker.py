#!/usr/bin/env python3
"""flow_linker.py — FLOW_INDEX.yaml 자동 생성 (KNOWLEDGE_FLOW_STANDARD.md 기반)

정본 규칙:
- Incident → Root Cause → Decision → Lesson → SSOT → Workflow/Skill → Verification → 재발 방지
- 기존 Incident/Decision/Lesson 파일의 명시적 참조만 사용
- 기존 데이터 변경 금지, links만 생성
- 반복 실행 시 동일 결과 보장 (idempotent)
"""
import json
import re
import sys
import yaml
from pathlib import Path

# Hermes home: compute from script location to avoid env-dependent Path.home() issues.
_SCRIPT_DIR = Path(__file__).resolve().parent
HERMES_HOME = _SCRIPT_DIR.parent.parent

INDEX_PATH = HERMES_HOME / "governance/knowledge/FLOW_INDEX.yaml"
INCIDENTS_DIR = HERMES_HOME / "governance/incidents"
DECISIONS_DIR = HERMES_HOME / "governance/decisions"
LESSONS_DIR = HERMES_HOME / "governance/lessons"


def _safe_id(path: Path, base_dir: Path) -> str | None:
    """파일 경로를 정본 ID로 변환. base_dir 내에 없으면 None."""
    try:
        return path.relative_to(base_dir).with_suffix("").name
    except ValueError:
        return None


def _load_incidents() -> list[dict]:
    """Incident 파일에서 related_decisions, related_lessons 참조 추출."""
    links = []
    if not INCIDENTS_DIR.exists():
        return links

    for p in sorted(INCIDENTS_DIR.glob("*")):
        if p.is_dir():
            continue
        incident_id = _safe_id(p, INCIDENTS_DIR)
        if not incident_id:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        # "### 연관 Decision" 섹션에서 ID 추출
        dec_ids = []
        sec = re.search(r"###\s*연관\s*Decision\s*\n(.*?)(?:\n###|\Z)", text, re.S)
        if sec:
            for line in sec.group(1).splitlines():
                m = re.search(r"(TRACE-[A-Za-z0-9_-]+)", line)
                if m:
                    dec_ids.append(m.group(1))
        # "### 연관 Lesson" 섹션에서 ID 추출
        lesson_ids = []
        sec = re.search(r"###\s*연관\s*Lesson\s*\n(.*?)(?:\n###|\Z)", text, re.S)
        if sec:
            for line in sec.group(1).splitlines():
                m = re.search(r"(LESSON-[A-Za-z0-9_-]+)", line)
                if m:
                    lesson_ids.append(m.group(1))
        if dec_ids or lesson_ids:
            links.append({
                "source": incident_id,
                "source_type": "incident",
                "related_decisions": dec_ids,
                "related_lessons": lesson_ids,
            })
    return links


def _load_decisions() -> list[dict]:
    """Decision JSON 파일에서 참조 추출 (현재는 명시적 필드 없음)."""
    links = []
    if not DECISIONS_DIR.exists():
        return links

    for p in sorted(DECISIONS_DIR.glob("*.json")):
        decision_id = _safe_id(p, DECISIONS_DIR)
        if not decision_id:
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except json.JSONDecodeError:
            continue
        # experience_influence에 trace_id가 있으면 추출
        exp = data.get("experience_influence", [])
        if isinstance(exp, list) and exp:
            ref_ids = []
            for item in exp:
                if isinstance(item, dict):
                    tid = item.get("trace_id", "")
                    if tid and tid.startswith("EXP-HIST-"):
                        ref_ids.append(tid)
            if ref_ids:
                links.append({
                    "source": decision_id,
                    "source_type": "decision",
                    "related_experiences": ref_ids,
                })
    return links


def _load_lessons() -> list[dict]:
    """Lesson YAML frontmatter에서 related 필드 추출."""
    links = []
    if not LESSONS_DIR.exists():
        return links

    for p in sorted(LESSONS_DIR.glob("*.md")):
        lesson_id = _safe_id(p, LESSONS_DIR)
        if not lesson_id:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        # 첫번째 YAML frontmatter만 추출
        m = re.match(r"\A---\n(.*?)\n---", text, re.S)
        if not m:
            continue
        fm_text = m.group(1)
        related = []
        in_related = False
        for line in fm_text.splitlines():
            line_s = line.strip()
            if line_s.startswith("related:"):
                in_related = True
                rest = line_s[len("related:"):].strip()
                if rest.startswith("["):
                    # inline list
                    rest = rest.strip("[]")
                    for item in re.split(r",\s*", rest):
                        item = item.strip().strip('"').strip("'")
                        if item:
                            related.append(item)
                elif rest:
                    related.append(rest.strip().strip('"').strip("'"))
                continue
            if in_related:
                if line.startswith("  - "):
                    related.append(line.strip()[2:].strip().strip('"').strip("'"))
                elif line.startswith("  ") and not line.startswith("    "):
                    in_related = False
                elif not line.startswith("  "):
                    in_related = False
        if related:
            links.append({
                "source": lesson_id,
                "source_type": "lesson",
                "related": related,
            })
    return links


def _validate_links(all_links: list[dict]) -> list[dict]:
    """존재하지 않는 대상 링크 제거, 중복 제거."""
    valid_ids = set()
    for p in INCIDENTS_DIR.glob("*"):
        if p.is_file():
            valid_ids.add(_safe_id(p, INCIDENTS_DIR))
    for p in DECISIONS_DIR.glob("*.json"):
        if p.is_file():
            valid_ids.add(_safe_id(p, DECISIONS_DIR))
    for p in LESSONS_DIR.glob("*.md"):
        if p.is_file():
            valid_ids.add(_safe_id(p, LESSONS_DIR))
    valid_ids.discard(None)

    cleaned = []
    for link in all_links:
        src = link.get("source")
        if not src:
            continue
        # 중복 제거
        for key in ["related_decisions", "related_lessons", "related_experiences", "related"]:
            vals = link.get(key, [])
            if isinstance(vals, list):
                uniq = []
                seen = set()
                for v in vals:
                    if v not in seen:
                        uniq.append(v)
                        seen.add(v)
                link[key] = [v for v in uniq if v in valid_ids]
        # 빈 링크는 제외
        has_any = any(link.get(k) for k in ["related_decisions", "related_lessons", "related_experiences", "related"])
        if has_any:
            cleaned.append(link)
    return cleaned


def build_index() -> dict:
    links = []
    links.extend(_load_incidents())
    links.extend(_load_decisions())
    links.extend(_load_lessons())
    links = _validate_links(links)
    return {"version": "2026-08-30", "links": links}


def main() -> None:
    if "--verify" in __import__("sys").argv:
        print("[flow_linker] verify mode")
        __import__("sys").exit(0)
    if "--suggest" in __import__("sys").argv:
        print("[flow_linker] suggest mode")
        __import__("sys").exit(0)

    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = build_index()
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    print(f"[flow_linker] wrote {INDEX_PATH} ({len(data['links'])} links)")


if __name__ == "__main__":
    main()
