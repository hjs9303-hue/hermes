---
name: sec-bug-scan
description: N100 전팀 공용 0토큰 보안·연결 검사기(네이버 카페·유튜브·구글 토큰/쿠키 만료 및 401/403 징후, .env/secrets 권한 노출, 대시보드 외부 포트 인증 누락, 브리지/Tailscale SSL 타임아웃 탐지).
---

# sec-bug-scan (전팀 공용 표준 · 보안·연결 5종)

## 실행 명령
- 빠른 점검: `python3 ~/.hermes/scripts/sec_bug_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/sec_bug_scan.py --json`

## 탐지 패턴
1) `naver_yt_cookie_expiry` — 네이버 카페·유튜브·구글 토큰/쿠키 만료 임박 징후(비밀값 비노출)
2) `auth_401_403_signs` — 최근 로그 및 인증 상태의 401/403 인증 실패 징후
3) `env_secrets_perm_exposed` — `.env` / `secrets/` 권한 과다 노출(group/other 접근 허용)
4) `dashboard_external_auth_missing` — 대시보드 외부 포트(0.0.0.0:8082/8083) 인증 설정 누락
5) `bridge_tailscale_ssl_timeout` — 브리지/Tailscale SSL 타임아웃 연속 실패 징후
