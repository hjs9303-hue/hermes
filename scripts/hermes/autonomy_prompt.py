"""Shared autonomy policy for Telegram agent bridges.

The bridge remains responsible for hard safety gates; this prompt keeps
ordinary multi-step work continuous so users do not have to approve every
milestone.
"""
from __future__ import annotations

from pathlib import Path
import re
import json
import fcntl
from datetime import datetime, timezone
import yaml


POLICY_FILE = Path(__file__).resolve().parents[2] / "config" / "hermes_runtime_policy.md"
METRICS_FILE = Path(__file__).resolve().parents[2] / "runtime" / "metrics" / "investigation_lookup.jsonl"
CURRENT_STATUS_FILE = Path(__file__).resolve().parents[2] / "governance" / "CURRENT_STATUS_SSOT.md"


def load_runtime_policy(*, required: bool = False) -> str:
    """Load the shared Hermes policy without depending on a bot transport."""
    try:
        policy = POLICY_FILE.read_text(encoding="utf-8").strip()
        if not policy:
            raise ValueError("Empty Hermes Runtime Policy")
        return policy
    except (OSError, ValueError) as exc:
        if required:
            raise RuntimeError("Hermes Runtime Policy unavailable") from exc
        return "Hermes Runtime Policy 파일을 읽지 못했습니다. 조사 근거와 검증 결과를 우선해 안전하게 진행하십시오."


def _record_lookup_metric(agent_name: str, mode: str, keyword_count: int = 0,
                          hit_count: int = 0, selected_count: int = 0,
                          document_bytes: int = 0) -> None:
    """Record aggregate lookup metrics without storing prompts or document text."""
    try:
        METRICS_FILE.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "agent": agent_name,
            "mode": mode,
            "keyword_count": keyword_count,
            "hit_count": hit_count,
            "selected_count": selected_count,
            "document_bytes": document_bytes,
        }
        lock_path = METRICS_FILE.with_suffix(METRICS_FILE.suffix + ".lock")
        with lock_path.open("a", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            with METRICS_FILE.open("a", encoding="utf-8") as out:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def _investigation_context(user_prompt: str, agent_name: str = "unknown") -> str:
    """Automatically attach a small map lookup to each direct-bot request."""
    try:
        investigation_triggers = {
            "조사", "분석", "원인", "구조", "정본", "개선", "수정", "검증",
            "오류", "장애", "설정", "파이프라인", "서비스", "코드", "파일",
            "테스트", "비교", "전수", "감사", "복구", "최적화", "검색",
            "investigate", "analyze", "debug", "verify", "improve", "pipeline",
        }
        prompt_lower = user_prompt.lower()
        if not any(trigger in prompt_lower for trigger in investigation_triggers):
            _record_lookup_metric(agent_name, "skipped", 0, 0, 0, 0)
            return "[자동 조사지도 조회] 단순 대화로 판단되어 조회를 생략함."

        from scripts.investigation_lookup import search

        tokens = re.findall(r"[가-힣A-Za-z0-9_-]{2,}", user_prompt.lower())
        stop = {"해줘", "해주세요", "진행", "확인", "개선", "검증", "관련", "현재", "무엇", "어떻게"}
        keywords = []
        for token in tokens:
            if token not in stop and token not in keywords:
                keywords.append(token)
            if len(keywords) >= 4:
                break
        hits = []
        seen = set()
        for keyword in keywords:
            for hit in search(keyword)[:4]:
                path = hit.get("path")
                if path and path not in seen:
                    seen.add(path)
                    hits.append(hit)
        if not hits:
            _record_lookup_metric(agent_name, "no_hits", len(keywords), 0, 0, 0)
            return "[자동 조사지도 조회] 관련 기존 문서를 찾지 못함. 필요한 범위만 추가 조사할 것."
        lines = ["[자동 조사지도 조회] 아래 기존 자료를 먼저 확인하고 재사용할 것:"]
        document_bytes = 0
        for hit in hits[:8]:
            lines.append(f"- {hit.get('status', 'unknown')} | {hit.get('path')}")
            try:
                document_bytes += Path(hit["path"]).stat().st_size
            except (OSError, KeyError):
                pass
        _record_lookup_metric(agent_name, "hit", len(keywords), len(hits), min(8, len(hits)), document_bytes)
        return "\n".join(lines)
    except Exception as exc:
        _record_lookup_metric(agent_name, "error", 0, 0, 0, 0)
        return f"[자동 조사지도 조회] 조회 실패({type(exc).__name__}); 직접 전수검색하지 말고 범위를 좁혀 조사할 것."


def _knowledge_context(user_prompt: str) -> str:
    """Attach compact matches from skills, lessons, decisions, and incidents."""
    try:
        home = Path(__file__).resolve().parents[2]
        tokens = set(re.findall(r"[가-힣A-Za-z0-9_-]{2,}", user_prompt.lower()))
        stop = {"해줘", "해주세요", "진행", "확인", "개선", "검증", "관련", "현재", "무엇", "어떻게"}
        tokens -= stop
        matches = []
        skill_file = home / "runtime/registry/skills_index.json"
        if skill_file.exists():
            data = json.loads(skill_file.read_text(encoding="utf-8"))
            for item in data.get("skills", []):
                hay = " ".join([str(item.get("name", "")), str(item.get("description", "")), " ".join(map(str, item.get("trigger", []))) ]).lower()
                score = sum(token in hay for token in tokens)
                name = str(item.get("name", "")).lower()
                trigger_hits = sum(token in name or token in {str(x).lower() for x in item.get("trigger", [])} for token in tokens)
                if score and (score >= 2 or trigger_hits >= 1):
                    # Exact name/trigger matches are stronger than description-only matches.
                    matches.append((score + trigger_hits * 2, "skill", item.get("name"), item.get("path")))
        lessons = home / "governance/lessons/LESSON_INDEX.yaml"
        if lessons.exists():
            data = yaml.safe_load(lessons.read_text(encoding="utf-8")) or {}
            for item in data.get("lessons", []):
                hay = " ".join(map(str, [item.get("id"), item.get("title"), item.get("summary"), item.get("file")])).lower()
                score = sum(token in hay for token in tokens)
                if score and item.get("status") not in {"deprecated", "폐기"}:
                    matches.append((score, "lesson", item.get("id"), item.get("file")))
        decisions = home / "governance/decisions/INDEX.json"
        if decisions.exists():
            data = json.loads(decisions.read_text(encoding="utf-8"))
            for item in data.get("decisions", []):
                status = str(item.get("status", "")).lower()
                summary = str(item.get("summary", "")).strip()
                if status in {"unknown", "미확인", ""} or not summary:
                    continue
                hay = " ".join(map(str, [item.get("trace_id"), item.get("status"), item.get("summary")])).lower()
                score = sum(token in hay for token in tokens)
                if score:
                    matches.append((score, "decision", item.get("trace_id"), summary))
        incidents = home / "governance/incidents"
        if incidents.exists():
            for path in incidents.glob("*"):
                if path.is_file() and any(token in path.name.lower() for token in tokens):
                    matches.append((1, "incident", path.stem, str(path.relative_to(home))))
        if not matches:
            return "[자동 지식지도 조회] 관련 스킬·교훈·장애 기록 없음."
        matches.sort(key=lambda row: row[0], reverse=True)
        lines = ["[자동 지식지도 조회] 다음 스킬·교훈·장애 기록을 우선 참고할 것:"]
        # Keep the prompt compact: skills are actionable, while other maps are
        # compact historical context.  The model can still query the full map.
        selected = []
        skill_count = 0
        for row in matches:
            if row[1] == "skill":
                if skill_count >= 3:
                    continue
                skill_count += 1
            elif sum(1 for item in selected if item[1] != "skill") >= 3:
                continue
            selected.append(row)
            if len(selected) >= 6:
                break
        for score, kind, name, path in selected:
            lines.append(f"- {kind} | {name} | {path}")
        return "\n".join(lines)
    except Exception as exc:
        return f"[자동 지식지도 조회] 조회 실패({type(exc).__name__}); 기존 정본과 조사지도만 사용한다."


def _resume_context(user_prompt: str) -> str:
    """Supply the existing current-state section for short maintenance follow-ups."""
    if not any(word in user_prompt.lower() for word in
               ("진행", "개선", "유지보수", "다음세션", "다음 세션", "이어", "안정화")):
        return ""
    try:
        current = CURRENT_STATUS_FILE.read_text(encoding="utf-8").split("## 과거 기록의 범위", 1)[0].strip()
        if not current:
            raise ValueError("empty current status")
        return ("[운영 작업 이어받기 — 헤르메스 운영 작업을 이어가는 경우에만 참고]\n"
                "아래는 관측 시각 기준 기록이며 현재 사용자 요청을 대체하지 않는다. "
                "완료한 작업을 반복하거나 과거 승인을 새 실행 승인으로 해석하지 않는다.\n"
                f"원문: {CURRENT_STATUS_FILE}\n{current[:3000]}")
    except (OSError, ValueError):
        return ("[운영 작업 이어받기] 현재 상태를 읽지 못했다. 완료 여부를 추정하지 말고 "
                f"{CURRENT_STATUS_FILE}와 해당 작업의 실행 증거를 확인한다.")


def build_autonomy_prompt(user_prompt: str, agent_name: str) -> str:
    policy = load_runtime_policy()
    map_context = _investigation_context(user_prompt, agent_name)
    knowledge_context = _knowledge_context(user_prompt)
    resume_context = _resume_context(user_prompt)
    return f"[Hermes Runtime Policy — {agent_name}]\n{policy}\n\n{map_context}\n\n{knowledge_context}\n\n{resume_context}\n\n[사용자 요청]\n{user_prompt}"
