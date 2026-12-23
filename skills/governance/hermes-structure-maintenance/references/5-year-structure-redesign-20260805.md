# 5-Year Structure Redesign Learnings (2026-08-05)

## 실증 문제
- `profiles/jiwoo_hermes_bot/scripts`가 3-hop(`→ profiles/shared/scripts → global/scripts`) 심링크였다.
- `거버넌스/RULE/`이 디렉토리 심링크로 깨졌다가 개별 파일 심링크 89개로 복구하는 과정에서 불필요한 삭제/재생성이 발생했다.
- `런타임/레지스트리/레지스트리.yaml`이 `SSOT_REGISTRY.yaml` 중복 심링크였다.
- 글로벌 `~/.hermes/skills/`는 카테고리 하위 디렉토리에 `SKILL.md`가 들어있어 단순 `*/SKILL.md` 글로브로 스킬을 찾으면 0개가 나오는 오탐이 있었다.

## 교정 패턴
- scripts 심링크는 최대 1-hop으로 단순화한다. profile/scripts → global/scripts 직접 연결.
- 디렉토리 심링크는 children이 실제 파일이면 쓰지 말고, 글로벌 디렉토리 내부 파일들을 개별 심링크로 연결한다.
- 중복 레지스트리 심링크는 삭제한다. `레지스트리.yaml` → `SSOT_REGISTRY.yaml` 같은 alias는 제거한다.
- 스킬 디렉토리 스캔은 `rglob('SKILL.md')`로 대체해야 한다. 단순 `glob('*/SKILL.md')`는 category 하위에서 실패한다.
- skill_promotion_gate / 스킬-refs reference 스캔도 동일하게 `rglob`으로 스킬을 열거해야 일관성이 생긴다.

## 재발 방지 규칙
1. 심링크 depth는 1-hop을 기본으로 한다. 2-hop 이상은 사전 승인 필요.
2. 디렉토리 심링크를 만들기 전에 target 내부 파일 목록을 실제로 확인한다.
3. 스킬/문서 검색 시 경로 글로브 패턴은 실제 디렉토리 구조로 검증한 뒤 사용한다.
4. 변경 전 `symlink_backup_<date>.json`으로 심링크 상태를 백업한다.
5. 구조 변경 후 7-point structural check + runtime_verification_runner.py all로 검증한다.

## 검증 증거
- structural checks 7/7 PASS
- cron-scripts: 절대경로 0건
- 스킬-refs: 4개 unreferenced 정상
- runtime_verification_runner.py all: pre PASS, duplicate PASS, ownership 정상동작
- skill_promotion_gate: blocked>0 정상, rc=1 expected
