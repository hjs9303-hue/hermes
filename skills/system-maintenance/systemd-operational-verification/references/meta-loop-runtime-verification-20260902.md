# Meta-Loop Runtime Verification Pattern (2026-09-02)

## Context
메타루프 최소 경로(`meta-loop-minimal`)의 런타임 상태를 검증할 때 사용한 다중 경로 확인 패턴.
단일 명령으로 상태를 판단하지 않고, 독립된 5개 경로를 교차검증한다.

## 검증 5단계

### 1. 유닛 상태
```bash
systemctl --user show <unit> -p ActiveState,SubState,Result,UnitFileState,ExecStart,Environment,WorkingDirectory,PID,MainPID,FragmentPath
```
- `ActiveState=active` + `SubState=running` 확인
- `Result=success` 확인
- `ExecStart`의 실제 실행 경로(스크립트 → 파이썬) 확인

### 2. 타이머 상태 (oneshot/timer-driven 서비스인 경우)
```bash
systemctl --user show <unit>.timer -p UnitFileState,ActiveState,NextElapseUSecRealtime,LastTriggerUSec
systemctl --user list-timers --no-pager | grep <name>
```
- `UnitFileState=enabled` + `ActiveState=active`여야 자동 실행 경로가 열린 상태
- `NextElapseUSecRealtime`이 비어 있으면 다음 실행 예약 없음

### 3. 프로세스 상태
```bash
ps -p <MainPID> -o pid,cmd,stat,etime,wchan:32
```
- `cmd`에 실제 실행 경로가 보이는지 확인
- `STAT`이 `Ssl`(sleeping) 또는 `R`(running)인지 확인
- `ELAPSED`로 가동 시간 확인

### 4. 실제 환경 로드 확인
```bash
cat /proc/<MainPID>/environ | tr '\0' '\n' | grep -E '^(HOME|HERMES_HOME|DB_|NVIDIA|HERMES_NOUS|PATH|PYTHON)'
```
- unit의 `Environment=` 출력만 보면 안 되고, 실제 프로세스 환경을 확인
- `EnvironmentFile=`이 선언되어도 실제 로드되지 않을 수 있음

### 5. 종단 호출 확인
```bash
# provider health check (가벼운 HEAD/HTTP 코드 확인)
curl -s -o /dev/null -w "%{http_code}" https://integrate.api.nvidia.com/v1/models

# journal 로그 (최근 실행 경로 확인)
journalctl --user -u <unit> --since "6 hours ago" --no-pager | tail -30
```

## 분류 기준

### 정상 운영
- 5단계 모두 정상 + journal에 정기적 업무 로그 존재

### 서비스만 비활성
- `ActiveState=inactive` + timer `UnitFileState=disabled`
- 수동 실행은 가능하지만 자동 실행 경로 차단

### 파이프라인 정체
- 서비스 active + journal에 200 OK + "Extraction failed" 반복
- → 제공자 에러 아님. confidence 임계치 폐기 또는 파싱 실패

### 제공자 에러
- HTTP 4xx/5xx 반복
- 429 throttle 명시적 로그
- curl 직접 호출도 실패

## 보고 기준
- "활성화 완료" 선언 전 5단계 결과를 근거로 제시
- 상태 변화를 기준으로 보고, 내부 도구 실행 사실 생략
- 측정 불가 항목은 WARN으로만 기록, FAIL-디폴트 금지
