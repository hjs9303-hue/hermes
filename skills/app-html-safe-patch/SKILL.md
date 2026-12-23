---
name: app-html-safe-patch
description: 4대 앱(music/study/shift/invest) HTML·모듈 패치 전 백업, 모듈 정본 일치 확인, HTTP 200·JS 문법 검사를 한 세트로 묶은 안전 패치 스킬.
---

# app-html-safe-patch (4대 앱 안전 패치)

## 언제 쓰나
- `music.html`, `study.html`, `shift.html`, `invest.html` 또는 각 앱 모듈 JS/CSS를 수정할 때.

## 필수 순서
1. 패치 전 `~/.hermes/archive/bak_2026-12/`에 원본 백업 저장.
2. 모듈 정본(`*_src/` 등)과 라이브 HTML이 어긋나 있으면 **임의 덮어쓰기 금지** — 먼저 재조각/동기화 티켓으로 분리 (`261222-MUSIC-RESYNC1` 방식).
3. 패치 후 반드시:
   - 대상 HTML 파일 크기 급감/손상 여부 확인 (`meta_loop_app_qa.py` 심층 프로브)
   - JS 변경 시 문법 검사 통과
   - 로컬 `:8082/<app>.html` HTTP 200 확인
4. 이상 발생 시 백업본으로 즉시 복구 후 원인 보고.

## 연계 검수 (runtime-verify-no-silent-fail)
- HTML/JS/백엔드 패치 후 대상 앱 API와 실제 실행 환경(`venv`)에서 1회 호출 `rc=0` 및 HTTP `200`을 확인한다.
