# Observation SSOT Restoration Pattern

관찰 데이터의 SSOT(단일진실)가 깨졌을 때 복원하는 표준 패턴.

## 발생 조건
- `OBSERVATION_BACKLOG/INDEX.md` 또는 유사 인덱스는 존재하지만 원본 JSON이 없음
- 인덱스가 `<!-- DO NOT EDIT -->` 마크업을 가지고 있지만 실제 원본 경로가 존재하지 않음
- 운영 산출물은 존재하지만 데이터 흐름과 분리되어 있음

## 복원 절차

1. **canonical 디렉터리 생성**
   - `governance/observations/` 생성
   - 허용 파일 형식: `INDEX.yaml`, `OBS-*.yaml`, `schema.yaml`, 검증 스크립트

2. **schema.yaml 정의**
   - 필수 필드: id, title, category, status, created_at, source_path, evidence_hash, summary, impact, next_action
   - category enum: runtime, quality, monitoring, system

3. **INDEX.yaml 생성**
   - `version`, `canonical_dir`, `items[]`, `total_items`, `last_updated` 포함
   - 각 item은 `id`만 가지며, 실제 파일은 `OBS-{id}.yaml`

4. **원본 데이터를 OBS-*.yaml로 변환**
   - 기존 인덱스 항목별로 단일 YAML 파일 생성
   - `source_path`에 원본 운영 데이터 경로 기록
   - `evidence_hash`는 추후 스크립트로 자동 계산

5. **검증 스크립트 생성**
   - 파일: `governance/observations/observation_ssot_verify.py`
   - 검증 항목: INDEX 항목 ↔ 원본 파일 존재, id 일치, source_path 존재
   - exit 0 = PASS, exit 1 = FAIL

6. **기존 인덱스 파일 정리**
   - 기존 `OBSERVATION_BACKLOG/INDEX.md`는 참조용으로 유지하거나 심링크로 대체
   - 새로운 canonical 경로로 운영 규칙 참조 업데이트

## 금지
- 인덱스 마크다운을 직접 편집하여 원본 데이터를 대체하지 않음
- JSON/YAML 원본 없이 인덱스만 생성하지 않음
- `/tmp/`나 session 임시 경로에 운영 데이터를 생성하지 않음

## 검증
```bash
python3 governance/observations/observation_ssot_verify.py
```

성공 기준: `PASS` + `total_items=N` 출력
