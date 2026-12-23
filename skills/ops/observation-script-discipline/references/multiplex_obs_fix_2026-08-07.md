# multiplex-obs.sh Fix and Verification (2026-08-07)

## 재발 확인

`multiplex_obs_bug_2026-08-06.md`에 문서화된 버그가 2026-08-07 07:11 및 07:13 크론 실행에서 재발했다.

- `/home/fred9303/.hermes/profiles/supervisor_bot/output/multiplex_obs_20260807_071140.json`
- `/home/fred9303/.hermes/profiles/supervisor_bot/output/multiplex_obs_20260807_071350.json`

모두 동일한 `0\n0,` JSON 오류가 재생성되었다.

## 근본 원인

`/home/fred9303/.hermes/scripts/multiplex-obs.sh` 라인:

```bash
FAIL_COUNT=$(grep -c "compaction.*fail\|compaction.*error\|SystemExit: 75" "$LOG_DIR/gateway.log" 2>/dev/null || echo 0)
```

`grep -c`는 매치 0건일 때 stdout으로 `0`을 출력하고 exit 1을 낸다. `|| echo 0`이 실행되어 변수에 `"0\n0"`이 들어가고, heredoc에 삽입되면 `0\n0,` 형태로 JSON이 깨진다.

## 수정

```bash
FAIL_COUNT=$(grep -c "compaction.*fail\|compaction.*error\|SystemExit: 75" "$LOG_DIR/gateway.log" 2>/dev/null || true)
```

`|| true`는 exit code만 0으로 만들고 stdout에 아무것도 추가하지 않는다.

## 검증

수정 후 다음 검증을 진행했다:

1. 스크립트 직접 실행 → 새 JSON 생성
2. `python3 -m json.tool <output>` → 파싱 통과
3. 알려진 아티팩트 패턴 grep (`^[[:space:]]*0[[:space:]]*$`) → 불검출
4. 필드 값 확인: `compaction_failures_1h=0`, `gateway_status=active`, `restart_count=0`

검증 스크립트 `scripts/verify_obs_json.sh`도 함께 추가되어, 이후 cron 실행 후 자동 검증이 가능하다.

## 교훈

문서화만으로는 반복되는 cron 버그를 막을 수 없다. 스크립트 수정 + 재발 검증 자동화가 함께해야 한다.
