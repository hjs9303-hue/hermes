# Proxy 503 문제 해결 표준

## 🔍 문제 분류

| 증상 | 진짜 원인 | 해결책 |
|------|----------|--------|
| 503 Error | Proxy 실행 안 됨 | 설정/플래그/키 문제 |
| 401/403 | 인증/권한 문제 | API 키 확인 |
| timeout | 동시성 부족 | iron-proxy 활용 |
| `address already in use` | 포트 점유 프로세스 | 프로세스 종료 후 재시작 |

---

## 🛠️ 트러블슈팅 체크리스트

### 1. 포트 점유 확인 (주요 원인)
```bash
# 18081 포트 사용 프로세스 확인
ss -tlnp | grep 18081
lsof -i :18081

# 프로세스 종료
kill -9 $(lsof -t -i:18081)

# 서비스 재시작
systemctl --user restart hermes-llm-proxy.service
```

### 2. iron-proxy 실행 확인
```bash
ps aux | grep iron-proxy
ss -tlnp | grep 9090
```

### 3. YAML 스키마 검증
- `tunnel_port` 필수 필드
- `management.listen` 필수
- `secrets` → `source.type: env` + `var: NVIDIA_API_KEY`

### 4. 환경변수 확인
```bash
echo $NVIDIA_API_KEY
echo $HERMES_IRON_PROXY_MGMT_KEY
```

---

## 📊 로그 패턴

### 503/포트 충돌 발생 시 로그에서 확인할 것:
```
[Errno 98] error while attempting to bind on address ('0.0.0.0', 18081): address already in use
```

### 주요 로그 패턴:
| 패턴 | 의미 | 조치 |
|------|------|------|
| address already in use | 포트 점유 | 프로세스 종료 후 재시작 |
| Scheduled restart job | 재시작 루프 | `RestartSec` 간격 확인 |

---

## ⚙️ hermes-llm-proxy.service systemd 설정

### 권장 설정 (2026-09-09 추가):
```ini
[Unit]
Description=Hermes LLM Proxy (NVIDIA + Alibaba)

[Service]
Type=simple
ExecStart=...
Restart=always
RestartSec=5
KillSignal=SIGTERM

[Install]
WantedBy=default.target
```

---

## 🔄 복구 후 검증

### 포트 충돌 복구 후:
1. `systemctl --user status hermes-llm-proxy.service` → active (running)
2. `ss -tlnp | grep 18081` → LISTEN 상태 확인
3. `journalctl --user -u hermes-llm-proxy.service | grep "Application startup complete"` → 정상 부팅 확인

---

## ⚠️ 자주 발생하는 함정

### 함trap 1: 포트 점유로 인한 503
- 기존 프로세스가 종료되지 않아 새 프로세스가 파견 실패
- `ss -tlnp`로 누가 점유 중인지 확인 필수

### 함trap 2: 과도한 RestartSec
- `RestartSec=5`는 stale session 재발 위험
- Telegram 경우 `RestartSec=310` 권장