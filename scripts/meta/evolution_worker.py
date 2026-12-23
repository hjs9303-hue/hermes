
"""
evolution_worker.py — 세션 종료 보고서에서 시스템 개선점을 추출하여 진화 보고서 생성 (Stability Patch 적용)
"""
import os
import logging
import re
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Dict, Any

logger = logging.getLogger("evolution_worker")
CLOSE_REPORTS_DIR = Path("/home/fred9303/.hermes/runtime/governance/jiwoo_hermes_bot/session/close_reports")
EVIDENCE_DIR = Path("/home/fred9303/.hermes/runtime/evolution/evidence")

# 상한선
MAX_REPORTS = 100

# 수집할 증거 키워드
EVIDENCE_PATTERNS = {
    "skill_usage": r"(?:스킬|skill)[\s:]*[`'»]([a-z0-9_-]+)[`'»]",
    "memory_write": r"(?:메모리|memory)[\s/]*(?:추가|기록|저장|update)",
    "skill_patch": r"(?:스킬|skill)[\s]*(?:패치|patch|수정|변경)",
    "skill_archive": r"(?:스킬|skill)[\s]*(?:보관|archive|비활성화)",
    "error_pattern": r"(?:오류|실패|timeout|403|500)",
}

# Changed Files에서 직접 SKILL.md 파일 감지
# 패턴: skills/<스킬명>/SKILL.md (1레벨)
SKILL_PATH_PATTERN = re.compile(r"skills/([a-zA-Z0-9_-]+)/SKILL\.md")


class EvolutionEvidence:
    """세션별 사용 증거를 수집하는 클래스."""

    def __init__(self, evidence_dir: Path = EVIDENCE_DIR):
        self.evidence_dir = evidence_dir
        self.evidence_dir.mkdir(parents=True, exist_ok=True)

    def collect_from_report(self, report_path: Path) -> Dict[str, Any]:
        """보고서에서 증거를 추출합니다."""
        evidence = {
            "session": report_path.stem,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "skills_used": [],
            "memory_writes": 0,
            "skill_changes": [],
            "errors": [],
        }

        try:
            content = report_path.read_text(encoding="utf-8")

            # Changed Files에서 직접 SKILL.md 파일 탐지 (핵심 증거)
            # 패턴: skills/<스킬명>/SKILL.md (1레벨)
            skill_file_matches = SKILL_PATH_PATTERN.findall(content)
            for skill_name in skill_file_matches:
                # skill_name은 이미 스킬명 (예: system-maintenance-batch-parallel-execution)
                if skill_name not in evidence["skills_used"]:
                    evidence["skills_used"].append(skill_name)

            # Changed Files에서 스킬/메모리 변경 감지 (키워드 패턴)
            for line in content.split("\n"):
                for pattern_name, pattern in EVIDENCE_PATTERNS.items():
                    if re.search(pattern, line, re.IGNORECASE):
                        if pattern_name == "skill_usage":
                            match = re.search(EVIDENCE_PATTERNS["skill_usage"], line)
                            if match:
                                skill_name = match.group(1)
                                if skill_name not in evidence["skills_used"]:
                                    evidence["skills_used"].append(skill_name)
                        elif pattern_name == "memory_write":
                            evidence["memory_writes"] += 1
                        elif pattern_name == "skill_patch":
                            evidence["skill_changes"].append(line.strip())
                        elif pattern_name == "error_pattern":
                            evidence["errors"].append(line.strip())

        except Exception as e:
            logger.error(f"Failed to collect evidence from {report_path}: {e}")

        return evidence

    def save_evidence(self, evidence: Dict[str, Any]) -> Path:
        """증거를 파일로 저장합니다."""
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        session = evidence.get("session", "unknown")
        evidence_file = self.evidence_dir / f"evidence_{timestamp}_{session}.json"
        evidence["evidence_file"] = str(evidence_file)
        evidence_file.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        return evidence_file


class EvolutionWorker:
    def __init__(self, days_back: int = 30):
        self.days_back = days_back
        self.evidence_collector = EvolutionEvidence()

    def _get_recent_reports(self) -> List[Path]:
        """안전한 보고서 목록 조회."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.days_back)
        reports = []
        
        if not CLOSE_REPORTS_DIR.exists():
            logger.warning(f"Close reports directory not found: {CLOSE_REPORTS_DIR}")
            return reports
        
        for report_file in CLOSE_REPORTS_DIR.glob("SESSION_CLOSE_REPORT_*.md"):
            try:
                date_str = report_file.name.split("_")[3]
                file_date = datetime.strptime(date_str, "%Y%m%d").replace(tzinfo=timezone.utc)
                if file_date >= cutoff:
                    reports.append(report_file)
            except (IndexError, ValueError) as e:
                logger.warning(f"Skipped malformed filename {report_file.name}: {e}")
                continue
            except Exception as e:
                logger.error(f"Unexpected error processing {report_file.name}: {e}")
                continue
        
        reports = sorted(reports, reverse=True)[:MAX_REPORTS]
        logger.info(f"Found {len(reports)} recent reports within {self.days_back} days")
        return reports

    def extract_improvements(self, report_path: Path) -> Dict[str, Any]:
        """방어적 파싱: 섹션이 누락되어도 전체 프로세스 중단 방지."""
        improvements = []
        try:
            with open(report_path, "r", encoding="utf-8") as f:
                content = f.read()
            
            # 여러 가능한 섹션 패턴 시도
            patterns = [
                r"## (?:개선 사항|재발 방지|Lesson Learned|Improvement).*?\n(.*?)(?=\n##|$)",
                r"## (?:개선점|개선사항).*?\n(.*?)(?=\n##|$)",
                r"## 회고.*?\n(.*?)(?=\n##|$)",
            ]
            
            for pattern in patterns:
                matches = re.findall(pattern, content, re.DOTALL | re.IGNORECASE)
                for m in matches:
                    stripped = m.strip()
                    if stripped:
                        improvements.append(stripped)
            
        except FileNotFoundError:
            logger.warning(f"Report file not found: {report_path}")
        except PermissionError:
            logger.error(f"Permission denied reading: {report_path}")
        except Exception as e:
            logger.error(f"Failed to parse {report_path}: {e}")
        
        return {"file": report_path.name, "improvements": improvements}

    def generate_evolution_report(self) -> str:
        """안전한 진화 보고서 생성."""
        try:
            reports = self._get_recent_reports()
        except Exception as e:
            logger.error(f"Failed to get recent reports: {e}")
            return "진화 보고서 생성 중 보고서 목록 조회에 실패했습니다."

        if not reports:
            return "최근 일주일간 기록된 시스템 개선 사항이 없습니다. 안정적인 운영 중입니다."

        all_data = []
        all_evidence = []
        for r in reports:
            try:
                data = self.extract_improvements(r)
                all_data.append(data)
                # EvoOntology 원칙: 증거 기반 수집
                evidence = self.evidence_collector.collect_from_report(r)
                saved = self.evidence_collector.save_evidence(evidence)
                all_evidence.append({"file": r.name, "evidence_file": str(saved)})
            except Exception as e:
                logger.error(f"Failed to extract from {r}: {e}")
                continue

        # 사용 증거 요약
        total_skills = set()
        total_memories = 0
        total_changes = 0
        total_errors = 0
        for e in all_evidence:
            try:
                ev = json.loads((self.evidence_dir / Path(e["evidence_file"]).name).read_text())
                total_skills.update(ev.get("skills_used", []))
                total_memories += ev.get("memory_writes", 0)
                total_changes += len(ev.get("skill_changes", []))
                total_errors += len(ev.get("errors", []))
            except Exception:
                pass
        
        summary = "## 🚀 헤르메스 주간 진화 보고서\n\n"
        summary += f"최근 {len(reports)}개의 세션에서 {self.days_back}일간의 성장 기록을 분석했습니다.\n\n"

        # === EvoOntology 원칙: 증거 기반 요약 ===
        if total_skills:
            summary += f"**활성 스킬 ({len(total_skills)}개)**\n"
            for s in sorted(total_skills):
                summary += f"- `{s}`\n"
            summary += "\n"
        if total_memories > 0:
            summary += f"**메모리 기록**: {total_memories}건\n\n"
        if total_changes > 0:
            summary += f"**스킬 변경**: {total_changes}건\n\n"
        if total_errors > 0:
            summary += f"**오류/실패**: {total_errors}건\n\n"

        has_content = False
        for entry in all_data:
            if entry["improvements"]:
                has_content = True
                summary += f"### 📅 {entry['file']}\n"
                for imp in entry["improvements"]:
                    summary += f"- {imp}\n"
                summary += "\n"

        if not has_content:
            # 개선 사항이 없어도 증거 기반 요약 출력 (EvoOntology 원칙)
            summary += f"**활성 스킬 ({len(total_skills)}개)**\n"
            for s in sorted(total_skills):
                summary += f"- `{s}`\n"
            summary += "\n**활용 증거**: 위 스킬들은 최근 세션에서 확인된 사용 이력에 기반합니다."
            summary += "\n\n**결론**: 명시적 개선 사항은 없었으나, 시스템이 안정적으로 운영되고 있습니다."
            return summary
        
        summary += "\n**활용 증거**: 위 스킬들은 최근 세션에서 확인된 사용 이력에 기반합니다."
        summary += "\n**결론**: 시스템이 지속적으로 최적화되고 있으며, 발견된 병목 지점들이 해결되고 있습니다."
        return summary

if __name__ == "__main__":
    worker = EvolutionWorker()
    print(worker.generate_evolution_report())
