#!/usr/bin/env python3
"""hermes_secrets — 비밀값을 읽는 유일한 입구.

2026-12-13 피클4 (구조 제안 5번): 스크립트 31개가 `~/.hermes/registry/secrets/*.secret`
를 각자 열어 읽고 있었다. 그 길이 있으면 언젠가 로그에 찍히고, 어느 값이 진짜인지도
갈라진다(실제로 봇 토큰이 두 곳에 다른 값으로 둘 다 살아 있었다).

이 모듈만 비밀 파일을 연다. 정본은 canonical_loader 가 정한 자리이고,
옛 경로(registry)는 정본을 가리키는 링크로만 남긴다. 값은 절대 출력하지 않는다.
"""
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

try:
    from canonical_loader import load_secret as _load_secret  # 정본 경로 강제 로더
except Exception:  # 로더를 못 읽는 환경에서도 일은 계속돼야 한다
    _load_secret = None

REGISTRY = Path.home() / ".hermes" / "registry" / "secrets"


def read(name: str) -> str:
    """비밀값 하나를 문자열로 돌려준다(끝 공백 제거). 없으면 RuntimeError."""
    name = str(name).strip()
    if _load_secret is not None:
        try:
            return _load_secret(name).strip()
        except Exception:
            pass
    p = REGISTRY / f"{name}.secret"
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError(f"비밀값을 읽지 못했습니다: {name}") from exc


def path(name: str) -> Path:
    """값이 아니라 파일 자리만 필요할 때(권한·존재 확인 등)."""
    p = REGISTRY / f"{name}.secret"
    return p


def bridge_token() -> str:
    """피클 브리지 공용 토큰 — 정본은 ~/.hermes/.env 한 곳뿐이다.

    2026-12-16 키링2 (티켓 261216-78): 같은 토큰이 .env 와
    runtime/config/services/pickle_bridge.env 두 곳에 '서로 다른 값'으로
    살아 있어서, 12-15 12:49 에 한쪽만 갈리자 접근과 자동근무가 함께 죽었다.
    이제 이 함수만 .env 를 읽는다. 토큰을 바꿀 때는 .env 한 줄만 고치면 되고
    코드는 손대지 않는다. 못 읽으면 조용히 빈 문자열이 아니라 RuntimeError 를 낸다.
    """
    v = os.environ.get("PICKLE_BRIDGE_TOKEN", "").strip()
    if v:
        return v
    env = Path.home() / ".hermes" / ".env"
    try:
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("PICKLE_BRIDGE_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError as exc:
        raise RuntimeError(f"브리지 토큰을 읽지 못했습니다: {env}") from exc
    raise RuntimeError(f"브리지 토큰이 비어 있습니다: {env} 의 PICKLE_BRIDGE_TOKEN")


def masked(value: str, keep: int = 4) -> str:
    """로그에 남길 때 쓰는 가림판. 앞 keep 글자만 남긴다."""
    v = str(value or "")
    if len(v) <= keep:
        return "*" * len(v)
    return v[:keep] + "*" * (len(v) - keep)


def read_text(relative: str) -> str:
    """secrets 폴더 안의 파일 하나를 통째로 읽는다(여러 토큰이 든 yaml 등).
    값은 절대 출력하지 말 것 — 이 함수도 유일한 입구를 지키기 위해 여기 있다."""
    base = Path.home() / ".hermes" / "resources" / "secrets"
    target = (base / relative).resolve()
    if base.resolve() not in target.parents and target.parent != base.resolve():
        raise RuntimeError(f"secrets 밖은 읽지 않습니다: {relative}")
    return target.read_text(encoding="utf-8")
