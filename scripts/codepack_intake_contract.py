#!/usr/bin/env python3
"""DEPRECATED 호환 wrapper — 261228 코드팩 자동수거 1원화(단일 정본).

정본(canonical): ~/.hermes/scripts/intake_contract.py
  - 실제 호출자(drive_box_0token_sync.sh)가 import하는 09:00 파일.
  - 261228 5MAPS(map2)·WIRE-2FIX(trusted_scope_gate Scope 어댑터) 배선이 들어 있는 최신 정본.
  - 이 파일(09:02 r83 사본, sha256 190dd3ac…)은 같은 내용의 중복본이었다.

261228 슬롯2 조치(delete=0 정책):
  - 중복 로직 삭제 대신 이 파일은 정본의 심볼을 그대로 재export만 한다(단일 정본 = intake_contract.py).
  - 새 코드는 `import intake_contract` 를 직접 쓸 것. 이 모듈은 기존 import 호환용으로만 남긴다.
  - 수정 전 원본: ~/.hermes/backups/pickle_1/261228_slot2_codepack_unify/codepack_intake_contract.py.before
"""
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)

import intake_contract as _canonical  # noqa: E402

DEPRECATED = True
CANONICAL_MODULE = "intake_contract"
CANONICAL_FILE = os.path.join(_here, "intake_contract.py")

# 정본의 모든 심볼(공개 API + 내부 헬퍼)을 그대로 재export — 기존 호출자 동작 100% 동일.
for _name in dir(_canonical):
    if not _name.startswith("__"):
        globals().setdefault(_name, getattr(_canonical, _name))

__all__ = [n for n in dir(_canonical) if not n.startswith("_")]


def __getattr__(name):
    """정본 intake_contract 에서 지연 조회(향후 추가 심볼도 그대로 통과)."""
    return getattr(_canonical, name)


def __dir__():
    return sorted(set(globals()) | set(dir(_canonical)))
