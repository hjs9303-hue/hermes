# 안티그래비티 봇 헬스체크 고도화 패턴 (2026-11-20)

## 고아 프로세스 감지
- `ps -eo pid,ppid,rss,pcpu,args` 구조화 출력으로 PPID=1 감지
- `orphan_pids` 배열로 API 응답에 포함
- `healthy` 판정: `active=true` **AND** `orphan_pids=[]` 둘 다 만족해야 정상

## 쿼터 계산 정확도
- `transcript.jsonl` 전체 라인 길이(`len(line)`)로 토큰 추정
- 기존 `content` 필드만 볼 때보다 30-50% 더 정확
- 주간/일일/쿨다운/턴당 호출수 모두 실측 반영

## 자동 복구 트리거
- `GET /api/bots/health?auto_heal=true` 호출 시
  - 게이트웨이 비정상 → `systemctl restart hermes-gateway.service`
  - 브리지 비정상 → 해당 systemd 서비스 재시작
  - **고아 프로세스 존재 → `kill -9` 즉시 정리 + `healed` 기록**

## 대시보드 헬스체크 API 응답 예시
```json
{
  "status": "success",
  "gateway": {"active": true, "process_count": 1, "pids": [1872583], ...},
  "bridges": {
    "hermes_antigravity_bot": {
      "name": "안티그래비티 1호기",
      "active": true,
      "memory_mb": 63,
      "cpu_percent": 0.5,
      "pids": [1820464],
      "orphan_pids": [1820464],
      "process_count": 1
    }
  },
  "warnings": [
    {"target": "hermes_antigravity_bot", "type": "orphan_process", "orphan_pids": [1820464], ...}
  ],
  "summary": {"total": 6, "healthy": 2, "warnings": 4, "healed_count": 0}
}
```