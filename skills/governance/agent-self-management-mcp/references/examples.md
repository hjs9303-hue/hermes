# 적용 예시 모음

이 파일은 `agent-self-management-mcp` 스킬의 예시 모음이다.
각 예시는 조회 → 변경 → 검증 3단 구조를 따른다.

## 크론 작업 추가

**상황**: 매일 오전 9시에 상태 검증 크론을 추가하려 한다.

**조회**
```
cronjob action=list
```
→ 기존 job 목록과 이름 충돌 여부 확인.

**변경**
```
cronjob action=create schedule="0 9 * * *" prompt="상태 검증 실행" name="daily-state-verify"
```

**검증**
```
cronjob action=list → job_id 확인 → enabled=true 확인
```

## 스킬 내용 수정

**상황**: 기존 스킬의 설명을 업데이트하려 한다.

**조회**
```
skill_view(name="target-skill")
```
→ 현재 description, content 확인.

**변경**
```
skill_manage action=patch name="target-skill" old_string="old description" new_string="new description"
```

**검증**
```
skill_view(name="target-skill") → description 변경 확인 → content 무결성 확인
```

## 레지스트리 항목 추가

**상황**: 새 SSOT 항목을 등록하려 한다.

**조회**
```
read_file path="런타임/레지스트리/SSOT_REGISTRY.yaml"
```
→ 기존 항목 목록 확인.

**변경**
```
patch mode=replace path="런타임/레지스트리/SSOT_REGISTRY.yaml" old_string="..." new_string="..."
```

**검증**
```
read_file path="런타임/레지스트리/SSOT_REGISTRY.yaml" → 항목 존재 확인 → YAML 유효성 확인
```

## 세션 작업 기록

**상황**: 세션 종료 전 작업 내용을 SESSION_RESUME에 기록한다.

**조회**
```
read_file path="SESSION_RESUME.md"
```
→ 현재 백로그 섹션 확인.

**변경**
```
patch mode=replace path="SESSION_RESUME.md" old_string="## 다음 세션 백로그\n..." new_string="..."
```

**검증**
```
read_file path="SESSION_RESUME.md" → 기록 내용 확인 → 다음 세션 백로그 반영 확인
```
