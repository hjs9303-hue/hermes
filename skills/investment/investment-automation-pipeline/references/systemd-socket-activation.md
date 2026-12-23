# Systemd Socket Activation for Investment Dashboard

## 개요
대시보드 서버(`dashboard/server.py`)와 검증 러너(`validation_loop_runner.py`) 모두 systemd socket activation을 사용하여 포트 충돌 문제를 완전히 해결했습니다.

## 핵심 개념

### Socket Activation이란?
- systemd가 포트를 리슨(listen)하고, 연결이 들어오면 서비스를 시작
- `LISTEN_FDS` 환경변수로 상속받은 파일 디스크립터(fd 3번부터) 사용
- 재시작 시 포트 해제 대기 불필요, 즉시 바인딩 가능

## 대시보드 서버 구현

### 1. Socket 유닛 (`/etc/systemd/system/hermes-dashboard.socket`)
```ini
[Unit]
Description=Hermes Dashboard Web Server Socket
PartOf=hermes-dashboard.service

[Socket]
ListenStream=8082
ReusePort=yes
FreeBind=yes

[Install]
WantedBy=sockets.target
```

### 2. Service 유닛 (`/etc/systemd/system/hermes-dashboard.service`)
```ini
[Unit]
Description=Hermes Dashboard Web Server
After=network.target
Requires=hermes-dashboard.socket

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303
Environment=HERMES_HOME=/home/fred9303/.hermes
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/services/runtime/dashboard/server.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal
SyslogIdentifier=hermes-dashboard

[Install]
WantedBy=multi-user.target
```

### 3. 서버 코드에서 소켓 상속 처리 (`dashboard/server.py`)
```python
def run_server():
    import os
    import socket
    import socketserver
    
    # systemd 소켓 활성화 확인 (LISTEN_FDS 환경변수)
    listen_fds = int(os.environ.get("LISTEN_FDS", "0"))
    
    if listen_fds > 0:
        # systemd 소켓 활성화: fd 3부터 상속받은 소켓 사용
        import socket as sock_module
        
        inherited_socket = sock_module.fromfd(3, sock_module.AF_INET, sock_module.SOCK_STREAM)
        inherited_socket.listen(128)
        
        class SocketInheritingServer(socketserver.ThreadingTCPServer):
            def server_bind(self):
                self.socket = inherited_socket
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if hasattr(socket, 'SO_REUSEPORT'):
                    try:
                        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                    except Exception:
                        pass
                self.server_address = self.socket.getsockname()
        
        with SocketInheritingServer(("", PORT), DashboardHandler) as httpd:
            httpd.serve_forever()
    else:
        # 일반 실행 (개발/테스트용)
        with socketserver.ThreadingTCPServer(("", PORT), DashboardHandler) as httpd:
            httpd.serve_forever()
```

## 검증 러너 구현

### Service 유닛 (`/etc/systemd/system/hermes-validation-runner.service`)
```ini
[Unit]
Description=Hermes Investment Validation Loop Runner
After=network.target postgresql.service
Wants=postgresql.service

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303
Environment=PYTHONPATH=/home/fred9303
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/investment/validation_loop_runner.py
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=hermes-validation-runner

MemoryMax=512M
CPUQuota=50%

[Install]
WantedBy=multi-user.target
```

> 검증 러너는 HTTP 서버가 아니므로 socket activation 불필요. 일반 서비스 타입으로 실행.

## 배포 명령어

```bash
# 소켓/서비스 파일 복사
sudo cp hermes-dashboard.socket /etc/systemd/system/
sudo cp hermes-dashboard.service /etc/systemd/system/
sudo cp hermes-validation-runner.service /etc/systemd/system/

# 데몬 리로드
sudo systemctl daemon-reload

# 소켓 활성화 (포트 8082 리슨 시작)
sudo systemctl enable --now hermes-dashboard.socket

# 서비스 시작 (소켓 연결 시 자동 시작)
sudo systemctl start hermes-dashboard.service

# 검증 러너 시작
sudo systemctl enable --now hermes-validation-runner.service

# 상태 확인
sudo systemctl status hermes-dashboard.socket
sudo systemctl status hermes-dashboard.service
sudo systemctl status hermes-validation-runner.service
```

## 포트 충돌 해결 검증

```bash
# 소켓이 systemd에 의해 리슨 중인지 확인
sudo ss -tlnp | grep :8082
# 출력 예: LISTEN 0 5 [::]:8082 [::]:* users:(("systemd",pid=1,fd=...))

# 서비스 재시작 시 즉시 바인딩 확인
sudo systemctl restart hermes-dashboard.service
sudo journalctl -u hermes-dashboard -n 20 --no-pager
# "HERMES 2.0 Dashboard server running at http://localhost:8082 (systemd socket activation)" 확인
```

## 주요 이점

| 기존 방식 | Socket Activation |
|-----------|-------------------|
| 재시작 시 "Address already in use" 발생 | 즉시 바인딩 (systemd가 소켓 보유) |
| `time.sleep(1)` 등 대기 필요 | 대기 불필요 |
| 포트 해제 경쟁 조건 | 경쟁 조건 없음 |
| 여러 프로세스 충돌 가능 | systemd가 단일 리스너 관리 |

## 문제 해결

### "Address already in use" 지속 시
```bash
# 기존 프로세스 강제 종료
sudo fuser -k 8082/tcp
sudo systemctl stop hermes-dashboard.service hermes-dashboard.socket
sudo systemctl start hermes-dashboard.socket
sudo systemctl start hermes-dashboard.service
```

### systemd 소켓 상속 실패 시
```python
# 디버깅: LISTEN_FDS 확인
import os
print(f"LISTEN_FDS={os.environ.get('LISTEN_FDS', 'NOT_SET')}")
print(f"LISTEN_PID={os.environ.get('LISTEN_PID', 'NOT_SET')}")
```