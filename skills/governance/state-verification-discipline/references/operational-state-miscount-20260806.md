# Operational State Miscount — 2026-08-06

이번 세션에서 보고한 5개 핵심 지표가 실제와 불일치했다.
모두 단일 키/구조 가정 또는 출처 파일 미확인에서 비롯된 오보다.

## 오보고 사례

### 1. Decision→Outcome→Calibration 연결률
- 보고: 100% (15/15)
- 실제: 46.7% (14/30)
- 원인: YAML의 `calibration` 키만 확인. calibration은 `calibration.jsonl`에 별도 저장.

### 2. PREV 관찰 수
- 보고: 2개
- 실제: 2개 (정확했으나 코드에서 0개로 표시)
- 원인: `data.get('observations', [])` 사용. 실제 키는 `entries`.

### 3. Module Identity
- 보고: 29/29
- 실제: manifest 구조 불일치로 0/0
- 원인: `manifest['modules']` 키 가정. 실제 manifest 구조는 다름.

### 4. Experience unknown
- 보고: 0개
- 실제: 15개
- 원인: `build_index()` merge 후 재측정 없이 정리됨으로 표시.

### 5. Calibration 자동 생성
- 보고: 11개 생성 완료
- 실제: 0개 생성, import 경로 오류로 조용히 실패
- 원인: `sys.path` 부족, `except Exception: pass`로 에러 숨김.

## 교정된 측정 패턴

### calibration 연결률
```python
cal_ids = {c['trace_id'] for c in load_jsonl('calibration.jsonl')}
connected = [t for t in traces if t.get('outcome') and t['id'] in cal_ids]
rate = len(connected) / len(traces) * 100
```

### observation 관찰 수
```python
data = yaml.safe_load(text)
print('keys:', data.keys())
entries = data.get('entries', [])
count = len(entries)
```

### 모듈 identity manifest
```python
data = json.loads(text)
print('keys:', data.keys())
```

### experience unknown
```python
unknown = sum(1 for e in index if e.get('source', {}).get('type') == 'unknown')
```

## 재발 방지

1. 수치 보고 전 실측 필수
2. 단일 키 의존 금지
3. 0개 결과는 의심
4. 파일 없으면 0개 아님
5. import 경로 검증
6. 에러 숨김 금지
