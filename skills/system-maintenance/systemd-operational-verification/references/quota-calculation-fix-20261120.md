# 안티그래비티 쿼터 계산 정확도 수정 패턴 (2026-11-20)

## 문제
대시보드 `/api/bots/quota`에서 `content` 필드만 토큰으로 계산 → 실제 사용량 대폭 과소계산

| 봇 | 수정 전 | 수정 후 |
|-----|---------|---------|
| 1호기 | 96% | **137%** |
| 2호기 | 82% | **128%** |
| 3호기 | 94% | **148%** |
| 4호기 | 83% | **128%** |

## 원인
`transcript.jsonl` 한 줄 전체가 토큰 단위인데, `d.get("content", "")`만 봄
- 시스템 프롬프트, 메타데이터, tool_calls, reasoning 등 `content` 외 필드 누락
- JSON 라인 전체 문자 수가 실제 토큰 사용량과 근사

## 수정 코드
```python
# 기존 (server.py line 2164-2165)
content = d.get("content", "")
length = len(content) if isinstance(content, str) else 0

# 수정
# 전체 라인 문자 수로 토큰 추정 (기존 content만 보면 누락됨)
length = len(line)
```

## 효과
- 주간/일일 토큰, 쿨다운, 턴당 호출수 모두 정확 반영
- 11/23(월) 리셋 전까지 정확한 모니터링 가능
- 1호기 일일 552% 초과 등 실태 정확히 파악

## 검증
```bash
# 수정 전후 비교
curl -s http://127.0.0.1:8082/api/bots/quota | python3 -c "
import json, sys
d = json.load(sys.stdin)
for k, v in d['bots'].items():
    print(f\"{k}: week={v['week']['pct_used']}% day={v['day']['pct_used']}%\")
"
```

## 관련 파일
- `/home/fred9303/.hermes/services/runtime/dashboard/server.py` (line 2164-2165)