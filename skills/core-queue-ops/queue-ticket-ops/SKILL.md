---
name: queue-ticket-ops
description: 백로그 티켓 발급·보류 해제·완료 마감 시 앞머리(---)·ready·owner·return_count 규격을 일관되게 지키는 공용 큐 운영 스킬.
---

# queue-ticket-ops (티켓 입출구 표준)

## 언제 쓰나
- `local_queue/백로그_큐/대기/`에 티켓을 새로 발행하거나, `보류/`에서 복귀시키거나, `완료/총괄팀/`으로 마감할 때.

## 필수 규격
1. **앞머리(`--- ... ---`) 필수 필드**: `id`, `title`, `status`, `owner`, `prio`, `ready`.
2. **보류→대기 복귀 시**: `status: "대기"`, `ready: true`, `owner: "any"`, `return_count: 0`, `rework_count: 0`, `blocked_reason: ""`, `hold_reason: ""` + 하단 1줄 해제 근거.
3. **완료 마감 시**: 실제 검증 근거(명령·수치·`rc=0`)를 하단에 적고 `완료/총괄팀/`으로 이동.
4. **전수 점검 시**: 파일 앞부분만 잘라 읽지 말고 닫는 `---`까지 전체 frontmatter를 파싱.

## 실시간 버스 소통 (261222-CORE-014, core-queue-ops 흡수)
- 신규 폴더·타이머·데몬 금지. 실물 기준(2026-12-22 실측): 티켓에 적힌 `/status/live`·`/ask` 경로는 실물에 없다.
- `live_daemon.py`(:8088, 127.0.0.1): `GET /ping` → `{"ok":true,"service":"hermes-live-daemon-v2"}`. 질의는 `GET /?q=<질문>` 또는 `POST / {"q":"<질문>"}`.
- 일꾼에게 긴급 전달은 질의문 `ask <일꾼> <메시지>` 형식이며, 내부에서 `live_comm.ask_worker`가 team_bus 발행 + Redis urgent 큐 적재 + (꺼져 있고 한도 아니면) 기동을 한다.
- `live_redis_bus.py`(Redis :6379): `push_urgent(worker_id,msg)`는 `urgent:<id>` 큐에 넣고 `board:events`에 알린다. 받는 쪽은 `pop_urgent`/`check_urgent`로 꺼내야 하며, 넣었다고 읽었다는 뜻이 아니다.
- 하트비트: `heartbeat(worker_id,ticket_id,state)` TTL 15초, `is_alive`/`list_alive_workers`로 확인. 끄는 스위치 `REDIS_LIVE_V1=0`, 무료 AI 답 끄기 `LIVE_AI_TIER2=0`.
- 긴급 메시지에 비밀값 금지(버스 쪽에서 일부 패턴은 가려지나 믿지 않는다). 중간 수정 지시는 urgent로 보내되, 티켓 본문·진행 기록에도 같은 내용을 남겨 큐를 놓쳐도 복구되게 한다.

## 연계 검수 (runtime-verify-no-silent-fail)
- 큐·루틴(`rXX`) 추가/수정 전 `zero_routines.py --only=r62`로 번호 충돌 및 `import *` `_헬퍼` 누락 0건을 확인한다.
