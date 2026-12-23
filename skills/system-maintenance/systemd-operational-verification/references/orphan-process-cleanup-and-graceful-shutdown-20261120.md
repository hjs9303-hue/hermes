# 고아 프로세스 자동 정리 및 봇 graceful shutdown 패턴 (2026-11-20)

## 문제
안티그래비티 봇 4대가 `asyncio.create_subprocess_exec`로 `agy` CLI 자식 프로세스 생성 시, systemd SIGTERM 수신 시 자식 프로세스 정리 없이 종료 → 자식 고아화 (PPID=1)

## 해결: 2단계 접근

### 1단계: 정리 스크립트 + systemd 타이머 (즉시 대응)

**정리 스크립트** (`scripts/cleanup_orphan_processes.py`):
```python
#!/usr/bin/env python3
"""안티그래비티 봇 고아 프로세스(PPID=1) 자동 정리"""
import subprocess
import sys

SERVICE_MAP = {
    "hermes-antigravity-bot.service": "antigravity_bot",
    "hermes-antigravity2-bot.service": "antigravity2_bot",
    "hermes-antigravity3-bot.service": "antigravity3_bot",
    "hermes-antigravity4-bot.service": "antigravity4_bot",
}

def get_systemd_pids():
    """systemd 관리 PID 조회"""
    pids = set()
    for svc in SERVICE_MAP:
        try:
            r = subprocess.run(["systemctl", "show", svc, "--property=MainPID", "--value"],
                             capture_output=True, text=True, timeout=3)
            if r.returncode == 0:
                pid_str = r.stdout.strip()
                if pid_str.isdigit() and int(pid_str) > 0:
                    pids.add(int(pid_str))
        except Exception:
            pass
    return pids

def cleanup():
    systemd_pids = get_systemd_pids()
    killed = []
    restarted = []
    
    # ps -eo로 구조화된 출력 파싱
    r = subprocess.run(["ps", "-eo", "pid,ppid,rss,pcpu,args"], capture_output=True, text=True, timeout=5)
    all_ps = r.stdout if r.returncode == 0 else ""
    
    for svc_id, pattern in SERVICE_MAP.items():
        matching = [l for l in all_ps.split('\n') if pattern in l and "python" in l]
        for line in matching:
            parts = line.split(None, 4)
            if len(parts) >= 5:
                pid = int(parts[0]) if parts[0].isdigit() else 0
                ppid = int(parts[1]) if parts[1].isdigit() else 0
                
                # 고아 프로세스 감지: PPID=1이면서 systemd MainPID가 아닌 경우
                if ppid == 1 and pid not in systemd_pids:
                    subprocess.run(["kill", "-9", str(pid)], capture_output=True, timeout=3)
                    killed.append(pid)
    
    # 고아가 있던 서비스 재시작
    for pid in killed:
        for svc_id, pattern in SERVICE_MAP.items():
            if pattern in " ".join([l for l in all_ps.split('\n') if str(pid) in l]):
                subprocess.run(["systemctl", "--user", "restart", svc_id], capture_output=True, timeout=30)
                restarted.append(svc_id)
                break
    
    return {"killed": killed, "restarted": restarted}

if __name__ == "__main__":
    result = cleanup()
    print(f"고아 {len(result['killed'])}개 정리, 서비스 {len(result['restarted'])}개 재시작")
```

**systemd 서비스** (`hermes-orphan-cleanup.service`):
```ini
[Unit]
Description=Cleanup orphan processes for antigravity bots
Requires=hermes-antigravity-bot.service hermes-antigravity2-bot.service hermes-antigravity3-bot.service hermes-antigravity4-bot.service
After=network-online.target

[Service]
Type=oneshot
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/cleanup_orphan_processes.py
```

**systemd 타이머** (`hermes-orphan-cleanup.timer`):
```ini
[Unit]
Description=Run orphan cleanup every 5 minutes

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
Persistent=true

[Install]
WantedBy=timers.target
```

**활성화:**
```bash
sudo cp /home/fred9303/.hermes/scripts/hermes-orphan-cleanup.service /etc/systemd/system/
sudo cp /home/fred9303/.hermes/scripts/hermes-orphan-cleanup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable hermes-orphan-cleanup.timer
sudo systemctl start hermes-orphan-cleanup.timer
```

### 2단계: 봇 코드 레벨 graceful shutdown (근본 해결)

**모든 4개 봇에 적용** (`hermes_antigravity_bot.py` 등):

```python
# 1. signal import 추가
import signal

# 2. main() 함수에 graceful shutdown 핸들러 추가
async def main():
    # ... 기존 코드 ...
    await asyncio.sleep(30)  # Telegram 세션 정리 대기 후

    # ---- graceful shutdown handler ----
    active_children = []

    async def cleanup_children():
        """모든 자식 프로세스 정리"""
        for proc in active_children:
            try:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
                    logger.info("Cleaned up child process PID=%d", proc.pid)
            except ProcessLookupError:
                pass
            except Exception as e:
                logger.warning("Child cleanup error: %s", e)
        active_children.clear()

    def signal_handler(signum, frame):
        logger.info("Received signal %s, shutting down...", signum)
        asyncio.create_task(cleanup_children())

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)

    # ... 기존 conflict handler 등 ...

    try:
        await bot.infinity_polling(timeout=60)
    except (asyncio.CancelledError, KeyboardInterrupt):
        logger.info("Bot stopped by user/system.")
        await cleanup_children()
    except Exception as e:
        await cleanup_children()
        raise
    finally:
        await cleanup_children()

# 3. subprocess 생성 시 추적 등록
proc = await asyncio.create_subprocess_exec(*cmd, ...)
active_children.append(proc)  # graceful shutdown용 등록

# 4. 정상 완료/예외 시 추적에서 제거
# 정상 완료 시
if proc in active_children:
    active_children.remove(proc)

# 예외 발생 시
except Exception as e:
    if proc in active_children:
        active_children.remove(proc)
    raise

# 5. 문법 검사 후 서비스 재시작
# python3 -m py_compile bot.py
# systemctl --user restart hermes-antigravity-bot.service hermes-antigravity2-bot.service hermes-antigravity3-bot.service hermes-antigravity4-bot.service
```

## 대시보드 헬스체크 연동

**헬스체크 API 수정** (`server.py`):
```python
# systemd 서비스들의 MainPID 조회 (정상 PPID=1인 프로세스들)
systemd_pids = set()
for svc_id, info in bridge_processes.items():
    try:
        r = subprocess.run(["systemctl", "show", info["service"], "--property=MainPID", "--value"],
                         capture_output=True, text=True, timeout=3)
        if r.returncode == 0:
            pid_str = r.stdout.strip()
            if pid_str.isdigit() and int(pid_str) > 0:
                systemd_pids.add(int(pid_str))
    except Exception:
        pass

# 고아 프로세스 판정: PPID=1이면서 systemd MainPID가 아닌 경우만
if ppid == 1 and pid not in systemd_pids:
    orphan_pids.append(pid)
```

**헬스체크 API 응답 예시:**
```json
{
  "bridges": {
    "hermes_antigravity_bot": {
      "orphan_pids": [],
      "active": true
    }
  },
  "summary": {
    "healthy": 6,
    "warnings": 0
  }
}
```

## 자동 복구 연동

**헬스 모니터** (`health_monitor.py`):
```python
def check_bots_health():
    # ... 기존 로직 ...
    if orphan_pids:
        issues.append(f"{name} 고아 프로세스 감지: {orphan_pids}")

# auto_heal=true 시 고아 프로세스 강제 정리
if auto_heal and orphan_pids:
    for pid in orphan_pids:
        subprocess.run(["kill", "-9", str(pid)], capture_output=True, timeout=3)
        healed.append({"target": f"orphan_pid_{pid}", "result": "killed"})
```

**수동 트리거:**
```bash
curl "http://127.0.0.1:8082/api/bots/health?auto_heal=true"
```

## 검증 체크리스트

- [ ] 정리 스크립트 단독 실행 → 고아 프로세스 정리 확인
- [ ] systemd 타이머 5분마다 실행 확인 (`systemctl --user list-timers --all`)
- [ ] 4개 봇 graceful shutdown 코드 적용 및 문법 검사 통과
- [ ] 봇 서비스 재시작 → 헬스체크 `orphan_pids` 빈 배열 확인
- [ ] 헬스체크 `healthy: 6/6` 달성
- [ ] `auto_heal=true`로 고아 프로세스 즉시 정리 확인

## 핵심 포인트

1. **2단계 접근**: 즉시 대응(스크립트+타이머) + 근본 해결(봇 코드 수정)
2. **systemd MainPID 기준**: PPID=1이어도 systemd 관리 PID면 정상
3. **graceful shutdown**: SIGTERM/SIGINT 수신 시 모든 자식 프로세스 강제 정리
4. **헬스체크 연동**: 실시간 감지 + 자동 복구 + 수동 트리거
5. **1호기 예외**: 자식 포크 구조라 정리 후 바로 새 고아 생성 → 봇 코드 레벨에서 `daemon=True` 설정 필요