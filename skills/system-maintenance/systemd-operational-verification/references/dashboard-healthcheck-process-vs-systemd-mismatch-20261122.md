# 대시보드 헬스체크: systemd 상태 vs 실제 프로세스 불일치 패턴

## 발생 일시
2026-11-22

## 현상
대시보드 `/api/bots/health`가 안티그래비티 봇 4대의 상태를 잘못 표시함:
- **시스템d 상태**: 1,3,4호기 `disabled`, 2호기 `inactive/dead`
- **실제 프로세스**: 4대 모두 `bash -lic`로 직접 실행 중 (PID 존재)
- **대시보드 표시**: "PID: N/A", "가동 중" (systemd MainPID=0이라 PID 수집 실패)

## 근본 원인
안티그래비티 봇들은 독립 브리지로 설계되어 systemd 서비스가 있지만:
1. **1, 3, 4호기**: systemd unit 파일은 있으나 `disabled` 상태 (자동 시작 안 함)
2. **2호기**: systemd unit이 `inactive/dead` 상태
3. **실제로는**: 운영 스크립트나 수동 실행으로 `bash -lic set +m; cd /path/to/profile && python bot.py` 형태로 직접 구동
4. **systemd MainPID 조회 시**: systemd가 관리하지 않는 프로세스이므로 `MainPID=0` 반환

## 대시보드 헬스체크 코드 분석 (`server.py` ~line 1988-2058)

```python
# 1. systemd MainPID 조회
r = subprocess.run(["systemctl", "show", service, "--property=MainPID", "--value"])
# → systemd 관리 밖 프로세스는 MainPID=0 반환

# 2. ps -eo로 프로세스 탐색 (패턴 매칭)
pattern = "antigravity_bot"  # etc
matching = [l for l in all_ps.split('\n') if pattern in l and "python" in l]
# → 패턴 매칭은 되나, PPID=1인 고아 프로세스로 분류되어 orphan_pids에 들어감

# 3. 고아 프로세스 판별 로직
if ppid == 1 and pid not in systemd_pids:
    orphan_pids.append(pid)  # → 실제론 정상 구동 중인데 고아로 오탐
```

## 해결 패턴: systemd MainPID=0일 때 pgrep 폴백 적용

### 원칙
- **1차**: systemd MainPID 조회 (정상 관리 중인 서비스용)
- **2차**: MainPID=0이거나 프로세스 없으면 `pgrep -f "패턴"`로 실제 프로세스 탐색
- **3차**: 프로세스 발견 시 PID, 메모리(RSS), CPU 직접 수집

### 적용 위치
1. `serve_bots_health` (상세 헬스체크) - 이미 pgrep 폴백 로직 있으나 systemd_pids 필터링이 과함
2. `serve_bot_status` (간단 상태) - systemctl is-active만 써서 PID 누락

### 수정된 로직 예시
```python
def get_bridge_process_detail(service_name, profile_name, pattern):
    # 1차: systemd MainPID
    r = subprocess.run(["systemctl", "show", service_name, "--property=MainPID", "--value"])
    main_pid = int(r.stdout.strip()) if r.stdout.strip().isdigit() else 0
    
    if main_pid > 0:
        # systemd 관리 중 → 상세 수집
        return collect_from_pid(main_pid)
    
    # 2차: pgrep 폴백 (systemd 관리 밖 실제 프로세스)
    r = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        pids = [int(p) for p in r.stdout.strip().split()]
        return collect_from_pids(pids)  # 실제 PID, 메모리, CPU 수집
    
    return {"active": False, "pids": [], "memory_mb": 0, "cpu_percent": 0}
```

## 안티그래비티 봇별 실행 명령 패턴

| 봇 | systemd unit | 실제 실행 명령 | 패턴 |
|---|---|---|---|
| 1호기 | hermes-antigravity-bot.service (disabled) | `python /home/fred9303/.hermes/profiles/hermes_antigravity_bot/bot.py` | antigravity_bot |
| 2호기 | hermes-antigravity2-bot.service (inactive) | `bash -lic set +m; cd /home/fred9303/.hermes/profiles/hermes_antigravity2_bot && python bot.py` | antigravity2_bot |
| 3호기 | hermes-antigravity3-bot.service (disabled) | `python /home/fred9303/.hermes/profiles/hermes_antigravity3_bot/bot.py` | antigravity3_bot |
| 4호기 | hermes-antigravity4-bot.service (disabled) | `python /home/fred9303/.hermes/profiles/hermes_antigravity4_bot/bot.py` | antigravity4_bot |

## 검증 방법

```bash
# 1. systemd 상태 확인
systemctl --user is-active hermes-antigravity-bot.service
# → inactive (disabled)

# 2. 실제 프로세스 확인
pgrep -f "antigravity_bot"
# → PID 반환 (예: 2819792)

# 3. 프로세스 상세
ps -o pid,ppid,rss,pcpu,args -p 2819792
# → PPID=1, RSS, CPU, 전체 명령행 확인

# 4. 대시보드 API 호출
curl -s http://127.0.0.1:8082/api/bots/health | jq '.bridges[] | {name: .name, active: .active, pids: .pids, orphan_pids: .orphan_pids, memory_mb: .memory_mb}'
# → orphan_pids 비어있고 실제 pids, memory_mb 표시되어야 함
```

## 관련 파일
- `/home/fred9303/.hermes/services/runtime/dashboard/server.py` - `serve_bots_health` (line 1955~), `serve_bot_status` (line 1830~)
- `/home/fred9303/.hermes/scripts/gateway_topology.py` - 봇 토폴로지 정본 (DIRECT_BOT_UNITS)

## 교훈
**systemd 유닛 존재 ≠ systemd 관리 중**. `disabled`/`inactive` 상태라도 실제 프로세스가 돌고 있으면 헬스체크는 **실제 프로세스 기준**으로 판단해야 함. systemd MainPID=0을 "프로세스 없음"으로 오판하지 말고 pgrep 폴백을 표준으로 적용한다.

## 후속 조치
- [ ] `serve_bots_health`에서 systemd_pids 필터링 완화 (PPID=1이어도 systemd MainPID=0이면 정상 프로세스로 인정)
- [ ] `serve_bot_status`에도 pgrep 폴백 추가해 PID 표시
- [ ] 안티그래비티 봇 systemd unit을 `enabled`로 변경하거나, 헬스체크 문서에 "systemd 비관리 실행" 명시