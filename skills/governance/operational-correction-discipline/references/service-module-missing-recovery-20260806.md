# 2026-08-06 Service Module Missing Recovery

## 이번 세션에서 확정된 패턴

### hermes-llm-proxy.service 반복 실패 → 모듈 부재 복구
- 증상: `Error loading ASGI app. Could not import module "llm_proxy"`
- 원인: `/home/fred9303/.hermes/scripts/llm_proxy.py` 삭제/이동 (의도 기록 없음)
- 백업 위치: `/home/fred9303/.hermes/profiles/jiwoo_hermes_bot/backups/llm_proxy_broken_20260803_120034.py`
- 복구: `install -m 755 <백업> /home/fred9303/.hermes/scripts/llm_proxy.py`
- 추가 오류: 백업본에 `asyncio` import 누락 → `import os, sys, json, time, logging, hashlib, asyncio` 패치
- 검증: `systemctl --user daemon-reload && restart && is-active && status`
- 결과: active (running), reality-gate-refresh PASS

### read_file Binary 오류
- 증상: UTF-8 텍스트 파일에 대해 `read_file`이 `Binary file` 오류
- 확인: `file` 명령으로 UTF-8 text 확인 → 도구 encoding detection 문제
- 우회: `terminal` + `sed`/`cat` 사용
- 분류: INC-20260806_read_file-encoding (별도 인시던트)

## 교정 규칙
1. 서비스 모듈 파일 부재 시 먼저 `find`로 전체 시스템 검색
2. 백업본 발견시 복원 전 백업본 자체 구문 검증
3. 복원 후 import 오류 추가 패치 가능성 확인
4. systemd 서비스 재시작 전 daemon-reload 필수
