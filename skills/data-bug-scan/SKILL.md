---
name: data-bug-scan
description: N100 전팀 공용 0토큰 데이터 품질 검사기(공부앱 비대상 과목·OCR 0자·정답 누락/중복, 투자앱 변수 바인딩 중복·0점 vs 미집계 혼동·12일+ 옛 차트/소표본·중복 자산 카드, data/ 0바이트 파일 탐지).
---

# data-bug-scan (전팀 공용 표준 · 데이터 품질 5종)

## 실행 명령
- 빠른 점검: `python3 ~/.hermes/scripts/data_bug_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/data_bug_scan.py --json`

## 탐지 패턴
1) `study_off_scope_subject` — 공부앱 비대상 과목(`산안산기`·`플랜` 등) 혼입
2) `study_ocr_zero_chars` / `study_answer_missing_or_dup` — 이미지 PDF OCR 0자 누락, 문제 정답 누락·중복
3) `invest_dup_ticker_values` / `invest_dup_asset_card` — 투자앱 변수 바인딩 중복(`SOXL`=`XLK` 동일 수치), 중복 자산 카드
4) `invest_zero_vs_uncollected` / `invest_stale_chart_or_small_sample` — 미수신(`0점`) vs `미집계(-)` 혼동, 12일+ 옛 차트·소표본 통계 착시
5) `zero_byte_data_file` — `data/` 내 0바이트 비정상 파일
