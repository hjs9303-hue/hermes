# 조사지도 상태 정규화 및 재발 방지

> 상태: 확정
> 작성일: 2026-09-02
> 기반: session-retro-20260902, investigation-map-status-normalization-20260902

---

## 1. 핵심 원인

조사지도 비용이 반복해서 증가한 근본 원인은 **"데이터만 정리하고 쓰는 경로는 그대로 둬서 다음 세션에서 다시 비표준 status가 쌓이는 것"**이었다.

- facts DB 292건 전체가 `unverified` 상태였고, INDEX 216개 영역이 `unknown`이었다.
- register()만 정규화하고 update()/expire()/cache 경로는 그대로였다.
- `investigation_map_sync.py` regex가 `> 상태:` blockquote를 읽지 못해 1개 area가 `unknown`으로 남았다.
- INDEX.yaml에 SSOT 참조가 없어서 다음 세션이 위치 기반으로 추론했다.

## 2. 교정 내용

1. **모든 쓰기 경로에 `_normalize_status()` 적용**
   - `investigation_lookup.py`: register(), update()
   - `investigation_map_tool.py`: `_cache_search_hits()`, `_cache_knowledge_result()`
   - 앞으로 저장되는 모든 status는 영어 정규값으로 들어간다.

2. **investigation_map_sync.py regex 개선**
   - `_STATUS_RE`가 `> 상태:` blockquote를 읽도록 변경.
   - `_ALLOWED_STATUSES`에 영어 정규값 추가.
   - list/dict 양쪽 INDEX areas 지원.

3. **INDEX.yaml SSOT 참조 추가**
   - 상단에 L1/L2/L3/런타임 경로를 명시.

4. **systemd service에 `investigation_map_sync.py` 추가**
   - 매일 02:00에 자동으로 INDEX↔AREA status drift 정리.

5. **INDEX.yaml 복원 및 61개 status 업데이트**
   - git checkout으로 손상된 INDEX.yaml 복원.
   - `investigation_map_sync.py summary`로 61개 status를 AREA 파일과 일치시킴.
   - `unknown` 0개, `in sync` 확인.

## 3. 재발 방지

- **쓰는 경로 자체 정규화**: register/update/cache 3곳 모두 `_normalize_status()` 적용.
- **자동 sync**: L3 timer가 매일 INDEX↔AREA drift 정리.
- **정본 복원**: INDEX.yaml은 git 정본이므로 손상 시 checkout으로 복원 가능.
- **실행 경로 검증**: `investigation_lookup.py search`, facts DB 조회, systemd timer 상태 확인.

## 4. 검증 결과

- facts DB: `confirmed 271, verified 9, active 5, completed 4, discovered 2, deprecated 1`. `unverified=0`, `확인=0`.
- INDEX ↔ AREA: `in sync`, `unknown=0`.
- `investigation_lookup.py search gateway`: 정상 52 hits.
- L3 timer: active, 다음 실행 2026-09-03 02:00.

## 5. 5년 유지보수 가능성

- 최소 부품 원칙: 스크립트 3개 + systemd service 1개만으로 동작.
- 중복 계층 추가 없음: 기존 구조에 정규화만 추가.
- 정본은 git + INDEX.yaml + AREA/*.md 3가지가 일치.
- 규칙 변경 없이 코드만 변경: 향후 규칙·스킬·연결 부족 문제 없음.
