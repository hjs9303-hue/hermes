# 안티그래비티 봇 고아 프로세스 자동 정리 패턴 (2026-11-20)

## 문제
안티그래비티 봇 4대가 자식 프로세스를 포크하여 PPID=1인 고아 프로세스를 계속 생성함.
- systemd 관리 밖 프로세스라 재시작/모니터링 불가
- 5분마다 정리해도 봇이 계속 포크하여 재발생 (1호기는 자식 포크 구조라 바로 새 고아 생성)

## 해결: 3단계 구성

### 1. 정리 스크립트 (`scripts/cleanup_orphan_processes.py`)
```python
# ps -eo pid,ppid,rss,pcpu,args로 구조화된 출력 파싱
# antigravity*_bot.py 패턴으로 매칭, PPID=1인 프로세스만 kill -9
# systemd 서비스명 매핑으로 자동 재시작 트리거
```

### 2. systemd 서비스 + 타이머 등록
```ini
# hermes-orphan-cleanup.service (Type=oneshot)
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/cleanup_orphan_processes.py

# hermes-orphan-cleanup.timer
OnBootSec=5min
OnUnitActiveSec=5min
Persistent=true
```

### 3. 대시보드 헬스체크 연동
- `/api/bots/health`에서 `orphan_pids` 필드로 고아 감지
- `auto_heal=true` 시 고아 프로세스 즉시 kill + `healed` 기록
- `healthy` 판정 시 고아 있으면 비정상 처리

## 검증
```bash
# 1차 실행: 4개 고아 정리 (1~4호기)
/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/cleanup_orphan_processes.py

# 타이머 상태 확인
systemctl --user status hermes-orphan-cleanup.timer
systemctl --user list-timers --all | grep orphan
```

## 근본 해결 필요
봇 코드 레벨에서 `daemon=True` 설정으로 포크 방지가 근본 해결.
1호기는 자식 포크 구조라 정리 후 바로 새 고아 생성 → `bot.py` 수정 필요.

## 관련 파일
- `/home/fred9303/.hermes/scripts/cleanup_orphan_processes.py`
- `/etc/systemd/system/hermes-orphan-cleanup.service`
- `/etc/systemd/system/hermes-orphan-cleanup.timer`