# Loader Ownership Verification — 2026-08-06

## 핵심 발견
Hermes loader는 `HERMES_HOME` 환경변수가 가리키는 프로필 루트의 실파일을 최우선으로 읽는다.
`~/.hermes/governance/` 등의 글로벌 canonical 심링크는 loader fallback이 아니다.

## 영향
- profile-local governance 실파일이 단순 복사본이 아니라 실제 런타임 소스이다.
- migration drift 정리 시 profile-local 실파일을 무단으로 심링크로 바꾸면 운영 기준 파일이 변경된다.
- 정리 전 반드시 loader 우선순위를 확인하고 hash 비교를 거쳐야 한다.

## 확인 포인트
- `echo $HERMES_HOME`
- `grep -n "SOUL\|constitution\|LANGUAGE_RULES" /home/fred9303/.hermes/hermes-agent/agent/prompt_builder.py`
- profile-local 실파일 hash vs global canonical hash 비교
