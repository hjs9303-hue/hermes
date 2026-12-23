# INDEX_WRITE_PROTECTION

## 규칙
`experience.py build_index()` 실행 전 old_count 저장.  
실행 후 new_count < old_count AND migration_flag=false 이면 BLOCK.

## 검증 코드
```python
old_count = len(merged)
# ... build_index 실행 ...
new_count = len(merged)
if new_count < old_count and not migration_flag:
    print(f'INDEX_WRITE_PROTECTION: BLOCK - {old_count} -> {new_count}')
    sys.exit(1)
```

## 위반 시 조치
- 롤백_manager.py로 이전 index 복구
- 원인 분석 후 재실행
- evidence에 INDEX_SHRINK 이벤트 기록

## 관련
- `experience.py` build_index() 함수
- `거버넌스/experience/experience_index.jsonl`
