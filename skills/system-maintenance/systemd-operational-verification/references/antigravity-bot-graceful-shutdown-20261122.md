# 안티그래비티 봇 Graceful Shutdown 패턴 (2026-11-22)

## 문제
안티그래비티 봇 4대가 `asyncio.create_subprocess_exec`로 `agy` CLI 자식 프로세스 생성 시, systemd SIGTERM 수신 시 자식 프로세스 정리 없이 종료 → 자식 고아화 (PPID=1)

## 증상
- 헬스체크에서 `orphan_pids` 감지
- `healthy` 판정 시 고아 있으면 비정상 처리
- systemd 재시작 시 고아 프로세스 지속 발생

## 해결: 모든 봇에 graceful shutdown 핸들러 추가

### 1. `signal` import 추가 (라인 11 근처)
```python
import signal
```

### 2. `main()` 함수에 graceful shutdown 핸들러 추가 (`await asyncio.sleep(30)` 직후)
```python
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
```

### 3. subprocess 생성 시 추적 등록
```python
proc = await asyncio.create_subprocess_exec(...)
active_children.append(proc)  # graceful shutdown용 등록
```

### 4. 정상 완료/예외 시 추적에서 제거
```python
# 정상 완료 시
if proc in active_children:
    active_children.remove(proc)

# 예외 발생 시
except Exception as e:
    if proc in active_children:
        active_children.remove(proc)
    ...
```

### 5. 메인 루프 종료 시 정리 보장
```python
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
```

### 적용 대상
- `hermes_antigravity_bot` (1호기)
- `hermes_antigravity2_bot` (2호기)
- `hermes_antigravity3_bot` (3호기)
- `hermes_antigravity4_bot` (4호기)

## 검증
```bash
# 1. 문법 검사
python3 -m py_compile bot.py

# 2. 서비스 재시작
systemctl --user restart hermes-antigravity-bot.service hermes-antigravity2-bot.service hermes-antigravity3-bot.service hermes-antigravity4-bot.service

# 3. 헬스체크로 고아 프로세스 확인
curl -s http://127.0.0.1:8082/api/bots/health | jq '.bridges[].orphan_pids'
# → 모든 봇 orphan_pids가 빈 배열([])이면 성공
```

## 효과
- SIGTERM/SIGINT 수신 시 모든 자식 프로세스 강제 정리
- systemd 재시작 시 고아 프로세스 발생 방지
- 헬스체크 `orphan_pids` 빈 배열 → **healthy 6/6** 달성