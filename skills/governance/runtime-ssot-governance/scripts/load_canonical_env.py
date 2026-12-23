#!/usr/bin/env python3
"""
크론/독립 스크립트용 정본 환경 로더
이 파일을 import하면 정본 경로에서 환경변수 로드됨

사용법:
    # 스크립트 최상단에 배치 (가장 먼저 실행)
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from load_canonical_env import load_canonical_env
    load_canonical_env("jiwoo_investing_bot")
    
    # 이후 os.environ.get() 사용 시 정본 값 보장
"""
import sys
from pathlib import Path

# canonical_loader 강제 사용
sys.path.insert(0, str(Path(__file__).parent))
from canonical_loader import load_env, CANONICAL


# 현재 프로필 결정 (인자 또는 환경변수)
def get_profile():
    import os
    if len(sys.argv) > 1 and not sys.argv[1].startswith('-'):
        return sys.argv[1]
    return os.environ.get("HERMES_PROFILE", "jiwoo_hermes_bot")


# 정본 환경 로드 함수
def load_canonical_env(profile: str = None):
    if profile is None:
        profile = get_profile()
    for key in CANONICAL.get("required_keys", []):
        value = load_env(profile, key)
        if value:
            import os
            os.environ[key] = value

    # 프로필별 추가 키도 로드 (정본 ..env에서 전체 로드)
    env_path = Path(CANONICAL["env"]) / f"{profile}..env"
    if env_path.exists():
        from dotenv import load_dotenv
        load_dotenv(env_path, override=True)

    print(f"[canonical_env] loaded profile={profile}", file=sys.stderr)


# 직접 실행 시
if __name__ == "__main__":
    load_canonical_env()