---
name: file-grounded-answer
description: NAS 파일(교재·회의록·OCR 글)을 찾아 읽고 그 내용만 근거로 답하는 방법. 기본서·기출·협업 문서를 근거로 답할 때 쓴다.
index_description: Answer from NAS files (search -> read -> prompt) instead of guessing.
trigger:
- 파일 근거
- 기본서에서 찾아
- 자료에서 찾아
- OCR 글
- 회의록
- file grounded
category: knowledge
metadata_version: 1
status: L2 (Production Ready)
related_skills:
- nas-telegram-knowledge-pipeline
- pdf-study-knowledge-pipeline
---

# 파일을 근거로 답하기 (파일 눈)

티켓 `261212-218`. 다리(`pickle_bridge.py`)의 `/ask-smart` 에 **찾기 → 읽기 → 프롬프트** 고리가 붙었다.
모델이 기억으로 지어내지 않고, NAS에 있는 글을 발췌해 그 안에서만 답한다.

## 언제 쓰나

- "기본서에서 ~가 뭐라고 나와?" "회의록에서 뭐로 정했어?" "OCR 글에서 찾아봐" 처럼 **자료가 근거**인 질문.
- 공부 자료(부산교통공사 운전직)나 협업 문서 내용을 확인할 때.
- 그냥 잡담·계산·번역은 `harness ask` 로 충분하다(파일을 안 읽으니 더 빠르다).

## 쓰는 법

```bash
harness eyes "NCS 기본서에서 문서작성 시 고려할 사항 세 가지"          # 답 + 근거 파일
harness eyes "기계일반 재료역학에서 응력이란" --limit 2 --budget 1500
python3 ~/hermes_file_eyes.py context "질문"      # 발췌만 보기(모델 호출 없음, 빠름)
python3 ~/hermes_file_eyes.py search "질문"       # 후보 파일만 보기
python3 ~/hermes_file_eyes.py selftest           # 기본서·기계·협업 3종 자가 점검
```

다리 API 로 부를 때:

```bash
curl -s -X POST http://127.0.0.1:8090/ask-smart \
  -H "Authorization: Bearer <토큰>" -H "Content-Type: application/json" \
  -d '{"prompt":"질문","files":true,"max_tokens":500}'
# 응답: {"ok":true,"answer":"...","files":[{"name","path","score","chars"}],"file_eyes":{...}}
# 옵션: "files": {"limit": 4, "budget": 2500}  (limit 1~8, budget 500~8000)
```

응답의 `files` 가 근거 목록이다. **답을 옮길 때 근거 파일 이름을 함께 적는다.** `files` 가 비었거나
`file_eyes.ok` 가 false 면 자료를 못 찾은 것이니, 지어내지 말고 "자료에서 못 찾았다"고 말한다.

## 어떻게 찾나 (동작)

1. `GET /nas/search` — 파일 **이름** 색인(30,406건)에서 질문 낱말별로 후보를 뽑는다.
2. `rg` — 본문에서 낱말이 나오는 파일을 찾는다. 범위는 세 곳뿐이다:
   `01_부산교통공사_운전직`, `04_에이전트_협업`, `~/.hermes/documents`. NAS 전체는 20초를 넘겨 일부러 안 돈다.
3. 후보 10개를 `GET /get-file` 로 앞 200KB씩 읽어, 질문 낱말이 가장 많이 겹치는 700~900자 창을 고른다.
4. 발췌를 붙여 `/ask-smart` 에 묻는다. 파일 답변은 한국어 모델(`ko`, solar-mini)을 기본으로 쓴다 —
   `balanced` 는 답 대신 생각 과정을 늘어놓는 일이 있었다. `mode` 를 주면 그쪽이 우선한다.

## 지키는 선

- **읽기는 다리 `/get-file` 을 거친다.** 그래서 `/mnt/nas_10tb/인우`(403), `.env`·`auth.json`·키 파일(403)은
  열리지 않는다. 검색 범위에도 인우 폴더는 없다.
- 학습 자료·계획 파일은 **읽기만** 한다. 쓰지 않는다.
- 발췌는 프롬프트에만 쓰고 어디에도 저장하지 않는다.

## 한계 (알고 쓸 것)

- 낱말이 정확히 겹쳐야 찾는다. 동의어·띄어쓰기가 다르면 놓친다(예: "규칙"으로 물으면 `운영규칙_v1.md` 를 못 찾을 수 있다).
- 스캔이 지저분한 OCR 글은 발췌가 깨져 보인다. 그래도 어느 파일에서 왔는지는 정확하다.
-Model이 "자료에 없음"이라고 답하면, 정말 없는 경우와 발췌가 빗나간 경우가 섞여 있다.
  그럴 때는 `python3 ~/hermes_file_eyes.py context "질문"` 으로 발췌를 직접 보고, 질문 낱말을 자료에 있는 말로 바꿔 다시 묻는다.
- 첫 호출은 10~12초(찾기 9~11초 + 모델 1~5초). 급하면 `context` 로 발췌만 받아 직접 읽는다.
