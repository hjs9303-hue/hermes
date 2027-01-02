#!/usr/bin/env python3
"""SSOT 심링크 드리프트 검증. 진짜 어긋나면 1, 정상이면 0.

2026-12-13 키링 재작성. 이전 판(8/28)은 기대 경로가 실제 레이아웃과 달라
매일 191줄 오탐을 내며 4일간 늘 실패했다(그래서 진짜 드리프트를 못 잡음).
지금은 "깨진 심링크 0" + "공유 정본 파일이 정본 위치를 가리킴" 두 가지만 본다.
"""
from pathlib import Path
import sys

HOME = Path('/home/fred9303/.hermes')
PROFILES = HOME / 'profiles'
# governance/runtime/shared 는 프로필이 아니다.
# antigravity 4종·codex·verify_bot 은 의도적 비활성(2026-12-12 봇 health 기준)이라
# 레이아웃 검사 대상에서 뺀다. 되살릴 때는 ACTIVE 에 넣으면 된다.
SKIP = {'governance', 'runtime', 'shared'}
RETIRED = {
    'hermes_antigravity_bot', 'hermes_antigravity2_bot', 'hermes_antigravity3_bot',
    'hermes_antigravity4_bot', 'hermes_codex_bot', 'verify_bot',
}

# 프로필에 있으면 반드시 이 정본을 가리켜야 하는 공유 파일
SHARED = {
    'SESSION_RESUME.md': HOME / 'governance/SESSION_RESUME.md',
    'LANGUAGE_RULES.md': HOME / 'governance/RULE/HERMES_LANGUAGE_RULES.md',
    'telegram_channels.json': HOME / 'governance/templates/telegram_channels.json',
    '.hermes.md': PROFILES / 'shared/.hermes.md',
}
QUARANTINE = HOME / 'runtime/quarantine'
ENV_DIRS = (HOME / 'runtime/config/bots', HOME / 'runtime/config/profiles')


def provisioned():
    for d in sorted(PROFILES.iterdir()):
        if (d.is_dir() and d.name not in SKIP and d.name not in RETIRED
                and (d / '.env').exists()):
            yield d


def main():
    fails, warns = [], []

    for base in provisioned():
        bot = base.name

        # 1) 깨진 심링크 (프로필 루트 + 한 단계 아래)
        for link in list(base.glob('*')) + list(base.glob('*/*')):
            if link.is_symlink() and not link.exists():
                fails.append(f'{bot}: 깨진 심링크 {link.relative_to(base)} -> {link.readlink()}')

        # 2) .env 는 정본 env 디렉터리 안을 가리켜야 함
        env = base / '.env'
        if env.is_symlink():
            tgt = env.resolve()
            if not any(str(tgt).startswith(str(d)) for d in ENV_DIRS):
                fails.append(f'{bot}/.env: 정본 env 디렉터리 밖을 가리킴 ({tgt})')

        # 3) 공유 정본 파일
        for name, expected in SHARED.items():
            p = base / name
            if not p.exists():
                fails.append(f'{bot}/{name}: 없음')
            elif not p.is_symlink():
                fails.append(f'{bot}/{name}: 심링크가 아니라 실파일')
            elif p.resolve() != expected.resolve():
                fails.append(f'{bot}/{name}: {p.resolve()} (정본 {expected.resolve()})')

        # 3b) SOUL.md: 2027-01-01 통합 스텁(실파일) 허용 — 심링크면 정본 확인
        soul = base / 'SOUL.md'
        if not soul.exists():
            fails.append(f'{bot}/SOUL.md: 없음')
        elif soul.is_symlink():
            _exp = (HOME / 'governance/SOUL_COMMON.md').resolve()
            if soul.resolve() != _exp:
                fails.append(f'{bot}/SOUL.md: {soul.resolve()} (정본 {_exp})')
        elif soul.stat().st_size < 100:
            fails.append(f'{bot}/SOUL.md: 실파일이 비어 있음')
        else:
            warns.append(f'{bot}/SOUL.md: 실파일(프로필 스텁)')

        # 4) quarantine
        q = base / 'quarantine'
        if q.exists() and q.is_symlink() and q.resolve() != QUARANTINE.resolve():
            fails.append(f'{bot}/quarantine: {q.resolve()} (정본 {QUARANTINE.resolve()})')

        # 5) MEMORY.md 는 심링크이고 대상이 존재해야 함 (프로필별 위치는 허용)
        mem = base / 'MEMORY.md'
        if not mem.exists():
            fails.append(f'{bot}/MEMORY.md: 없음')
        elif not mem.is_symlink():
            warns.append(f'{bot}/MEMORY.md: 실파일 (프로필 로컬)')

    for w in warns:
        print(f'참고: {w}')
    if fails:
        for f in fails:
            print(f'실패: {f}')
        return 1
    n = len(list(provisioned()))
    print(f'정상: 심링크 드리프트 없음 ({n} profiles)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
