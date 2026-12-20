---
유형: area
상태: 완료
검증상태: 검증완료
마지막검증일: 2026-09-06
재검증조건: ["조사지도 구조 변경 시"]
다음행동: ""
근거: ["investigation_map_sync.py", "INDEX.yaml", "MAP.md"]
영향: ["조사지도 drift 제로 상태로 안정화"]
관련조사: ["governance-map", "3-tier-routing-architecture-20260906"]
관련의사결정: []
관련문제사건:
---

## 상태: 완료 (2026-09-06)
## 세션 회고: 조사지도 안정화

## 문제 요약
1. NEW로 등록된 8개 AREA 파일이 상태(`미확인`)로 머물고 INDEX에 `related_skills` 누락
2. `investigation_map_sync.py` regex가 `## 상태:`, `**상태**:`, `- 상태:` 형식을 인식 못해 5+5개 파일의 상태 동기화 누락
3. INDEX에 25개 비표준 status 값 혼재 (`확인됨`, `confirmed`, `fixed`, `active`, `부분확인` 등)
4. `provider-key-management` entry의 status 필드 데이터 손상 (다중 라인 텍스트 잘림)
5. `provider-fallback-path-20260826`과 `model-provider-design-20260905` 간 중복 (3tier가 상위 버전)

## 5Why

### Why 1 (표면): 상태 동기화가 안 됨
새로 등록된 8개 파일이 INDEX에서 `미확인`으로 머무름

### Why 2 (직접 원인): regex가 일부 상태 형식 무시
`_STATUS_RE = r'^[ \t>]*상태:[ \t]*(.+)'`는 `**상태**:`, `## 상태:`, `- 상태:`를 인식 못함

### Why 3 (과정 원인): 정규화 규칙이 sync 스크립트에 미흡
`_ALLOWED_STATUSES`에만 의존, 비표준→표준 매핑 로직 없음

### Why 4 (구조 원인): front-matter 미비 + 비표준 상태 사용
174개 AREA 파일이 YAML front-matter 없음, 상태 표현 불규칙
`부분확인`, `확인됨` 등 비표준 값이 INDEX에 직접 저장됨 (validation 없음)

### Why 5 (근본 원인): 자동화가 validation을 건너뜀
`investigation_map_sync.py`가 상태를 읽을 때 정규화 없이 raw값을 비교
INDEX 작성 시 front-matter 필요성이나 상태값 검증이 없음

## 교정

### 1. regex 강화 (investigation_map_sync.py)
```python
# Before: r'^[ \t>]*상태:[ \t]*(.+)'
# After:  r'^[ \t>]*[#>*\s-]*\s*상태\s*[:*]+\s*(.+)'
```

### 2. status 정규화 매핑 추가
```python
_STATUS_NORMALIZE = {
    '확인됨': '확정', 'confirmed': '확정', 'fixed': '완료',
    'resolved': '완료', 'completed': '완료', 'active': '진행중',
    'discovered': '발견됨', '부분확인': '확정', 'partial': '확정',
}
```

### 3. 8개 신규 AREA front-matter 추가
모두 `유형/상태/검증상태/마지막검증일/재검증조건/근거/영향/관련조사/관련문제사건` 필드 포함

### 4. 중복 정리
`model-provider-design-20260905.md` → `폐기`, `3-tier-routing-architecture-20260906.md`로 관계 참조

### 5. MAP.md 갱신
상태 분포, 도메인별 area 수, 자동화 정보(일간 cron) 반영

### 6. 일간 검증 자동화
`investigation-map-verify` cron job (매일 09:00, --verify 모드)

## 재발 방지

- **regex**: `investigation_map_sync.py`의 `_STATUS_RE`는 앞으로 새로운 마크다운 형식이 추가되면 자동으로 인식 못할 수 있음. periodic review 필요.
- **status 정규화**: 새로운 비표준 status가 INDEX에 들어오면 `_STATUS_NORMALIZE`에 추가해야 함. weekly 리뷰 권장.
- **front-matter**: AREA 파일 생성 시 front-matter 템플릿 자동 삽입하는 스크립트 필요.

## 5년 구조 평가

- `investigation_map_sync.py`의 repair 모드가 자동으로 orphan 등록 + status 동기화 → 5년 뒤에도 구조 분열 방지
- 일간 verify cron으로 drift 실시간 감지 → 수동 검토 의존도 제거
- YAML front-matter 표준화 → 검색 인덱스 재생성 시 일관성 유지
- **잔여 리스크**: 174개 파일이 아직 front-matter 없음 → 추후 drift 가능성. front-matter 자동 삽입 스크립트 필요.
