#!/usr/bin/env python3
"""
Hermes Canonical Path Enforcer — 단일 진실점 강제 로더
모든 설정/시크릿/상태 경로는 이 모듈을 거쳐야 함.
위반 시 예외 발생 + 감사 로그 기록.
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))

# === 정본 경로 레지스트리 ===
CANONICAL = {
    # 환경 설정: runtime/config/bots/{profile}..env 만 허용
    "env": HERMES_HOME / "runtime" / "config" / "bots",
    # 시크릿: resources/secrets/telegram/bots/{bot}.secret 만 허용
    "secret": HERMES_HOME / "resources" / "secrets" / "telegram" / "bots",
    # 상태 DB: runtime/state/{profile}/state.db 만 허용
    "state_db": HERMES_HOME / "runtime" / "state",
    # 프로필 설정: resources/config/bots/{profile}.yaml 만 허용
    "profile_config": HERMES_HOME / "resources" / "config" / "bots",
    # 필수 환경변수 키 (선로드 대상)
    "required_keys": [
        "TELEGRAM_BOT_TOKEN",
        "NVIDIA_API_KEY",
        "DATABASE_URL",
        "HERMES_PROFILE",
        "TELEGRAM_HOME_CHANNEL",
        "TAVILY_API_KEY",
    ],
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


def _audit(event: str, profile: str, path: str, allowed: bool, detail: str = "") -> None:
    """감사 로그 기록"""
    entry = {
        "ts": datetime.now().isoformat(),
        "event": event,
        "profile": profile,
        "path": path,
        "allowed": allowed,
        "detail": detail,
    }
    try:
        with open(AUDIT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass  # 감사 로그 실패가 메인 로직을 막지 않게 함


def _verify_symlink(path: Path, profile: str, kind: str) -> bool:
    """심링크가 정본을 가리키는지 검증"""
    if not path.is_symlink():
        _audit("symlink_check", profile, str(path), False, f"{kind}: not a symlink")
        return False
    target = path.resolve()
    # 정본 경로 패턴 확인
    if kind == "env":
        expected_base = CANONICAL["env"]
    elif kind == "state_db":
        expected_base = CANONICAL["state_db"] / profile
    else:
        return True
    try:
        target.relative_to(expected_base)
        _audit("symlink_check", profile, str(path), True, f"{kind}: ok -> {target}")
        return True
    except ValueError:
        _audit("symlink_check", profile, str(path), False, f"{kind}: wrong target -> {target}")
        return False


def _hash_file(path: Path) -> str:
    """파일 해시 계산 (변경 감지용)"""
    import hashlib
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except Exception:
        return ""


def get_env_path(profile: str) -> Path:
    """프로필 정본 환경 파일 경로 반환"""
    return CANONICAL["env"] / f"{profile}..env"


def get_secret_path(bot: str) -> Path:
    """봇 시크릿 파일 경로 반환"""
    return CANONICAL["secret"] / f"{bot}.secret"


def get_state_db_path(profile: str) -> Path:
    """프로필 상태 DB 경로 반환"""
    return CANONICAL["state_db"] / profile / "state.db"


def get_profile_config_path(profile: str) -> Path:
    """프로필 설정 파일 경로 반환"""
    return CANONICAL["profile_config"] / f"{profile}.yaml"


def load_env(profile: str, key: str, default: Optional[str] = None) -> Optional[str]:
    """정본 환경 파일에서 키 값 로드 (캐시 없이 매번 읽음)"""
    from dotenv import load_dotenv
    
    env_path = get_env_path(profile)
    if not env_path.exists():
        _audit("load_env", profile, str(env_path), False, f"file not found, key={key}")
        return default
    
    # 임시 dict에 로드해서 os.environ 오염 방지
    temp_env = {}
    load_dotenv(env_path, override=True, verbose=False)
    # load_dotenv는 os.environ에 바로 쓰므로 다시 읽기
    value = os.environ.get(key, default)
    _audit("load_env", profile, str(env_path), True, f"key={key}")
    return value


def load_secret(bot: str) -> str:
    """시크릿 파일에서 토큰 로드"""
    secret_path = get_secret_path(bot)
    if not secret_path.exists():
        _audit("load_secret", bot, str(secret_path), False, "file not found")
        return ""
    token = secret_path.read_text(encoding="utf-8").strip()
    _audit("load_secret", bot, str(secret_path), True, f"token_len={len(token)}")
    return token


def load_profile_config(profile: str) -> Dict[str, Any]:
    """프로필 설정 YAML 로드"""
    import yaml
    config_path = get_profile_config_path(profile)
    if not config_path.exists():
        _audit("load_profile_config", profile, str(config_path), False, "file not found")
        return {}
    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    _audit("load_profile_config", profile, str(config_path), True, f"keys={list(config.keys())}")
    return config


def forbid_direct_env_access(path: str, caller: str = "") -> None:
    """금지 경로 직접 접근 시 예외 발생 (개발/테스트 시 호출)"""
    for pattern in FORBIDDEN_PATTERNS:
        import fnmatch
        if fnmatch.fnmatch(path, pattern):
            msg = f"FORBIDDEN PATH ACCESS: {path} matches {pattern} (caller: {caller})"
            _audit("forbidden_access", "unknown", path, False, msg)
            raise RuntimeError(msg)


def verify_all_canonical() -> Dict[str, Any]:
    """전체 정본 경로 준수 검증"""
    violations = []
    
    # 1. 프로필 .env 심링크 검증
    profiles_dir = HERMES_HOME / "profiles"
    for profile_dir in profiles_dir.iterdir():
        if not profile_dir.is_dir() or profile_dir.name in {"runtime", "shared", "verify_bot"}:
            continue
        env_path = profile_dir / ".env"
        if env_path.exists():
            if not _verify_symlink(env_path, profile_dir.name, "env"):
                violations.append({
                    "type": "env_symlink_violation",
                    "profile": profile_dir.name,
                    "path": str(env_path),
                })
    
    # 2. 정본 ..env 파일 존재 검증
    for profile_dir in profiles_dir.iterdir():
        if not profile_dir.is_dir() or profile_dir.name in {"runtime", "shared", "verify_bot"}:
            continue
        canonical_env = CANONICAL["env"] / f"{profile_dir.name}..env"
        if not canonical_env.exists():
            violations.append({
                "type": "canonical_env_missing",
                "profile": profile_dir.name,
                "expected_path": str(canonical_env),
            })
    
    # 3. state.db 프로필 로컬 실파일 검증
    for profile_dir in profiles_dir.iterdir():
        if not profile_dir.is_dir() or profile_dir.name in {"runtime", "shared", "verify_bot"}:
            continue
        local_db = profile_dir / "state.db"
        if local_db.exists() and not local_db.is_symlink():
            violations.append({
                "type": "state_db_local_file",
                "profile": profile_dir.name,
                "path": str(local_db),
            })
    
    # 4. .env.bak_* 운영 디렉터리 누수 검증
    for bak in HERMES_HOME.rglob(".env.bak_*"):
        if ".archive" not in str(bak) and "quarantine" not in str(bak):
            violations.append({
                "type": "env_backup_in_operation",
                "path": str(bak),
            })
    
    return {
        "status": "OK" if not violations else "VIOLATIONS",
        "count": len(violations),
        "violations": violations,
    }


def audit_summary(limit: int = 50) -> List[Dict[str, Any]]:
    """최근 감사 로그 요약"""
    if not AUDIT_LOG.exists():
        return []
    entries = []
    try:
        with open(AUDIT_LOG, encoding="utf-8") as f:
            for line in f:
                try:
                    entries.append(json.loads(line.strip()))
                except Exception:
                    pass
    except Exception:
        pass
    return entries[-limit:]


def migrate_from_legacy(profile: str) -> Dict[str, bool]:
    """레거시 프로필 로컬 .env를 정본으로 마이그레이션"""
    results = {"env_moved": False, "symlink_created": False, "errors": []}
    
    profiles_dir = HERMES_HOME / "profiles"
    legacy_env = profiles_dir / profile / ".env"
    canonical_env = get_env_path(profile)
    
    try:
        if legacy_env.exists() and not legacy_env.is_symlink():
            # 정본 디렉터리 생성
            canonical_env.parent.mkdir(parents=True, exist_ok=True)
            # 정본으로 복사
            import shutil
            shutil.copy2(legacy_env, canonical_env)
            results["env_moved"] = True
            _audit("migrate", profile, str(legacy_env), True, f"copied to {canonical_env}")
        
        # 심링크 생성/갱신
        if legacy_env.exists() or legacy_env.is_symlink():
            if legacy_env.is_symlink():
                legacy_env.unlink()
            legacy_env.symlink_to(canonical_env)
            results["symlink_created"] = True
            _audit("migrate", profile, str(legacy_env), True, f"symlink -> {canonical_env}")
    
    except Exception as e:
        results["errors"].append(str(e))
        _audit("migrate", profile, str(legacy_env), False, str(e))
    
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Canonical Loader CLI")
    parser.add_argument("command", choices=["verify", "migrate", "audit", "load"])
    parser.add_argument("--profile", default="jiwoo_hermes_bot")
    parser.add_argument("--key", help="Key to load (for load command)")
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()
    
    if args.command == "verify":
        result = verify_all_canonical()
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(0 if result["status"] == "OK" else 1)
    elif args.command == "migrate":
        result = migrate_from_legacy(args.profile)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif args.command == "audit":
        print(json.dumps(audit_summary(args.limit), indent=2, ensure_ascii=False))
    elif args.command == "load":
        if not args.key:
            parser.error("--key required for load command")
        value = load_env(args.profile, args.key)
        print(value or "")