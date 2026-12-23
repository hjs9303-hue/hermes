# session_start_verify.py 유령 크론 경로 정규화 수정

## 증상
- `유령 크론` 체크에서 12개의 phantom이 발생
- 모두 실제로는 존재하는 파일인데 인자 포함 경로로 인해 못 찾는 문제
- 예: `scripts/health_dashboard.py --text`, `telegram_alert.py send`

## 원인
```python
# Before:
p = Path(script)
resolved = p if p.is_absolute() else (HERMES / 'scripts' / p.name)
```

`Path("scripts/health_dashboard.py --text").name`은 `"health_dashboard.py --text"`를 반환한다.
`HERMES / 'scripts' / "health_dashboard.py --text"`는 존재하지 않는 경로.

## 해결
```python
# After:
p = Path(script)
script_name = p.name.split()[0] if p.name else p.name
resolved = p if p.is_absolute() else (HERMES / 'scripts' / script_name)
```

## 결과
`session_start_verify.py` 실행 결과: `유령 크론: PASS (0 failures)`

## 교훈
- 유령 크론 체크는 크론 job의 `script` 필드를 그대로 사용한다.
- `script` 필드에 인자가 포함된 경우 반드시 분리해야 한다.
- 이 패턴은 모든 경로 resolve 로직에 적용해야 한다.
