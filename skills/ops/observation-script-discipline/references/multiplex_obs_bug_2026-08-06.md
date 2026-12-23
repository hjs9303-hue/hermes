# multiplex-obs.sh JSON Bug (2026-08-06)

## 증상

`multiplex-obs.sh`가 1시간 동안 compaction 실패가 0건일 때, 출력 JSON이 깨진다.

```
{
  "ts": "20260806_054351",
  "compaction_failures_1h": 0
0,
  "memory_peak": "8086372352",
  ...
}
```

`0\n0,`가 삽입되어 JSON 파싱이 불가능하다.

## 원인

스크립트 라인:
```bash
FAIL_COUNT=$(grep -c "compaction.*fail\|compaction.*error\|SystemExit: 75" "$LOG_DIR/gateway.log" 2>/dev/null || echo 0)
```

`grep -c`는 매치 0건일 때:
- stdout: `0` 출력
- exit code: 1

그래서 `|| echo 0`이 실행되어 변수에 `"0\n0"`이 들어간다.

## 수정

```bash
FAIL_COUNT=$(grep -c "compaction.*fail\|compaction.*error\|SystemExit: 75" "$LOG_DIR/gateway.log" 2>/dev/null || true)
```

`|| true`는 exit code만 0으로 만들고, stdout에 아무것도 추가하지 않는다.

## 교훈

`grep -c`는 항상 stdout에 카운트를 출력하고, 매치 0건일 때 exit 1을 낸다. `|| echo 0` 패턴은 `grep -c`와 함께 사용하면 안 된다.

## 현재 상태 (2026-08-06)

19:57 크론 실행 시 스크립트가 여전히 동일한 버그를 생성하고 있음. 스크립트 패치 필요.

## 재발 확인 (2026-08-07)

2026-08-07 07:11 및 07:13 크론 실행 시 동일한 스크립트가 동일한 `0\n0,` JSON 오류를 재생성했다.

- `/home/fred9303/.hermes/profiles/supervisor_bot/output/multiplex_obs_20260807_071140.json`
- `/home/fred9303/.hermes/profiles/supervisor_bot/output/multiplex_obs_20260807_071350.json`

**교훈 강화:** 버그 문서화만으로는 해결되지 않는다. 스크립트 수정이 실제로 반영되었는지 다음 실행에서 출력 JSON을 `python3 -m json.tool`로 검증해야 한다. 같은 크론이 같은 스크립트를 호출하는 환경에서는 "패치 필요" 상태가 지속되면 실제 소스를 수정하거나 스크립트 경로를 확인한다.
