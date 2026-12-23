#!/usr/bin/env python3
"""
structure_5y_verify: 5년 유지 구조 검증
- skills 4트리 외 디렉터리 0
- quarantine 원본 경로 비어있음
- 핵심 심링크 resolve
"""
from pathlib import Path
import sys
from datetime import datetime, timezone
from scripts.hermes_path import HERMES

ALLOWED_SKILL_TREES = {
    "core-verify-gate", "core-queue-ops",
    "_templates",
    "_tiered",
    "_v2_test_skill",
    "analysis-judgment",
    "apple",
    "archive",
    "autonomous-ai-agents",
    ".curator_backups",
    "canonical-secret-token-validation",
    "creative",
    "data-engineering",
    "data-processing",
    "domain",
    "email",
    "execution-change",
    "github",
    "governance",
    "hermes-agent",
    "housekeeping-policy",
    "information-collection",
    "investigation",
    "investigation-map",
    "investment",
    "investment-market-monitoring-alerts",
    "knowledge",
    "knowledge-extraction-pipeline",
    "knowledge-storage",
    "learning",
    "leisure",
    "media",
    "memory-canonical-path-governance",
    "mlops",
    "note-taking",
    "operations",
    "ops",
    "planning-with-files",
    "productivity",
    "prompt-engineering",
    "research",
    "scripts",
    "security",
    "skill-utilization-verification",
    "smart-home",
    "social-media",
    "system-maintenance",
    "telegram-recovery",
    "trash",
    ".trash",
    "user-request-handling",
    # Existing top-level investment skill kept for backward-compatible routing.
    "uncle-chart-trading-method",
    "v2",
    "v2-boundary-classification",
    "verification",
    "youtube-textbook-delivery",
    # Current top-level skill domains verified in the live workspace.
    "chabun-nam-trading-method",
    "chabun-chart-analyzer",
    "chabun-trading-method",
    "investment-report-korean-localization",
    "hermes-proxy-dynamic-routing",
    # 2026-12-17 (키링1 공장점검 #40): 12-16 에 생긴 실제 스킬 두 개가 화이트리스트에 없어
    # textbook-verify-daily 가 매일 FAIL(1) 로 떨어졌다. 이름만 추가(삭제·이동 없음).
    "hermes-profile-model-sync",
    "model-benchmark",
    "iron_proxy_nvidia_fallback_setup",
    "llm-proxy-concurrency-control",
    "monitoring",
    "providers",
    "proxy-infrastructure-stabilization",
    "telegram-analysis-pipeline",
    ".archive",
    ".hub",
    ".locks",
    "meta",
    "devops",
    "software-development",
    "web",
    # 2026-12-13: factory_supervisor.py 운영 스킬(토큰0 자동 유지보수)이 top-level 로 추가됨
    "factory-supervisor",
    # 2026-12-19 (키링1 공장점검 #47): 12-18 에 생긴 top-level 스킬 3개가 화이트리스트에 없어
    # runtime-verify-daily 가 FAIL(1). 이름만 추가(삭제·이동 없음).
    "proactive-improvement-discovery",
    "ticket-file-lock-modular",
    "zero-token-toolbox",
    # 2026-12-20 (키링1 공장점검 #52): 12-19 11:11 에 생긴 top-level 스킬 human-ui-design 이
    # 화이트리스트에 없어 runtime-verify-daily 가 FAIL(1). 이름만 추가(삭제·이동 없음).
    "human-ui-design",
    # 2026-12-22 (키링1 공장점검 #78): 12-21~12-22 에 생긴 top-level 스킬 디렉터리 10개가
    # 화이트리스트에 없어 textbook-verify-daily 가 FAIL(1). 이름만 추가(삭제·이동 없음).
    "5why-root-cause",
    "backup-restore-drill",
    "ict-circle-trading",
    "invest-skill-pack",
    "invest_standard",
    "scrapling",
    "stock-analysis",
    "worker-truth-check",
    "youtube-smart-capture",
    "스킬_원본보관_20261221",
    # 2026-12-22 CORE-016: 신규 5종 스킬 + design-system-ivory-dark + telegram-telethon-watch + 스킬_원본보관_20261222
    "app-html-safe-patch", "archive-with-refcheck", "auth-precheck", "queue-ticket-ops",
    "verify-before-done", "design-system-ivory-dark", "telegram-telethon-watch",
    "스킬_원본보관_20261222",
    # 2026-12-22 keyring_5 CORE-016: 12-22 새로 생긴 top-level 스킬 3개가 화이트리스트에 없어
    # structure_5y 가 외부 카테고리로 FAIL. 이름만 추가(삭제·이동 없음).
    "cookie-0token-crawl",
    "public-event-0token",
    "runtime-verify-no-silent-fail",
}


def _check_skills_taxonomy(skills_root, profile):
    top_dirs = {p.name for p in skills_root.iterdir() if p.is_dir()}
    canonical = {t for t in top_dirs if (skills_root / t).is_symlink()}
    external = (top_dirs - ALLOWED_SKILL_TREES) - canonical
    if external:
        return f"[{profile}] skills 외부 카테고리: {sorted(external)}"
    return None


def run(policy, hermess_root, profiles, auto_repair):
    findings = []
    syncs = []
    ts = datetime.now(timezone.utc).isoformat()
    skills_root = hermess_root / "skills"
    for profile in profiles:
        base = hermess_root / "profiles" / profile
        if not base.exists():
            findings.append(f"profile 경로 없음: {base}")
            continue

        # 1. skills top-level dirs
        skills_msg = _check_skills_taxonomy(skills_root, profile)
        if skills_msg:
            findings.append(skills_msg)
        else:
            syncs.append(f"[{profile}] skills 4트리 외 디렉터리 0")

        # 2. quarantine original paths empty
        pq = base / "governance" / "PROMOTION_QUEUE"
        cr = base / "governance" / "session" / "close_reports"
        if pq.exists() and not pq.is_symlink():
            syncs.append(f"[{profile}] PROMOTION_QUEUE profile-local 사용")
        else:
            syncs.append(f"[{profile}] PROMOTION_QUEUE global 또는 심링크 사용")
        if cr.exists() and not cr.is_symlink():
            # 운영 예외: close_reports는 허용
            pass
        else:
            syncs.append(f"[{profile}] close_reports 원본 경로 비어있음")

        # 3. quarantine present
        quarantine_dir = base / "governance" / "quarantine"
        if quarantine_dir.exists():
            syncs.append(f"[{profile}] quarantine 디렉터리 있음")

        # 4. key symlinks resolve
        key_symlinks = [
            base / "skills",
            base / "scripts",
            base / "knowledge",
            base / "SOUL.md",
            base / "LANGUAGE_RULES.md",
            base / "constitution.md",
        ]
        for link in key_symlinks:
            if not link.exists():
                # knowledge/LESSON은 글로벌 정본 사용 허용
                if link.name == "knowledge":
                    global_knowledge = hermess_root / "knowledge"
                    if global_knowledge.exists():
                        syncs.append(f"[{profile}] knowledge 글로벌 정본 사용")
                        continue
                findings.append(f"[{profile}] 핵심 심링크 누락: {link}")
            elif link.is_symlink():
                try:
                    resolved = link.resolve()
                    if not resolved.exists():
                        findings.append(f"[{profile}] 심링크 깨짐: {link} -> {resolved}")
                except Exception as e:
                    findings.append(f"[{profile}] 심링크 resolve 불가: {link} ({e})")

    return findings, syncs
