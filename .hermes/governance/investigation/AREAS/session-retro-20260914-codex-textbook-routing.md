# Codex 교재·PDF 세션 원점 회고

상태: 완료
기준일: 2026-09-14
범위: YouTube 교재 생성, PDF 레이아웃, Anthropic 경제 보고서, Codex 파일 전달

## 확인된 사실

- 교재 원본은 `governance/knowledge/YOUTUBE/YW2Sp5BYAUs.md`에 보존되어 있다.
- 원본 파일은 3,288바이트이며, 초기 교재 생성기는 외부 모델 인증·프록시 대기 문제로 정본 완료 증거를 만들지 못했다.
- 그 상태에서 수동 재작성한 교재와 PDF를 전달했으므로, 내용 근거와 별개로 `textbook_builder.py` 완료 판정은 부족했다.
- PDF 변환기는 `scripts/knowledge_base/textbook_pdf.py`와 `knowledge/textbooks/textbook-print.css`로 공통화했고, 문단·제목·표·목록 페이지 분할 규칙을 실제 PDF 이미지로 확인했다.
- 공통 `hermes send`는 대상 프로필을 명시하지 않아 supervisor로 잘못 전송되었다. 재시도 과정에서 jiwoo 메인 봇으로도 잘못 전송되었다.
- `session_close_report.py`는 `--help`를 옵션으로 처리하지 않아 잘못된 이름의 종료 보고서를 생성했다. 인자 가드를 추가했다.
- 프로필별 Telegram 신원 조회 결과 Codex는 `@hermes_jiwoo_codex_bot`, Dispatch는 `@dispatch_hermes_bot`으로 분리되어 있었다.

## 5WHY

1. 다른 봇으로 파일이 전송되었다.
2. 파일 전송에서 원본 대화의 프로필이 아니라 공통 CLI 기본 라우팅을 사용했다.
3. 공통 발송 경로에 대상 프로필 필수값과 신원 확인 게이트가 없었다.
4. 전달 스킬에 특정 봇을 하드코딩했으며, 파일 발송을 응답 생성과 별도 계약으로 정의하지 않았다.
5. 봇 채널 디렉터리·프로필 신원·발송 권한을 하나의 실행 전 검증으로 묶은 정본 연결이 부족했다.

## 최소 교정

- YouTube 전달 스킬에서 특정 봇 하드코딩을 제거하고 원본 프로필 동일 전송을 강제했다.
- Dispatch는 알림 전용, 사용자 파일은 원본 프로필 전용으로 분리했다.
- 전송 전 `get_me()` 기반 bot ID·username 확인과 프로필 불일치 시 전송 중단 규칙을 추가했다.
- 정본 빌더 검증·PDF 생성·파일 경로를 모두 확인하기 전 완료 보고 금지 규칙을 추가했다.
- PDF 렌더러와 인쇄 CSS를 공통 진입점으로 연결하고 테스트를 4개로 확장했다.
- 세션 종료 도구는 옵션 인자를 먼저 검증하고, 종료 보고서 파일명을 임의 문자열로 만들지 않도록 보완했다.

## 남은 위험

- 공통 `hermes send` 자체의 프로필 필수 라우팅 게이트는 아직 교정하지 않았다. 따라서 이후 직접 CLI를 사용할 때는 원본 프로필 전용 발송 경로를 사용해야 한다.
- Codex와 Dispatch의 역할은 분리됐지만, 동일한 Telegram 채팅 ID를 사용할 수 있으므로 채팅 ID만으로 대상 봇을 판정하면 안 된다.
- 현재 교재 표본은 수동 재작성본이므로 정본 빌더의 외부 모델 성공과 원본 완전성 검증 전까지는 검토본으로 취급해야 한다.
- 메타루프 실행 결과 크론 건강 점수는 87.5/100으로 FAIL이었고 런타임 경로 검증은 PASS였다. 이는 이번 교재 작업과 별개의 기존 크론 유지보수 백로그다.
- 조사 지도 동기화 후 AREA 문서 상태와 DB 우선 상태 사이에 39건의 기존 상태 차이가 남았다. 자동 삭제하지 않고 다음 조사 대상으로 보존한다.

## 5년 유지 판단

A4·CSS·Pandoc·WeasyPrint 조합과 파일 기반 신원 확인은 장기 유지 가능성이 높다. 반면 특정 봇 이름, 공통 환경변수, CLI 기본값에 의존하는 전달 방식은 유지 대상이 아니다. 앞으로는 원본 프로필 → 실제 bot ID 확인 → 파일 전송 결과의 세 증거를 함께 저장해야 한다.

## 증거

- `knowledge/textbooks/general/YW2Sp5BYAUs.pdf`
- `scripts/knowledge_base/textbook_pdf.py`
- `knowledge/textbooks/textbook-print.css`
- `scripts/knowledge_base/test_textbook_pipeline.py`
- `knowledge/reports/anthropic-economic-scenarios-analysis.pdf`
