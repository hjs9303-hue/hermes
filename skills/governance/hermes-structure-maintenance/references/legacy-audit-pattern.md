# Legacy Audit Pattern

사용자가 "과거 부품 전수조사", "legacy 부품 정리", "불필요한 파일 정리"를 요청할 때 사용한다.

## 목표
구조 변경 전, 현재 구조에서 실제 참조되지 않는 과거 부품을 식별하고 정리 범위를 한정한다.

## 단계

### 1. 후보 수집
```bash
find <profile> -maxdepth 4 -type f -printf '%T@ %p\n' | sort -n
find <profile>/archive_legacy -maxdepth 4 -type f -printf '%p\n'
find <profile> -maxdepth 2 -type f \( -name '*.bak' -o -name '*.old' -o -name '*_deprecated*' \)
```

### 2. 참조 여부 교차 검증
```bash
grep -r "<candidate_name>" <profile> --include="*.py" --include="*.yaml" --include="*.json" --include="*.md" --include="*.sh" -l
```
- 시간 제한으로 전체 grep이 타임아웃 나면 profile-local 경로로 범위를 좁힌다.
- 검색 결과 0건이면 후보를 "참조 없음"으로 분류한다.

### 3. 분류 체크리스트
| 분류 | 예시 | 조치 |
|---|---|---|
| archive_legacy | 과거 skill/진단 템플릿 | README/의도 확인 후 quarantine 또는 삭제 |
| profile-local orphan | 단독 실행 파일, 백업 | 운영 참조 여부 확인 후 이동/삭제 |
| shared 중복 | profile-local + shared 양쪽 존재 | 단일 원본 기준으로 심링크 또는 삭제 |
| 런타임 산출물 | .lock, .pid, cache | 보통 유지, 필요시 TTL |

### 4. 정리 전 확인
1. archive_legacy 내부 README 또는 운영 규정 확인
2. shared vs profile-local 중복 시 실제 로드 경로 확인
3. `.bak`/`.lock`/`.pid` 파일이 자동 생성인지 수동 관리인지 확인

### 5. 정리 실행
- 분류 후 Intent 등록
- 삭제 금지, quarantine 또는 archive 이동 우선
- `session_start_verify.py` 재실행으로 broken 심링크/유령 크론 확인

## 참고
- 과거 부품은 완전 삭제하지 않고 quarantine/archive로 이동하는 것을 기본으로 한다.
- 운영 코드 참조가 1건이라도 남아 있으면 정리 보류하고 근거를 남긴다.
