# Memory Tree 패턴 도입 설계 (OpenHuman 흡수)

> 현재 Hermes 메모리는 flat JSON 인덱스다.
> 이 문서는 계층+점수+Obsidian 미러 구조로 이전할 수 있는지 검토한 설계이며, 실행은 포함하지 않는다.

---

## 1. 현재 상태

- 메모리 파일: `MEMORY_INDEX.json`, `USER_INDEX.json` 2개
- 정리 방식: flat 텍스트 엔트리, 태그 기반 중복 병합
- 주입 경로: agent/system_prompt → prompt_builder → 세션 컨텍스트
- 제한: 관련성 검색 없음, 계층 없음, 사용자 편집 가능한 정본 없음

---

## 2. 제안 구조

### 2.1 디렉터리 레이아웃
```
memories/
├── index/
│   ├── MEMORY_INDEX.json       # 기존 포맷 유지 (호환)
│   └── TREE_INDEX.json         # 새 계층 인덱스
├── tree/
│   ├── [RULE]/
│   │   ├── HERMES_LANGUAGE_RULES.md
│   │   └── SKILL_OPERATION_RULES_8.md
│   ├── [ENV]/
│   │   ├── linux-host.txt
│   │   └── telegram-bindings.txt
│   ├── [SKILL-REF]/
│   │   ├── investigation-runtime-consumption-validation.md
│   │   └── triage.md
│   ├── [PREF]/
│   │   └── user-preferences.txt
│   └── [SESSION]/
│       └── session-resume-YYYYMMDD.md
├── obsidian-vault/             # 사용자 편집 가능 마크다운 정본
│   ├── _meta.json
│   └── memories/
└── scores.db                   # SQLite 점수/사용기록
```

### 2.2 점수 스키마
- 항목별: `entry_id`, `path`, `tag`, `text_hash`, `access_count`, `last_access`, `created_at`, `score`
- 점수 계산: 최신성 + 접근 빈도 + 태그 우선순위
- 태그 가중치: `[RULE] > [ENV] > [SKILL-REF] > [PREF] > [SESSION]`

### 2.3 호환 레이어
- `MEMORY_INDEX.json` 포맷을 즉시 변경하지 않는다.
- `TREE_INDEX.json`을 추가로 생성하고, 런타임은 양쪽을 읽는다.
- 마이그레이션 완료 후 기존 인덱스를 deprecated 처리한다.

---

## 3. 변경 범위

### 3.1 코드 변경
- memory_tool / memory_manager: 계층 조회 추가
- prompt_builder: 점수 상위 N개만 컨텍스트에 주입
- housekeeper: tree 경로 정리 추가

### 3.2 변경 없음
- 기존 MEMORY_INDEX.json 포맷
- 세션 컨텍스트 기본 구조
- 기존 memory tool 호출 인터페이스

---

## 4. 리스크

1. **컨텍스트 오염**: 점수 기반 주입이 필요한 항목을 누락할 수 있다.
2. **동기화 오차**: tree와 index가 어긋날 때 정본성이 깨진다.
3. **사용자 편집 충돌**: Obsidian vault 편집이 scores.db와 충돌할 수 있다.

완화:
- TREE_INDEX는 읽기 전용으로 시작한다.
- 점수는 보조 지표로만 사용하고, 태그 필터링을 우선한다.
- vault 편입은 별도 approval gate 후 진행한다.

---

## 5. 검증 기준

- 기존 메모리 항목이 손실되지 않는다.
- 세션 시작 시 컨텍스트에 주입되는 메모리 수가 동일하거나 증가한다.
- 관련 검색 응답 속도가 개선되거나 동일하다.
- MEMORY_INDEX.json 포맷이 변경되지 않는다.

---

## 6. 상태

- 설계 완료, 실행 미시작
- 변경 필요 범위: memory_tool, memory_manager, prompt_builder, housekeeper
- 보류 사유: 현재 세션 메모리 경로 변경은 중간 실패 시 세션 오염 위험
