---
name: api-route-scan
description: N100 전팀 공용 0토큰 웹경로·API 스키마 검사기(/watch, /study, /shift, /invest 404/401 미개통 및 JSON 스키마 오류 탐지).
---

# api-route-scan (전팀 공용 표준 · 웹경로·API 2종)

## 실행 명령
- 빠른 점검: `python3 ~/.hermes/scripts/api_route_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/api_route_scan.py --json`

## 탐지 패턴
1) `route_404_or_401` — `/watch`, `/study`, `/shift`, `/invest` 및 4대 앱 경로 404/401 미개통 탐지
2) `api_json_schema_error` — 대시보드 JSON 엔드포인트 응답 파싱·스키마 오류 탐지
