> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: youtube-textbook-delivery
description: YouTube 링크 1개 → 교재 생성 → 교재 직접 출력 워크플로. 파이프라인 정상 경로를 이미 확정한 환경에서, 유튜브 링크만 받으면 교재 9섹션을 생성해서 사용자에게 전달한다.
index_description: YouTube 링크 → 자동 교재 생성 → 교재 직접 출력.
trigger:
- 유튜브 링크
- 교재 생성
category: knowledge-storage
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- knowledge-pipeline-closure-verification
- news-event-ingestion
- news-knowledge-pipeline-operations
- evidence-first-cleanup
- v2-canonical-path-consolidation
---

# YouTube Textbook Delivery

## 목적
유튜브 링크 1개를 받아 교재를 생성하고, 교재 전체를 사용자에게 직접 출력한다. 파이프라인 운영 상태 확인이 아니다. 운영 경로는 이미 확정되어 있고, 이제는 링크 → 교재 출력을 빠르게 수행하는 게 목적이다.

## 사전 조건
- `youtube-knowledge-pipeline-operations` 스킬로 파이프라인이 이미 정상 경로로 확인된 환경.
- `_state_db_path()`가 단일 canonical 경로(`runtime/state/<profile>/state.db`)를 반환한다.
- gateway worker가 `common.env`을 상속해서 5435 write 경로가 정상이다.
- `textbook_builder.py`가 정상 동작하며 `rule_version: 3.0` 교재 규칙을 준수한다.
- LLM 프록시(`localhost:18081`)가 건강 상태(`/health` 200, `/v1/models` 정상)를 확인해야 한다.

## 실행 경로
```
유튜브 링크 수신
→ youtube_pipeline.py single
→ asset_saved 또는 existing_asset
→ textbook_builder.py <video_id>
→ knowledge/textbooks/general/<video_id>.md
→ 교재 전체 내용을 사용자에게 출력
```

## 핵심 규칙
1. 링크만 받으면 교재를 출력한다. 별도 교재 생성 요청이 없어도 기본 산출물은 교재다. (운영 상태 보고서 작성 금지)
2. 원본 자막은 별도 경로에 보존한다. `governance/knowledge/YOUTUBE/<video_id>.md`는 원본 정본으로 건드리지 않는다.
3. 교재에 원본 대본을 넣지 않는다. 9섹션 구조로 재작성한 내용만 출력한다.
4. 내부 마커를 노출하지 않는다. `[원본]`, `[정리]`, `[해석]` 등은 최종 출력에서 제거된다.
5. 교재 저장 위치 정본: `knowledge/textbooks/general/<video_id>.md` 가 단일 정본이다.
6. 섹션별 역할을 엄격히 분리한다. 같은 사실·숫자·주장을 여러 섹션에서 반복하지 않는다.
7. 원본 대본의 문장 순서를 따라가지 않는다. "인용 → 설명 → 다시 요약" 구조를 제거한다.
8. 숫자는 본문보다 `핵심적으로 알아둘 것`에 집중하고, 본문에서는 개념과 논리 흐름을 우선한다.
9. `화자의 전망과 주장`에는 미래 전망과 시나리오만 모은다. 과거 사실은 넣지 않는다.
10. 교재는 전문가용 분석 보고서가 아니라, 선생님이 학생에게 순서대로 가르쳐주는 책처럼 쓴다.
11. `내용을 쉽게 풀어 설명`은 영상 시간순 요약이 아니다. 개념 → 일상의 친숙하고 재미있는 비유 → 원인과 메커니즘 → 결과 순으로 문단을 나누어 시각적 호흡을 살린다.
12. 마크다운 과장 서식 절대 금지: 소제목 기호(`###`, `##`, `#`)이나 강조용 별표(`**`, `***`)를 본문과 제목에 절대 사용하지 않는다. 읽기 편한 일반 줄글, 순서 번호(`1. 2. 3.`), 세부 하이픈(`-`)으로만 여백과 구조를 잡는다.
13. 복습 섹션(Section 9) 완결성: 질문만 덧져두지 않고, 각 질문마다 독자가 바로 읽고 체화할 수 있도록 일상의 쉽고 재미있는 비유를 곁들인 [정답 및 해설]을 반드시 함께 제공한다.
     - **복습 형식 제한 (검증 필수)**: 복습 섹션 내에서 어떤 `#` 헤더(`#`, `##`, `###`, `####`, `#####`)도 사용 금지. `####`도 `###` 패턴에 매칭되어 verification에서 "과도한 마크다운 헤더" FAIL 처리됨. 순번 목록(`1. 2. 3.`) 또는 평문으로 작성.
     - **복습 강조 금지**: `**볼드**` 사용 금지. 별표 강조 없이 일반 텍스트로 작성.
     - 복습은 5개 하위 섹션으로 구성: 핵심 요약 → 질문과 답변 → 사례 연구 → 핵심 질문(자기 점검용) → 실전 액션 아이템
14. 태그 메타데이터 완전 격리: 태그나 키워드는 사용자 본문 화면에 절대 노출하지 않고 DB `tags` JSONB 필드로만 격리 저장한다.
15. 봇 채널 라우팅 엄격 분리:
    - 사용자 질의 응답 및 대화 중 요청받은 파일은 현재 요청의 원본 프로필과 동일한 봇 대화창으로만 전송한다. 특정 봇 이름을 기본값으로 추정하지 않는다.
    - 전송 전 대상 프로필의 토큰으로 `get_me()`를 호출해 실제 봇 ID·username을 확인하고, 요청 원본 프로필과 다르면 전송하지 않는다.
    - `@dispatch_hermes_bot`은 백그라운드 크론·자동 배치 알림용이다. 사용자 대화의 파일이나 답변을 dispatch 봇으로 우회하지 않는다.
    - Codex·Antigravity·메인 AI는 각각 독립 세션으로 취급하며, 공통 CLI 기본 토큰·환경변수·supervisor 경로를 파일 전송에 사용하지 않는다.

## LLM 호출 장애 처리 (2026-09-18 학습)

`textbook_builder.py` 실행 시 LLM 호출이 타임아웃(124)되거나 HTTP 504 에러가 발생하는 경우:

### 원인 진단 순서
1. 게이트웨이 프로세스 존재 여부 확인: `ps aux | grep gateway`
2. LLM 프록시 상태 확인: `curl -s http://localhost:18081/health` → 200인지
3. 모델 확인: `curl -s http://localhost:18081/v1/models` → 모델 목록 반환 여부
4. 직접 테스트: `curl -s -X POST http://localhost:18081/v1/chat/completions -d '{"model":"nvidia/nemotron-3-ultra-550b-a55b","messages":[{"role":"user","content":"테스트"}],"max_tokens":50}'`
5. `textbook_builder.py`가 `_call_llm()`에서 타임아웃 발생 시, 프록시 자체가 응답 지연 중일 가능성 높음

### 임시 우회 (수동 LLM 호출)
`textbook_builder.py`가 실패한 경우, `textbook_prompt.py`의 `get_system_prompt()`와 프롬프트를 직접 활용해 `httpx`로 수동 호출 가능:
- `/tmp/textbook_prompt.txt`에 프롬프트 저장 후 `textbook_prompt.py` import
- `http://localhost:18081/v1/chat/completions`에 `model`, `messages`, `temperature`, `max_tokens` 직접 전달
- `textbook_prompt.py::get_system_prompt()` 시스템 프롬프트 확보

### 주의사항
- 프록시가 504 `proxy request deadline exceeded` 반환 시, 요청이 너무 크거나 모델이 과부하 상태
- 8192 tokens 이상 요청 시 504 확률 높음 → 4096 tokens로 시도
- retry 시 `temperature`와 `max_tokens` 동일하게 유지
- 504가 반복되면 gateway 재시작 필요: `systemctl --user restart hermes-gateway.service`
- gateway 재시작 후 반드시 `/health` 확인 후 재시도

### 모델 간 품질 차이 (2026-09-18 실측)
nemotron(550b): 124s 타임아웃 → 504, 응답 없음.
gemma-4-31b: 124s 타임아웃 → 504.
kimi-k3: 124s 타임아웃 → 504.
diffusiongemma-26b: 10.7s 응답 → 200, 결과 3164 chars but 품질 낮음 (내용 반복 패턴).
llama-3.2-11b-vision: 26-56s 응답 → 200, 결과 1952-2733 chars but 품질 낮음 (표현 반복, 내용 얕음).

→ 프록시 504는 모델 과부하이지 프롬프트 문제 아니다. 같은 프롬프트로 3회 연속 실패하면 다른 모델 전환 시도.

### Dispatcher Cooldown 풀 소진 (2026-09-26 학습)

**증상**: `공통 dispatcher 호출 실패: Nous secondary is not configured`
**원인**: `textbook_builder.py`가 `task_type="youtube_textbook"`로 호출하면 `NousRouter.select_model()`이 `document`/`reasoning` capability 풀을 찾는데, 해당 풀 전체가 cooldown 상태이면 `model=None` → `_call_nous_secondary`에서 `"Nous secondary is not configured"` 반환.
**즉각 원인**: `_call_nous_secondary`는 `task_type in ["general", "cron"]`일 때만 `prefer_fast=True`라 fast pool을 선택. `youtube_textbook`은 해당되지 않아 analysis pool 전체가 cooldown되면 fallback 불가.
**수정**: `textbook_builder.py` `_call_llm()`에서 `classification`이 `document`/`reasoning`이면 `task_type="general"`로 라우팅해 fast pool을 우선 선택하도록 변경.
**영향**: `youtube_textbook` capability가 cooling에서 해제되면 다시 해당 task_type으로 복귀 가능. 수정은 경로 우회이지 라우팅 정책 변경 아님.
**확인**: `curl -s http://localhost:18081/health` → 200, 모델 선택 테스트로 `general` pool fast 모델 반환 여부 확인.

## Textbook Verification 규칙 (2026-09-19)

`textbook_verify.py::verify_result()`는 교재 구조 유효성을 자동 검증한다.

### 검증 항목
- 필수 9개 섹션 존재 여부
- 각 섹션 최소 분량 (자/영상별 상이, 최소 8,000자 기준)
- 투자 안전 규칙 위반 여부 (투자 행동 권고, "해야 한다" 직접 지시)
- 마크다운 과장 서식: `#`, `##`, `###`, `####` 등 헤더 및 `**` 볼드 사용 금지
- 내부 마커(`[원본]`, `[정리]`, `[해석]`, `[검증 필요]`) 노출 여부

### 복습 섹션 검증 주의사항 (2026-09-19 학습)
- 복습 섹션(`## 복습`) 내에 `#` 계열 헤더(`###`, `####`, `#####`) 사용 시 "과도한 마크다운 헤더" FAIL 처리됨
  - `####`도 `###` 패턴(`### `)에 매칭되어 탐지됨 → 복습 내부에서 `####` 사용 불가
  - 순번 목록(`1. 2. 3.`) 또는 평문으로 작성
- 복습 섹션 내 `**볼드**` 사용 시 "강조용 별표" FAIL 처리됨 → 별표 강조 없이 일반 텍스트로 작성
  - 목록 항목의 `**키워드**`도 포함 대상
- verification 결과 FAIL 시 교재를 수정하고 재검증해야 함
  - 검증 통과 전까지 완료로 보고하지 않는다

## 실행 단계
### 1. 교재 생성 (F01 수정 적용 완료)
```bash
python3 ~/.hermes/scripts/knowledge_base/textbook_builder.py <video_id>
```
- 실제 운영 진입점은 `process_youtube_textbook` 래퍼다 (F01 계약 불일치 수정 적용됨).
- `bot.py`가 `process_youtube_textbook`을 호출하며, 반환 형식은 `{"ok": bool, "stage": str, "error": str, "pdf_path": str, "markdown_path": str}`이다.

### 2. 교재 출력
- 생성된 교재 파일 전체를 읽어서 사용자에게 전달한다.
- 9섹션이 모두 채워져 있는지 확인한다.
- `stage=completed`, 검증 결과, Markdown 경로, PDF 경로가 모두 확인되기 전에는 완료로 보고하지 않는다.
- LLM·빌더 실패 뒤 수동으로 만든 원고는 정본 교재로 보고하지 않고, 초안 또는 검토본으로 명시한다.

## 품질 체크리스트
- stage: asset_saved 또는 existing_asset
- postgres_saved: true
- index_ok: true
- 교재 파일이 knowledge/textbooks/general/<video_id>.md 에 존재
- 9개 섹션 존재
- 내부 마커 없음

## 장애 처리
### 교재 생성 실패
- textbbuilder.py가 실패해도 원본 asset은 저장되어 있으므로 파이프라인은 성공으로 간주한다.
- 나중에 video_id로 재실행 가능하다.

### LLM 호출 실패 (타임아웃/504)
- `textbook_builder.py`가 타임아웃(exit 124)이나 504 에러로 실패한 경우:
  1. 프록시 건강 상태 확인 (`curl localhost:18081/health`)
  2. 모델 목록 확인 (`curl localhost:18081/v1/models`)
  3. 직접 LLM 테스트 (`curl -X POST localhost:18081/v1/chat/completions`)
  4. gateway 재시작 후 재시도
  5. 그래도 실패하면 `textbook_prompt.py` + `httpx`로 수동 호출하여 교재 생성
- 파이프라인 실행(`youtube_pipeline.py single`)이 실패하면 교재 생성으로 진행하지 않는다.

### DB 저장 실패
- `_pg_connect()`가 None을 반환하더라도 `psycopg2.connect()`로 직접 저장 가능
- `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` env var를 직접 설정

## 금지
- 원본 asset 경로를 교재 생성과 섞어서 설명하지 않는다.
- 교재에 투자 권유·행동 지시를 추가하지 않는다.
- 파이프라인 운영 상태를 매번 재조사하지 않는다.
- LLM 장애 시 "잠시만 기다려주세요"만 보고 끝내지 않는다. 장애 진단 → 우회 방법 제시.

## YouTube 파이프라인 복구 패턴 (2026-09-23 학습)

### 자막 확보 실패 시 복구
`youtube_pipeline.py single`가 `transcript_unavailable`으로 실패하는 경우, 파이프라인 진입점이 아닌 수동 경로로 전환:
```bash
/home/fred9303/.venv/bin/python ~/.hermes/hermes-agent/skills/media/youtube-content/scripts/fetch_transcript.py "<url>" --language ko --text-only > /tmp/<video_id>_transcript.txt
```
- `youtube-transcript-api` 패키지 필요 (`uv pip install youtube-transcript-api`)
- `--language ko` 지정 없이 실행하면 `No transcript found` 오류 발생 가능
- 수동 확보한 자막으로 `_save_asset()` 직접 호출 가능 (asset 파일 + INDEX.md 업데이트)

### Bridge 개념 추출 실패 시
`save_youtube_asset_to_knowledge()`가 `PIPELINE_LLM_MODEL 미설정` 오류로 실패하면:
- 원인: `providers.yaml`에 `routing.tasks.investment_text.model` 미설정 또는 환경변수 `PIPELINE_LLM_MODEL` 부재
- 해결: LLM 라우팅 설정 확인 후 재시도. `export PIPELINE_LLM_MODEL="nvidia/nemotron-3-ultra-550b-a55b"`
- fallback 그룹핑은 키워드 매칭으로 `"지금"`, `"오늘은"` 같은 무의미한 그룹 생성 → 사용 불가
- **사전 검증**: `PIPELINE_LLM_MODEL` env 설정 여부를 `_save_asset()` 호출 전 체크. 미설정 시 `general` pool fast 모델로 자동 fallback

### Bridge DB 제약조건 실패 시 (2026-09-23 학습)
`save_youtube_asset_to_knowledge()`가 `non-canonical relation source blocked: youtube`로 실패하면:
- 원인: `save_to_5435.py`의 `_CANONICAL_RELATION_SOURCES`에 `'youtube'`가 누락됨. `normalize_source("youtube_knowledge_bridge")`가 `'youtube'`를 반환하는데 DB CHECK 제약조건이 이를 거부
- 해결: `save_to_5435.py` line 320에 `"youtube"` 추가 완료. `_save_asset()` 호출 전 `normalize_source()` 반환값이 `_CANONICAL_RELATION_SOURCES`에 존재하는지 사전 검증한다.
- DB 권한: `osuser`는 UPDATE 가능하지만 `ALTER TABLE` 불가 (owner: postgres). 코드 수정으로 우회
- 결과: 5개 concept, 5개 object, 3개 relation 생성 → `status: SUCCESS`

### 파이프라인 단계별 상태 확인
1. `youtube_pipeline.py single` → `fetch_failed`/`transcript_unavailable` 시 수동 복구
2. `_save_asset()` → YOUTUBE 디렉토리.md 파일 생성 확인
3. `save_youtube_asset_to_knowledge()` → LLM 설정 필요, 실패 시 개념 미저장
4. DB 제약조건 오류 → `_CANONICAL_RELATION_SOURCES`에 `'youtube'` 추가

## Pyc 캐시 stale 장애 (2026-10-02)

`process_youtube_textbook()`에 `force` 파라미터가 소스에 추가되었는데, `.pyc` 캐시가 stale하면 Gateway가 구버전 함수를 호출합니다.

**증상**: `process_youtube_textbook() got an unexpected keyword argument 'force'`

**원인**: `youtube_textbook_service.py` 수정한 후 `.pyc` 캐시가 갱신되지 않음. Gateway가 캐시된 구버전 바이트코드를 읽음. 캐시 타임스탬프가 소스보다 이전이면 무조건 원인 의심.

**수정**:
1. `rm ~/.hermes/scripts/knowledge_base/__pycache__/youtube_textbook_service.cpython-314.pyc`
2. Gateway 재시작 (Gateway는 자식 프로세스이므로 `systemctl restart` 불가 → 직접 프로세스 종료 후 자동 재시작)

**확인**: `python3 -c "import inspect; from scripts.knowledge_base.youtube_textbook_service import process_youtube_textbook; print(inspect.signature(process_youtube_textbook))"` → `force` 파라미터 존재 확인

## textbook_builder force 매개변수 계약 불일치 (2026-10-02)

`process_youtube_textbook(force=True)`로 호출하면 내부 `build_and_deliver_textbook`에 `force` 전달됨. 하지만 `textbook_builder.py`의 `build_textbook_sectionwise`에도 `force` 파라미터가 존재함에도 불구하고, LLM 호출 경로(`_call_llm` → 공통 dispatcher)가 `document`/`reasoning` capability 풀 cooldown 시 `Nous secondary is not configured` 오류를 반환.

**증상**: `공통 dispatcher 호출 실패: Nous secondary is not configured`
**원인**: `_call_nous_secondary`가 `task_type in ["general", "cron"]`일 때만 `prefer_fast=True`. `youtube_textbook` capability가 cooling 중이면 fast pool fallback 불가.

**수정**: `textbook_builder.py` `_call_llm()`에서 `classification`이 `document`/`reasoning`이면 `task_type="general"`로 라우팅해 fast pool 우선 선택. `youtube_textbook` task_type이 cooling 중이면 `_call_llm()`이 자동으로 `general` pool의 fast 모델을 선택하므로 `_call_nous_secondary` 호출 자체가 불필요해진다.

**확인**: `curl -s http://localhost:18081/health` → 200, `/v1/models` 정상 확인 후 재시도.

## F01 패턴: 호출자/구현체 계약 불일치 (2026-09-19, 수정 적용 완료)

세 bot이 `process_youtube_textbook`을 import하고, 실제 함수 `build_and_deliver_textbook`에 래퍼가 이미 적용됨. 반환 형식은 일괄 `{"ok": bool, "stage": str, "error": str, "pdf_path": str, "markdown_path": str}`으로 통일.

### 현재 상태 (2026-09-19 수정 적용)
- `build_and_deliver_textbook` 모든 return 경로에 `{"ok": bool, "stage": str, "error": str, "pdf_path": str, "markdown_path": str}` 반환
- `process_youtube_textbook` 래퍼 추가 완료: None→`{"ok": True, "stage": "completed"}`, 예외→`{"ok": False, "stage": ..., "error": ...}`
- `jiwoo_hermes_bot` 프로필 bot.py도 `process_youtube_textbook` 호출로 일관

### 패턴 (다른 파이프라인에도 동일 적용 가능)
1. 호출자가 import하는 함수 이름과 실제 정의된 함수 이름을 대조
2. 반환 형식: 호출자가 기대하는 키(setting/res.ok 등) vs 실제 반환 키(stage/status/ok) 교차 확인
3. 래퍼 함수로 계약 맞추기: 기존 함수 유지, 새 래퍼에서 기대 형식으로 변환
4. 래퍼에서 None→{"ok": True, "stage": "completed"} 매핑, 예외 경로도 {"ok": False, "stage": ..., "error": ...} 일괄 반환

## Telegram 카드뉴스/파일 전송 장애 패턴 (2026-10-02)

Gateway 재시작 후 `/textbook` 명령은 정상 동작하지만, 카드뉴스(MediaGroup)와 PDF 파일 전송이 Telegram API 404로 실패하는 사례가 발생했습니다.

**증상**: `sendMediaGroup` / `sendDocument` → `{"ok": false, "error_code": 404, "description": "Not Found"}`

**원인 분석**: 
- `send_textbook_card_news()`는 `profiles/hermes_antigravity_bot/.env`의 `TELEGRAM_BOT_TOKEN`을 사용하는데, 이 토큰이 JW 채팅방의 Bot 토큰이 아닐 수 있음
- `jiwoo_hermes_bot`의 실제 Bot 토큰은 `profiles/jiwoo_hermes_bot/.env`에 있음 (`TELEGRAM_BOT_TOKEN=<비밀값은 적지 않음>`)
- antigravity_bot의 토큰으로는 JW 채팅방에 전송 불가 (404)

**현장 해결법**: JW 채팅방에 전송하려면 `jiwoo_hermes_bot` 프로필의 Bot 토큰을 사용해야 함. 토큰 확인: `grep TELEGRAM_BOT_TOKEN ~/.hermes/profiles/jiwoo_hermes_bot/.env`

**파일 존재 확인만으로 전송 성공을 보장하지 않음**. 파일이 디스크에 있어도 Telegram Bot 토큰이 해당 채팅방 권한이 없으면 404 반환. 토큰-채팅방 매칭을 먼저 확인할 것.

### Bot 토큰 교차 확인 패턴 (2026-10-02)
전송 전 반드시 확인할 것:
1. `grep TELEGRAM_BOT_TOKEN <대상_프로필>/.env`로 실제 Bot 토큰 추출
2. `https://api.telegram.org/bot<TOKEN>/getMe`로 Bot ID/username 확인
3. 대상 채팅방의 Bot 소유 프로필과 토큰 일치 여부 대조
4. 불일치 시 해당 프로필의 토큰으로 교체

### 패턴 (다른 파이프라인에도 동일 적용 가능)
1. 호출자가 import하는 함수 이름과 실제 정의된 함수 이름을 대조
2. 반환 형식: 호출자가 기대하는 키(setting/res.ok 등) vs 실제 반환 키(stage/status/ok) 교차 확인
3. 래퍼 함수로 계약 맞추기: 기존 함수 유지, 새 래퍼에서 기대 형식으로 변환
4. 래퍼에서 None→{"ok": True, "stage": "completed"} 매핑, 예외 경로도 {"ok": False, "stage": ..., "error": ...} 일괄 반환

## 검증 기준
- 링크 1개 → 교재 출력까지 자동으로 이어지면 완료다.
- 중복 링크 재투입 시 existing_asset 경로로 진입하고 교재를 재생성한다.
- F01 수정 후: 봇 반환값 `res.get("ok")`가 bool이므로 성공/실패 판단이 정상 동작.
- 완료 보고 전: `stage=completed`, PDF 경로 존재, Markdown 경로 존재 확인.

## 참조
- TEXTBOOK_RULES.md: 교재 생성 규칙 정본
- textbook_builder.py: 교재 생성기 구현
- `youtube-knowledge-pipeline-operations`: 파이프라인 운영 상태 조사 스킬
- references/textbook-format-2.4.md: 섹션 역할 분리, 정보 계층화, 편집 금지 패턴
- references/textbook-readability-2.6.md: 2.6 가독성 원칙과 DQUqbGr0W6o 표본
- references/textbook-essence-3.0.md: 3.0 교재의 본질, 시각적 줄글 구조, 일상 비유 및 복습 정답 해설 원칙
- references/llm-proxy-timeout-pitfall-2026-09-18.md: LLM 프록시 타임아웃/504 장애 진단 및 우회 방법
- references/textbook-verify-patterns-2026-09-19.md: verify_result() 복습 섹션 검증 패턴 (헤더/볼드 금지)
- references/f01-contract-mismatch-2026-09-19.md: F01 계약 불일치 문제 및 수정 적용 완료
- references/youtube-pipeline-recovery-2026-09-23.md: transcript_unavailable 수동 복구, Bridge DB 제약조건 수정 (youtube canonical 추가), PIPELINE_LLM_MODEL 설정 방법
- references/db-source-label-drift-fix: source 라벨 normalize_source()와 DB CHECK 제약조건 일치화
- references/pyc-cache-stale-2026-10-02.md: .pyc 캐시 stale로 Gateway가 구버전 process_youtube_textbook 호출하는 장애 패턴
- references/textbook-verify-patterns-2026-09-19.md: verify_result() 복습 섹션 검증 패턴 (헤더/볼드 금지)
- references/telegram-token-channel-mismatch-2026-10-02.md: Bot 토큰-채팅방 매칭 불일치로 인한 Telegram 404 전송 장애
## 참고
- 연관 스킬 로드: `skill_view(name='knowledge-pipeline-closure-verification')`

## 부교공 기계·NCS 범위검문·아이패드/굿노트 조판 (261222-STUDY-005 흡수, core-study-textbook)
- 허용: 기계일반(열역학·재료역학·유체·기계설계 기초), NCS 의사소통·수리·문제해결·자료해석.
- 차단: 전기기초 심화, 투자·주식 문구, 시험 60일 전 법령 문구, 개인 문서. 투입 전 같은 폴더 `scope_check.py` 0토큰 검문, 차단 1건이면 투입 금지.
- 원본 이동·삭제 금지, mtime 10분 이내 파일은 업로드 중으로 건너뜀.
- A4 조판: 세로, 여백 상18·하16·좌우15mm, 풀이 여백 오른쪽 35%, 본문 11pt+/줄간격1.55, `break-inside: avoid`, `@page { size: A4; margin: 18mm 15mm 16mm; }`.
- 검증: 합성 불량 입력(투자·60일 법령)으로 검출기 rc1, 정상 rc0, `--html` A4 토큰 누락 rc1.
