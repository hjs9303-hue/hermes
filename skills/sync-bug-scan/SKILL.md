---
name: sync-bug-scan
description: N100 전팀 공용 0토큰 동기화 검사기(CORE.md ↔ paths_contract.json SHA 드리프트, CORE-049 4TB 백업 core·immich·shared 누락, 제미나이함 빈 문서, 굿노트 PDF ↔ 공부앱 미반영, 수집분 ↔ 투자앱 반영 끊김 탐지).
---

# sync-bug-scan (전팀 공용 표준 · 동기화 5종)

## 실행 명령
- 빠른 점검: `python3 ~/.hermes/scripts/sync_bug_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/sync_bug_scan.py --json`

## 탐지 패턴
1) `core_contract_sha_drift` — `CORE.md` ↔ `state/paths_contract.json` SHA256 드리프트
2) `backup_4tb_timeout_or_missing` — `CORE-049` 4TB 백업(`core`·`immich`·`shared`) 최근 실행/누락
3) `gemini_box_empty_doc` — 제미나이함 `size<=3` 빈 문서
4) `goodnotes_study_unsynced` — 굿노트 PDF(NAS) ↔ 공부앱 반영 수 및 데이터 괴리
5) `invest_collector_sync_gap` — 카페·유튜브·뉴스 수집분 ↔ 투자앱 반영 끊김
