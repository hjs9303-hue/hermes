#!/usr/bin/env python3
"""
Nous OAuth 자동 동기화 스크립트
- Hermes auth.json의 Nous 토큰을 llm-proxy.env에 자동 반영
- 토큰이 만료되었거나 불일치하면 자동으로 업데이트
- Usage: python3 sync_nous_auth_to_llm_proxy.py [--dry-run]
"""

import json
import os
import sys
import re
from pathlib import Path
from datetime import datetime, timezone, timedelta

# 정본 경로 (hermes_canonical_paths 모듈에서 가져옴)
from hermes_canonical_paths import (
    HERMES_HOME,
    LLM_PROXY_ENV,
    AUTH_JSON,
    PROVIDERS_YAML,
)

def load_nous_token(auth_path: Path) -> tuple[str | None, str | None, str | None]:
    """auth.json에서 Nous 토큰, 만료시간, 에러 상태 로드"""
    if not auth_path.exists():
        return None, None, "auth.json not found"
    try:
        data = json.load(open(auth_path))
        nous = data.get("providers", {}).get("nous", {})
        token = nous.get("access_token", "")
        expires = nous.get("expires_at", "")
        error = nous.get("last_auth_error")
        if error and isinstance(error, dict):
            error = error.get("code", str(error))
        return token or None, expires or None, error
    except Exception as e:
        return None, None, f"parse error: {e}"

def extract_hermes_nous_keys(env_path: Path) -> tuple[str | None, str | None]:
    """llm-proxy.env에서 HERMES_NOUS_KEYS 라인 추출"""
    if not env_path.exists():
        return None, None
    content = env_path.read_text()
    match = re.search(r'^HERMES_NOUS_KEYS=(.+)$', content, re.MULTILINE)
    if match:
        return match.group(1).strip(), match.group(0)
    return None, None

def is_token_expired(expires_at: str | None) -> bool:
    """만료 여부 확인"""
    if not expires_at:
        return True
    try:
        exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        return datetime.now(timezone.utc) >= exp
    except Exception:
        return True

def is_token_expiring_soon(expires_at: str | None, skew_seconds: int = 1800) -> bool:
    """만료 임박 여부 확인 (기본 30분 전 선제 갱신)"""
    if not expires_at:
        return True
    try:
        exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        return datetime.now(timezone.utc) >= exp - timedelta(seconds=skew_seconds)
    except Exception:
        return True

def sync(dry_run: bool = False) -> bool:
    """동기화 실행"""
    token, expires, error = load_nous_token(AUTH_JSON)
    existing_keys, raw_line = extract_hermes_nous_keys(LLM_PROXY_ENV)

    # 토큰이 없거나 만료/임박/에러 상태
    needs_update = False
    reason = []
    if not token:
        reason.append("no token in auth.json")
    if is_token_expired(expires):
        reason.append(f"token expired at {expires}")
    elif is_token_expiring_soon(expires):
        reason.append(f"token expiring soon at {expires} (proactive refresh)")
    if error:
        reason.append(f"auth error: {error}")
    if existing_keys and token and existing_keys != token:
        reason.append("token mismatch")
    
    if not reason:
        print("[OK] Nous auth and llm-proxy.env are in sync.")
        return True

    print(f"[SYNC] Reasons: {', '.join(reason)}")
    if dry_run:
        print("[DRY-RUN] Would update llm-proxy.env with new Nous token.")
        return True

    # llm-proxy.env 업데이트
    content = LLM_PROXY_ENV.read_text()
    new_line = f"HERMES_NOUS_KEYS={token}\n"
    if raw_line:
        content = content.replace(raw_line + "\n", new_line)
    else:
        # 라인이 없으면 파일 끝에 추가
        if not content.endswith("\n"):
            content += "\n"
        content += f"\n# Nous OAuth — auto-synced {datetime.now(timezone.utc).isoformat()}\n"
        content += new_line
    LLM_PROXY_ENV.write_text(content)
    print(f"[UPDATED] llm-proxy.env synced with new Nous token (expires: {expires})")
    return True

if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    ok = sync(dry_run=dry_run)
    sys.exit(0 if ok else 1)
