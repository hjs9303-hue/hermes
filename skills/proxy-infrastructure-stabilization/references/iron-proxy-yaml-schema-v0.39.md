# Iron-Proxy YAML Schema v0.39.0

## 📋 필수 필드

| 필드 | 타입 | 필수 | 설명 |
|------|------|------|------|
| `tunnel_port` | int | ✅ | 프로록시 터널 포트 (9090 권장) |
| `management` | dict | ✅ | 관리 인터페이스 |
| `management.listen` | string | ✅ | 관리 HTTP 기본주소 |
| `management.api_key_env` | string | ✅ | 관리 API 키 환경변수 |
| `secrets` | list | ✅ | 비밀키/토큰 설정 |

---

## 🔐 secrets 구조

```yaml
secrets:
  - source:
      type: env        # 반드시 env
      var: NVIDIA_API_KEY  # 환경변수명
    replace:
      proxy_value: nvidiatest  # 교체값
    rules:
      - hosts: ["nvapi.nvidia.com"]  # 타겟 호스트
```

---

## 🚫 금지 필드 (v0.39.0 미지원)

- `allowlist` ❌
- `dns` ❌  
- `listen.tunnel_listen` ❌
- `ca_cert` ❌
- `ca_key` ❌

---

## 🧪 검증 예시

```bash
# 실행 테스트 (dry-run 없음, 실제 실행)
iron-proxy -config proxy.yaml

# 정상 실행 시
INFO: Tunnel listening on 0.0.0.0:9090
INFO: Management listening on 127.0.0.1:9092
```