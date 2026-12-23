# Deprecated Lifecycle

## 3단계 상태 관리

ACTIVE
 ↓ (생성 후 24시간)
DEPRECATED_PENDING
 ↓ (archive 이동 완료)
ARCHIVED

## 규칙
1. `사용 중지_*` 디렉터리 생성 후 24시간 내 `archive/`로 이동
2. 이동 후 원래 위치에 심링크나 placeholder 남기지 않음
3. `session_end_verify.py`가 사용 중지 pending 항목 자동 확인
4. 24시간 초과 시 WARNING

## 디렉터리 구조
```
archive/
  사용 중지_scripts_<DATE>/
    <original_name>/
```

## 검증
`architecture_integrity.py`로 깨진 심링크 + 사용 중지 드리프트 검사.
