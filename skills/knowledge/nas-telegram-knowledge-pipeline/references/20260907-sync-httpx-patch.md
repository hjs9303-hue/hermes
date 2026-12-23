# 2026-09-07 Sync httpx 패치 기록

## 문제
채널 24 (21,289 images) 파이프라인이 차단됨. 프록시에 연결은 되나 응답이 없음.

## 근본 원인
`nas_universal_image_analyzer.py`의 `analyze_image()`가 `asyncio.new_event_loop()` + `httpx.AsyncClient` 패턴을 사용하여 프록시에 호출할 때 이벤트 루프 충돌로 `httpx.ReadTimeout` 발생.

## 해결
`nas_universal_image_analyzer.py` 패치:
1. `asyncio.new_event_loop()` + `httpx.AsyncClient` → `httpx.Client(timeout=httpx.Timeout(60.0, connect=30.0))`로 전환
2. 모든 print 문에 `flush=True` 추가 (stdout block-buffering 해결)
3. `process_channel()` 루프에서 5개마다 `save_state(channel_id, state)` 호출 추가
4. 중복 print 제거

## 검증 결과
- `--limit 5` 테스트: `/tmp/nas_channel_24_state.json` 생성 확인 (`saved=50, failed=15, total_processed=65`)
- Proxy health: `nvidia: True, nous: True`
- 동시 프로세스 5개(`--limit 10` 배치) 정상 작동

## 교훈
- `asyncio.new_event_loop()` + `httpx.AsyncClient` → `httpx.ReadTimeout`이 proxy blocking의 #1 원인
- `flush=True` 없이 file-redirected stdout은 보이지 않음
- `save_state()` 주기적 호출로 크래시 시 데이터 손실 방지
- 5개 동시 `--limit 10` 배치 > 1개 `--limit 100` 프로세스