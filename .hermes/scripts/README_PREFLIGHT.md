# Pre-flight Knowledge Check

## 목적
변경 요청 전에 과거 운영 경험(Incident/Lesson)을 검색하여 사용자에게 경고를 제공함.
이를 통해 동일한 실수를 반복하지 않도록 함.

## 현재 상태
- 수동 실행 프로토타입
- `safe_config_update.sh` 에 직접 결합하지 않음 (안정성 우선)
- 향후 `--knowledge-check` 플래그 또는 소스 인클루드 방식으로 통합 검토 중

## 사용법
```bash
./preflight_knowledge_check.sh <검색_키워드>
```
예시:
```bash
./preflight_knowledge_check.sh model.provider
./preflight_knowledge_check.sh memory.limit
```

## 출력 형태
- 매칭이 없을 경우:
  ```
  ✅ No related lessons found for keyword: X
  ```
- 매칭이 있을 경우:
  ```
  ⚠️  Related lessons found for keyword: X
    - LESSON-XXXXX.md
    ## 교훈 요약
    … (요약 일부) …
  ```
  이후 `Continue? (y/N)` 프롬프트가 표시됩니다.

## 파일 위치
- 스크립트: `~/.hermes/scripts/preflight_knowledge_check.sh`
- 이 README: `~/.hermes/scripts/README_PREFLIGHT.md`

## 향후 계획
1. 더 다양한 키워드 매칭 테스트 (대소문자, 언더스코어 등)
2. `safe_config_update.sh` 에 선택적 결합 검토
3. 운영 중에 false positive/false negative 여부 관찰