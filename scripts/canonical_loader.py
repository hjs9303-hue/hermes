#!/usr/bin/env python3
"""
Hermes Canonical Path Enforcer — 단일 진실점 강제 로더
모든 설정/시크릿/상태 경로는 이 모듈을 거쳐야 함.
위반 시 예외 발생 + 감사 로그 기록.
"""
import os
import json
import hashlib
from pathlib import Path
from typing import Optional, Dict, Any
from functools import lru_cache

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

# === 정본 경로 정의 (단일 진실점) ===
CANONICAL = {
    # 환경 설정: runtime/config/bots/{profile}..env 만 허용
    "env": HERMES_HOME / "runtime" / "config" / "bots",
    # 시크릿: resources/secrets/telegram/bots/{bot}.secret 만 허용
    "secret": HERMES_HOME / "resources" / "secrets" / "telegram" / "bots",
    # 상태 DB: profiles/{profile}/state.db 만 허용 (2026-12-23 정본 통일)
    "state_db": HERMES_HOME / "runtime" / "state",
    # 프로필 설정: resources/config/bots/{profile}.yaml 만 허용
    "profile_config": HERMES_HOME / "resources" / "config" / "bots",
}

# === 금지 경로 패턴 (감사용) ===
FORBIDDEN_PATTERNS = [
    "profiles/*/.env",
    "profiles/*/..env", 
    "profiles/*/.env.*",
    ".env",
    ".env.*",
    "runtime/config/*.env",  # ..env 패턴 아닌 것
    "archive/*",
    "backups/*",
]

# === 감사 로그 ===
AUDIT_LOG = HERMES_HOME / "runtime" / "logs" / "canonical_loader_audit.jsonl"
AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)

def _audit(event: str, profile: str, path: str, allowed: bool, detail: str = ""):
    """감사 로그 기록"""
    entry = {
        "ts": __import__("datetime").datetime.now().isoformat(),
        "event": event,
        "profile": profile,
        "path": path,
        "allowed": allowed,
        "detail": detail,
    }
    try:
        with open(AUDIT_LOG, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass  # 감사 실패는 본 기능 방해 안 함

def _verify_symlink(path: Path, profile: str, kind: str) -> bool:
    """심링크가 정본을 가리키는지 검증"""
    try:
        if not path.is_symlink():
            _audit("symlink_check", profile, str(path), False, "not a symlink")
            return False
        target = path.resolve()
        canonical_base = CANONICAL[kind]
        # 정본 베이스 하위인지 확인
        try:
            target.relative_to(canonical_base)
            return True
        except ValueError:
            _audit("symlink_check", profile, str(path), False, f"target outside canonical: {target}")
            return False
    except Exception as e:
        _audit("symlink_check", profile, str(path), False, f"error: {e}")
        return False

def _hash_file(path: Path) -> str:
    """파일 해시 계산 (교차검증용)"""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except Exception:
        return ""

# === 공개 API ===

def get_env_path(profile: str) -> Path:
    """프로필 환경 파일 정본 경로 반환 (..env 패턴)"""
    path = CANONICAL["env"] / f"{profile}..env"
    if not path.exists():
        raise FileNotFoundError(f"정본 환경 파일 없음: {path}")
    _audit("get_env_path", profile, str(path), True)
    return path

def get_secret_path(bot: str) -> Path:
    """봇 시크릿 정본 경로 반환"""
    path = CANONICAL["secret"] / f"{bot}.secret"
    if not path.exists():
        raise FileNotFoundError(f"정본 시크릿 없음: {path}")
    _audit("get_secret_path", bot, str(path), True)
    return path

def get_state_db_path(profile: str) -> Path:
    """프로필 상태 DB 정본 경로 반환"""
    path = CANONICAL["state_db"] / profile / "state.db"
    if not path.exists():
        raise FileNotFoundError(f"정본 상태 DB 없음: {path}")
    _audit("get_state_db_path", profile, str(path), True)
    return path

def get_profile_config_path(profile: str) -> Path:
    """프로필 설정 YAML 정본 경로 반환"""
    path = CANONICAL["profile_config"] / f"{profile}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"정본 프로필 설정 없음: {path}")
    _audit("get_profile_config_path", profile, str(path), True)
    return path

def load_env(profile: str, key: str, default: Optional[str] = None) -> Optional[str]:
    """정본 환경 파일에서 키 값 로드 (강제)"""
    env_path = get_env_path(profile)
    # 파일 해시 캐시로 교차검증
    file_hash = _hash_file(env_path)
    
    # .env 파일 파싱
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key:
            _audit("load_env", profile, str(env_path), True, f"key={key} hash={file_hash}")
            return v.strip()
    
    _audit("load_env", profile, str(env_path), False, f"key={key} not found hash={file_hash}")
    return default

def load_secret(bot: str) -> str:
    """정본 시크릿 로드 (강제)"""
    secret_path = get_secret_path(bot)
    value = secret_path.read_text().strip()
    _audit("load_secret", bot, str(secret_path), True, f"len={len(value)}")
    return value

def load_profile_config(profile: str) -> Dict[str, Any]:
    """정본 프로필 설정 YAML 로드 (강제)"""
    import yaml
    config_path = get_profile_config_path(profile)
    data = yaml.safe_load(config_path.read_text()) or {}
    _audit("load_profile_config", profile, str(config_path), True, f"keys={list(data.keys())}")
    return data

# === 강제 게이트: 금지 경로 접근 차단 ===

def forbid_direct_env_access(path: str, caller: str = "") -> None:
    """직접 .env 접근 시도 시 예외 발생"""
    p = Path(path)
    for pattern in FORBIDDEN_PATTERNS:
        if p.match(pattern.replace("*", "")):
            _audit("FORBIDDEN_ACCESS", "unknown", path, False, f"caller={caller} pattern={pattern}")
            raise PermissionError(
                f"직접 환경 파일 접근 금지: {path}\n"
                f"정본 로더 사용: from scripts.canonical_loader import load_env\n"
                f"정본 경로: {CANONICAL['env']}/{{profile}}..env"
            )

# === 검증 유틸 ===

def verify_all_canonical() -> Dict[str, Any]:
    """모든 정본 경로 존재 여부 검증"""
    results = {}
    for kind, base in CANONICAL.items():
        if kind == "env":
            for p in base.glob("*..env"):
                results[f"env:{p.stem[:-2]}"] = {"path": str(p), "exists": p.exists(), "hash": _hash_file(p)}
        elif kind == "secret":
            for p in base.glob("*.secret"):
                results[f"secret:{p.stem}"] = {"path": str(p), "exists": p.exists()}
        elif kind == "state_db":
            for p in base.glob("*/state.db"):
                profile = p.parent.name
                results[f"state_db:{profile}"] = {"path": str(p), "exists": p.exists()}
        elif kind == "profile_config":
            for p in base.glob("*.yaml"):
                results[f"config:{p.stem}"] = {"path": str(p), "exists": p.exists()}
    return results

def audit_summary(limit: int = 50) -> list:
    """최근 감사 로그 요약"""
    if not AUDIT_LOG.exists():
        return []
    lines = AUDIT_LOG.read_text().strip().splitlines()
    return [json.loads(l) for l in lines[-limit:]]

# === 편의: 기존 코드 마이그레이션용 ===

def migrate_from_legacy(profile: str) -> Dict[str, bool]:
    """레거시 경로에서 정본으로 마이그레이션 검증"""
    results = {}
    legacy_env = HERMES_HOME / "profiles" / profile / ".env"
    canonical_env = get_env_path(profile)
    
    if legacy_env.exists():
        legacy_hash = _hash_file(legacy_env)
        canonical_hash = _hash_file(canonical_env)
        results["env_match"] = (legacy_hash == canonical_hash)
        if not results["env_match"]:
            _audit("MIGRATION_MISMATCH", profile, str(legacy_env), False, 
                   f"legacy_hash={legacy_hash} canonical_hash={canonical_hash}")
    else:
        results["env_match"] = True
    
    return results


if __name__ == "__main__":
    # 셀프 테스트
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "verify":
        print(json.dumps(verify_all_canonical(), indent=2, ensure_ascii=False))
    elif len(sys.argv) > 2 and sys.argv[1] == "load_env":
        print(load_env(sys.argv[2], sys.argv[3]) or "NOT_FOUND")
    else:
        print("Usage: python canonical_loader.py verify|load_env <profile> <key>")
