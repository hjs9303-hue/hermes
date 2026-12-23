# 2026-08-06 LANGUAGE_RULES symlink fix

## 문제
- 모든 봇의 `LANGUAGE_RULES.md` 크기가 동일(`24139 bytes`)했지만 **실제로는 REAL 파일**이었다.
- SSOT로 합쳤어도 각 봇의 파일이 독립적으로 존재하면, 사용자 교정 효과가 다음 세션에서 사라졌다.

## 원인
- 텔레그램 채널 하나에 여러 봇이 연결되어 있다.
- 규칙이 같아도 profile-local 경로에 실 파일이 있으면 **파일 시스템 레벨에서 독립적으로 drift**가 발생한다.
- `shared/LANGUAGE_RULES.md`만 수정해도 각 봇의 파일은 업데이트되지 않는다.

## 실행
1. 모든 봇의 `LANGUAGE_RULES.md`를 `profiles/shared/LANGUAGE_RULES.md` 심링크로 변경
2. 심링크 생성 시 **절대 경로(`shared/LANGUAGE_RULES.md`) 대신 상대 경로(`../shared/LANGUAGE_RULES.md`)** 사용
   - 절대 경로로 생성하면 `<bot>/shared/LANGUAGE_RULES.md`처럼 broken symlink가 됨
3. 변경 후 `readlink -f`로 모든 봇의 resolve 경로가 동일한지 검증

## telegram_router.py 필터 시도/롤백
- `telegram_router.py`에 한국어 후처리 필터를 넣으려고 했으나, **컨텍스트 오염 경고**가 발생
- 라우터 파일은 핵심 경로라 오염 위험이 높아, 필터 추가를 롤백함
- **결론**: 실제 텍스트 필터는 `telegram_sender.py` 같은 상위 발송 레이어에서 분리. 라우터에는 넣지 않는다.

## 검증
- 7개 봇 모두 `profiles/shared/LANGUAGE_RULES.md`로 resolve 확인
- broken symlinks: 0
- `telegram_router.py` 구문 검증 PASS, 필터 잔여 코드 없음

## 교훈
- SSOT 규칙은 파일 내용 같음이 아니라 **심링크 구조**가 핵심이다.
- 텔레그램 공통 채널 환경에서는 규칙 파일이 분산되어 있으면 교정이 전파되지 않는다.
- 핵심 라우터 파일에 필터를 넣는 것보다 상위 발송 레이어에서 분리하는 게 안전하다.
