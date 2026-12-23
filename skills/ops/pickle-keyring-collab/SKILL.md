---
name: pickle-keyring-collab
description: "피클·키링·헤르메스 3자 협업과 3단(공유/내부/외부) 구조: /events 선점, 메시지함, 작업일지."
index_description: "피클↔키링↔헤르메스 3자 분업: 선점(running) 선언 → 작업 → done 이벤트 + 작업일지. 메시지함으로 보조 지시."
trigger:
  - "협업 작업 시작"
  - "3단 구조"
  - "내부/외부 구조"
  - "키링이랑 겹치나"
  - "선점 선언"
  - "이벤트 남겨"
  - "작업일지 써"
  - "메시지함 확인"
  - "pickle keyring collab"
category: meta
status: active
metadata_version: "1.2"
related_skills:
  - skill-router
  - hermes-inside-outside
---

# pickle-keyring-collab — 피클 · 키링 · 헤르메스 3자 분업

## 0. 누가 무엇인가

| 주체 | 정체 | 하는 일 |
|---|---|---|
| **피클** | 지우 님의 AI 비서(**외부 에이전트**, 이 서버 밖) | 웹·브라우저 조사, 수식·표 눈검수, 최종 PDF·요약본 제작, 브리지·헤르메스 내부 작업 지시 |
| **키링** | 지우 님의 또 다른 AI 에이전트(**별도 외부 에이전트**, N100을 경유해 붙는다) | 대시보드·크론·서비스·봇·게이트웨이 점검과 수정, NAS 파일 실측·정리 대장, `/events`·메시지함 감시 |
| **헤르메스** | **N100 로컬 엔진·크론**(`jiwoo-server`의 `hermes` CLI, 게이트웨이, systemd 타이머) | 피클·키링이 공용으로 쓰는 실행 엔진. 협업의 "당사자"가 아니라 **둘이 함께 쓰는 작업대** |

```
 [지우 님]
    │ 대화
    ▼
 [피클]  ──(브리지 /hermes·PUT·GET)──┐
    │                                ├──► [헤르메스 · N100 로컬 엔진/크론] ──► NAS
 [키링]  ──(브리지 /hermes·PUT·GET)──┘              │
    └────────► /events (공용 장부) ◄───────┘   04_에이전트_협업/ (공용 기록)
```
- **브리지(8090)는 헤르메스가 아니라 둘의 공용 출입구**다. `/events`는 LLM을 거치지 않아 0.1~0.3초에 끝나고, `/hermes`는 헤르메스 에이전트를 깨워 명령을 돌린다(동시 2개 제한·busy).
- 헤르메스는 스스로 판단해 협업하지 않는다. **피클과 키링이 선점(claim)하고 기록해 둘 뿐**, 그 기록을 둘 다 읽는다.
- 상위 규약: `04_에이전트_협업/공유/2026-12-11_키링피클_협업프로토콜.md`(v2·키링 작성), `…/2026-12-11_피클_브리지_events_API_안내.md`(이벤트 규격). 이 스킬은 그 둘의 실행판이다. **규약이 바뀌면 파일이 정본이고 이 문서는 따라간다.**

## 0-1. 3단 구조(공유/내부/외부)
- 1층 공유: 규칙·정본·결정·인수인계·메시지함·이벤트 장부. 위치는 `04_에이전트_협업/공유`.
- 2층 내부: 헤르메스 N100(`profiles/*`, `runtime/`, 타이머). 활성 프로필의 `SOUL.md`는 `governance/SOUL_COMMON.md`를, `skills`는 `~/.hermes/skills`를 가리키는 심링크여야 한다. 복사본을 만들지 않는다.
- 3층 외부: 피클·키링. 브리지 8090, 자기 폴더(`피클/` 또는 `키링/`)에 작업일지, `공유/메시지함/`에 지시·답장, `/events`에 시작/끝.
- 내부→외부: 메시지 파일 저장 + `/events` running 한 줄. 외부→내부: 답장 파일(`reply_to`) + `/events` done.
- 구조·규칙 공지는 정본 문서 1개만 만들고 README가 그 자리를 가리키게 한다. 사본/복본을 늘리지 않는다.
- 공지의 실제 적용은 답장/완료 이벤트 전까지 확인 안 됨으로 둔다. "공지 보냄"과 "적용됨"을 구분한다.
- 상태 파일과 이벤트가 다르면 최신 이벤트를 우선하되 차이를 기록한다. 상태 파일은 갱신 지연될 수 있다.
- 요청 없이 쉬는 사람을 깨우지 않는다. 이름/상태 파일만으로 쉬는 사람을 단정하지 말고 최근 이벤트를 본다.
- 3단 배치/확인 표는 `references/three-tier-agent-map.md`.
- 협업 보고는 결론 한 줄 → 실측 숫자 → 확인 방법 → 아직 확인 안 된 것 → 다음 행동. 기본 보고에 파일 경로/도구 목록을 나열하지 않는다.

## 1. 준비값

```bash
BRIDGE=http://127.0.0.1:8090      # N100 안에서. 밖(피클·키링)에서는 https://<터널주소>
TOKEN="${PICKLE_BRIDGE_TOKEN}"    # 브리지 Bearer 토큰. 값은 파일·보고서에 평문으로 쓰지 않는다
HUB="/mnt/nas_10tb/hermes/04_에이전트_협업"
```

## 2. 작업 전 — 선점 확인 (중복 금지의 핵심)

```bash
# ① 최근 2시간 이벤트 (선점·done·메시지)
curl -s -H "Authorization: Bearer $TOKEN" "$BRIDGE/events?limit=30" | python3 -m json.tool

# ② 공용 규약·최근 기록
cat "$HUB/README.md"
ls -lt "$HUB/피클" "$HUB/키링" "$HUB/공유/메시지함" 2>/dev/null | head -20
```
판단:
- 같은 범위의 `running` 이벤트(`task`가 `선점: …`)가 **2시간 안**에 있으면 → 그 일은 **잡지 않는다**. 메시지함으로 상대에게 넘기거나, 그 이벤트의 `files`만 읽어 이어받는다.
- 내가 잡으면 **바로 선점 선언**을 올린 뒤 시작한다.

```bash
curl -s -X POST "$BRIDGE/events" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"source":"hermes","task":"선점: 610제 1~40쪽 OCR","status":"running",
       "summary":"범위: 1~40쪽 · 산출물: text.txt + 수식 PNG. 끝나면 done으로 닫음"}'
```
- `source`는 이벤트를 남기는 주체다: 피클이 지시해 헤르메스가 돌린 작업이면 `hermes`, 키링 쪽이면 `keyring`, 피클이 직접(브리지 밖) 처리했으면 `pickle`.
- **피클과 키링이 같은 파일·서비스를 동시에 만지지 않는다.** 겹치는 일(예: NAS 스캔 정리)은 한쪽만 쓰기를 잡고 다른 쪽은 읽기 전용.
- 이벤트에 의존하지 않는다. 티켓 파일의 `claimed_by`는 진행 중이라는 뜻이 아닐 수 있다. 결과나 마지막 기록이 있는지 먼저 확인하고, 선작업이 빈손으로 잡혀 있으면 본 작업이 막히므로 본 작업을 잡기 전에 그 파일과 기록을 보고 담당에게 묻는다.

## 3. 보조 지시 — 메시지함

- 경로: `$HUB/공유/메시지함/YYYY-MM-DD_HHMM_<보낸이>_<받는이>_<제목>.md`
- 보낼 때: 메시지 파일 저장 **+** `/events`에 `running` / `task: "메시지함: <파일명>"` 동시 등록.
- 받을 때: 처리 → `reply` 파일(`reply_to: <원본 파일명>`) → `/events`에 `done`.
- `kind`: `info`(읽고 ack) · `request`(처리 필요) · `ack` · `result`. `to: user`는 지우 님 확인이 필요한 것.
- 키링은 2시간 점검(`hermes-factory-monitor`) 첫 동작으로 `/events` 확인 + 선점 만료 + 메시지함 미처리를 처리한다. 피클 쪽은 감시 스크립트(`check.sh`)가 새 글 있을 때만 피클을 깨운다 — 새 글이 없으면 호출 0건.

## 4. 작업 후 — 이벤트 + 작업일지 (둘 다)

### 4-1. `/events` 한 줄 (기계가 읽는 장부)

```bash
curl -s -X POST "$BRIDGE/events" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"source":"hermes","task":"610제 OCR 1~40쪽","status":"done",
       "summary":"40쪽 OCR, 수식 12쪽 PNG, 3쪽 판독불가로 사람 검수 필요",
       "files":["/mnt/nas_10tb/hermes/04_에이전트_협업/키링/2026-12-11_610제_OCR.md"]}'
# → {"ok":true,"count":1,"ts":"2026-12-11T03:20:00+09:00"}
```
- 규격: `source` · `task` · `status`(`running`|`done`|`failed`|`blocked`) · `summary` · `files`(배열). 그 밖의 필드는 그대로 보존된다.
- `ts`는 서버가 Asia/Seoul(ISO8601)로 붙인다. 보내면 `ts_client`로 남는다.
- 배열을 보내면 여러 건을 한 번에 append. `threading.Lock`+`fsync`라 동시에 써도 줄이 깨지지 않는다.
- 저장 위치: `$HUB/events.jsonl` (한 줄 = 한 이벤트). 무인증 401, `/ping`만 무인증.
- **토큰·API 키·개인정보를 `summary`에 쓰지 않는다.** 키 이름·해시 앞자리까지만.

### 4-2. 작업일지 (사람이 읽는 기록)

파일명은 **`YYYY-MM-DD_HHMM_<작성자>_<주제>.md`**, 첫 줄 제목에 작성자를 `[피클]`·`[키링]`으로 명시한다(프로토콜 v3).
`$HUB/키링/` (키링이 잡은 일) · `$HUB/피클/…` (피클이 잡은 일) · 공용 판단·프로토콜은 `$HUB/공유/`. 메시지함은 `$HUB/공유/메시지함/`.

```markdown
# <주제> (YYYY-MM-DD HH:MM)

## 한 일
- ...

## 근거
- 명령/출력 요약, 파일 경로, 쪽수, 소요 시간

## 결과
- 성공/부분/실패 + 실제 수치(건수·용량·쪽수)

## 남은 일 / 다음 사람에게
- ...
```

## 5. API가 죽었을 때 (fallback)

`POST /events`가 5xx·타임아웃이면 파일에 직접 append 한다(줄 깨짐 방지 `flock`).

```bash
flock "$HUB/.events.lock" python3 - "$HUB/events.jsonl" <<'PY'
import json,sys,datetime
ts=datetime.datetime.now().astimezone().isoformat(timespec="seconds")
open(sys.argv[1],"a",encoding="utf-8").write(json.dumps(
  {"source":"hermes","task":"...","status":"done","summary":"...","ts":ts},ensure_ascii=False)+"\n")
PY
tail -1 "$HUB/events.jsonl"    # 실제로 들어갔는지 확인
```
- **브리지를 재시작하지 않는다.** 재시작은 다른 쪽 작업과 정면 충돌한다(2026-12-10 ~ 12-11 실제 사고). 복구는 별도 합의 사항이고, 이 스킬의 의무는 기록을 남기는 것까지다.
- `/hermes`가 `503 busy`면 실패가 아니라 **동시 실행 2개 제한**이다. 30초~1분 뒤 재시도하고, 결과는 어차피 NAS 파일로 확인한다.

## 6. 안전 규칙 (프로토콜 v2 §5 그대로)

- 설정·코드 수정 전 백업, 수정 뒤는 **파일 실측**으로 검증. 미검증은 "미확인"으로 명시.
- 토큰·API 키 평문 기록 금지(키 이름·해시 앞자리만).
- `backups/`, 브리지·`cloudflared` 프로세스 임의 중지 금지.
- **NAS는 심볼릭 링크를 지원하지 않는다** → 폴더 이동은 `tar`로.
- `pickle_bridge.py`·`gateway_topology.py` 같은 공용 코드는 이 스킬 범위 밖(별도 승인).

## 7. 브리지 자체 점검 (감시와 구분)

- `/ping`만 보지 않는다. `/ping`은 프로세스만 확인하고 중심 기능은 `/events`가 따로다. `/ping`이 200이어도 `/events`가 5xx이거나 타임아웃이면 고장이다. 토큰을 붙여 `/events?limit=1`이 200인지 확인하고, 토큰이 없으면 401은 '프로세스가 응답한다'는 뜻일 뿐 중심 기능 검증이 아니다.
- 재시작 이력부터 본다. 최근 10분 재시작이 3회면 자동 복구가 멈춘 상태이니 재시작하지 말고 기록만 남긴다. 연속 실패 1회로 재시작하지 않는다. 느린 `/events`를 고장으로 오판하면 재시작이 더 긴 중단이 된다.
- 브리지 재시작은 다른 에이전트의 작업과 정면 충돌한다(5절). 관련 티켓이 진행 중이면 재시작 대신 '응답 코드·지연·최근 재시작'을 적어 넘긴다. 재시작 자체는 별도 합의 사항이다.
- 세부 명령과 로그 읽는 법은 `references/bridge-health.md`에 있다.
- 내부 선작업 루프는 `prework-supply-loop` 스킬을 따른다. 브리지가 공개 주소/터널 뒤에 있으면 같은 참고 자료의 공개 주소 절을 먼저 본다.

## 8. 하지 않는 것

- 다른 주체의 이벤트·작업일지·메시지 수정·삭제(읽기만). 답은 `reply` 파일로.
- 끝난 작업을 `done`으로 닫지 않고 방치(2시간 점검에서 만료 대상이 된다).
- 남의 선점 범위를 "내가 더 잘하니까" 잡는 것 — 먼저 메시지함으로 묻는다.
