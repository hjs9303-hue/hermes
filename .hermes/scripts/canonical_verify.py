#!/usr/bin/env python3
"""
정본 경로 위반 검증 크론 — 매일 실행하여 드리프트 조기 발견
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
from canonical_loader import CANONICAL, load_env

# 실제 봇 프로필만 검증 (시스템 디렉터리 제외)
EXCLUDE_PROFILES = {"runtime", "shared", "verify_bot"}

def verify_all():
    violations = []
    warnings = []
    
    # 1. 프로필 .env가 정본 심링크인지 확인
    profiles_dir = Path("/home/fred9303/.hermes/profiles")
    for profile_dir in profiles_dir.iterdir():
        if not profile_dir.is_dir() or profile_dir.name in EXCLUDE_PROFILES:
            continue
        env_path = profile_dir / ".env"
        if env_path.exists():
            if not env_path.is_symlink():
                violations.append({
                    "type": "env_not_symlink",
                    "profile": profile_dir.name,
                    "path": str(env_path),
                    "message": "프로필 .env가 심링크가 아님 (로컬 파일)"
                })
            else:
                target = env_path.resolve()
                expected = Path("/home/fred9303/.hermes/runtime/config/bots") / f"{profile_dir.name}..env"
                if target != expected:
                    violations.append({
                        "type": "env_wrong_target",
                        "profile": profile_dir.name,
                        "actual_target": str(target),
                        "expected_target": str(expected),
                        "message": "프로필 .env가 잘못된 대상 가리킴"
                    })
    
    # 2. 런타임 config에 정본 ..env 파일 존재하는지 확인
    #    (검사 1과 대칭: 프로필에 .env 가 실제로 있을 때만 정본 ..env 를 요구한다.
    #     agy CLI 처럼 프로필 .env 없이 account_home 만 쓰는 봇은 대상이 아니다.
    #     2026-12-13 키링 수정 — 12-12 생성된 gemini 5개 프로필이 매일 오탐을 냈다.)
    runtime_config = Path("/home/fred9303/.hermes/runtime/config/bots")
    for profile_dir in profiles_dir.iterdir():
        if not profile_dir.is_dir() or profile_dir.name in EXCLUDE_PROFILES:
            continue
        if not (profile_dir / ".env").exists():
            continue
        canonical_env = runtime_config / f"{profile_dir.name}..env"
        if not canonical_env.exists():
            violations.append({
                "type": "canonical_env_missing",
                "profile": profile_dir.name,
                "expected_path": str(canonical_env),
                "message": "정본 ..env 파일이 없음"
            })
    
    # 3. state.db가 정본 경로에만 있는지 확인 (프로필 로컬에 실파일 없음)
    for profile_dir in profiles_dir.iterdir():
        if not profile_dir.is_dir() or profile_dir.name in EXCLUDE_PROFILES:
            continue
        local_db = profile_dir / "state.db"
        if local_db.exists() and not local_db.is_symlink():
            # A안 정책 (2026-12-11, 지우 님 승인): 프로필별 state.db 실파일 허용.
            # 봇별 세션 격리를 유지한다. 위반이 아닌 경고로만 기록한다.
            warnings.append({
                "type": "state_db_local_file",
                "profile": profile_dir.name,
                "path": str(local_db),
                "message": "프로필별 state.db 실파일 (A안 정책으로 허용)"
            })
    
    # 4. .env.bak_* 등 백업 파일이 운영 디렉터리에 없는지 확인
    for bak in Path("/home/fred9303/.hermes").rglob(".env.bak_*"):
        if ".archive" not in str(bak) and "quarantine" not in str(bak):
            violations.append({
                "type": "env_backup_in_operation",
                "path": str(bak),
                "message": "운영 디렉터리에 .env 백업 파일 존재"
            })
    
    return violations, warnings

if __name__ == "__main__":
    violations, warnings = verify_all()
    if violations:
        print(json.dumps({"status": "VIOLATIONS", "count": len(violations), "violations": violations, "warnings": warnings}, indent=2, ensure_ascii=False))
        sys.exit(1)
    else:
        print(json.dumps({"status": "OK", "message": "모든 정본 경로 준수", "warnings": warnings}, ensure_ascii=False))
        sys.exit(0)
