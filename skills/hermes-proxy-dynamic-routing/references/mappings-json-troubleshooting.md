# iron-proxy mappings.json 문제 해결 가이드

## 문제

hermes egress setup 실행 시:
```
AttributeError: 'list' object has no attribute 'get'
  at line 1438: for item in payload.get("tokens", []):
```

## 원인

mappings.json이 **리스트 형태**로 존재했으나,  
`load_mappings()` 함수는 **딕셔너리 구조의 `tokens` 배열**을 기대합니다.

## 올바른 구조

```json
{
  "tokens": [
    {
      "proxy_token": "nvidiatest",
      "env_name": "NVIDIA_API_KEY",
      "upstream_hosts": ["nvapi.nvidia.com"],
      "match_headers": ["Authorization"],
      "alias_env_names": []
    }
  ]
}
```

## 잘못된 구조 (예시)

```json
[
  {
    "proxy_token": "nvidiatest",
    "real_env_name": "NVIDIA_API_KEY",  // ❌ wrong key
    "upstream_hosts": ["nvapi.nvidia.com"],
    "match_headers": ["Authorization"]
  }
]
```

## 해결책

1. mappings.json을 올바른 구조로 교체
2. 또는 기존 파일 백업 후 hermes egress setup 재실행

```bash
rm ~/.hermes/proxy/mappings.json
hermes egress setup --tunnel-port 9092 --restart
```

## 주의사항

- 프로필별 `~/.hermes/profiles/*/proxy/mappings.json`도 동일하게 수정 필요
- `real_env_name` 대신 `env_name` 사용
