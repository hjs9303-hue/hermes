---
name: skill-router
description: "작업 요청이 들어오면 skill_index.json에서 관련 스킬 1~3개만 찾아 필요할 때 펼쳐 쓰는 라우터. 모든 스킬을 프롬프트에 싣지 않기 위한 진입점."
index_description: "요청 → skill_index.json 검색 → 1~3개 lazy 로드 → 실행 → 검증. 스킬 240여 개를 프롬프트에 싣지 않는다."
trigger:
  - "어떤 스킬 써야 해"
  - "관련 스킬 찾아"
  - "스킬 검색"
  - "skill router"
  - "작업 시작"
category: meta
status: active
metadata_version: "1.0"
related_skills:
  - pickle-keyring-collab
  - nas-smart-ocr
  - nas-study-organizer
---

# skill-router — 스킬 목차로 일하는 규칙

스킬이 238개(활성 70 · 트리내 아카이브 31 · 아카이브 169 · 자산 9)라서, 카탈로그를 통째로 프롬프트에 싣지 않는다.
**목차(`skill_index.json`)만 두고, 필요한 1~3개만 `skill_view`로 펼친다.**

## 3단계

```bash
# ① 찾기 (전체 스킬 본문을 읽지 않는다 — 결과 상위 3~5개만 본다)
/usr/bin/python3 ~/.hermes/skills/meta/skill-router/find_skill.py "스캔 PDF OCR"
/usr/bin/python3 ~/.hermes/skills/meta/skill-router/find_skill.py "라오어 VR" --limit 3
/usr/bin/python3 ~/.hermes/skills/meta/skill-router/find_skill.py --domain ops --status active

# ② 펼치기 (고른 것만. 보통 1개, 최대 3개)
skill_view("nas-smart-ocr")                       # 헤르메스 도구
# 또는 파일 직접 읽기: cat ~/.hermes/skills/ops/nas-smart-ocr/SKILL.md

# ③ 실행 → 검증 → 기록
#   스킬 안의 스크립트/명령 그대로 실행 → 결과를 실제 파일·출력으로 확인
#   작업 전후 상태 공유는 pickle-keyring-collab 규칙(이벤트 + 작업일지)을 따른다
```

## 판단 규칙

1. **먼저 검색, 그다음 판단.** 요청을 받으면 도메인을 먼저 정하고(`find_skill.py --stats`) 그 도메인에서 찾는다.
2. **한 번에 3개까지만.** 4개 이상 펼치면 그때부터는 프롬프트를 아낀 의미가 없다.
3. **인덱스는 목차다.** `desc`는 240자 요약이므로 실제 절차는 반드시 SKILL.md 본문에서 확인한다. 인덱스만 보고 실행하지 않는다.
4. **아카이브는 읽어서 쓴다.** `status: archived` 스킬은 이동 없이 원문 경로를 읽어도 된다. 트리에 되살릴 필요가 있을 때만 1개씩 이동:
   `mv ~/.hermes/skills_archive_20261210/<id> ~/.hermes/skills/<dir>/` (통째 복원은 `restore.sh`, 권장하지 않음)
5. **없으면 없다고 말한다.** 검색 0건이면 "그 스킬은 없다"를 먼저 밝히고, 가장 가까운 도메인 스킬·자산으로 대체하거나 새 스킬 후보로 제안한다.
6. **결과는 파일로.** 긴 출력은 `04_에이전트_협업/03_보고서_리서치/`·NAS로 떨어뜨리고 프롬프트에는 경로만 남긴다.

## 도메인 → 파이프라인 (인덱스 `domain` 값과 같다)

| 도메인 | 쓰는 순간 | 대표 스킬 |
|---|---|---|
| `invest` | 시세·차트·매매법·브리핑·VR(무한매수) | kobong-trading-method, chabun-chart-analyzer, investment-validation-loop |
| `study` | 스캔 PDF·교재 제작·문제은행·NAS 학습자료 | nas-smart-ocr, nas-study-organizer, pdf-study-pipeline |
| `knowledge` | 5435 개념·채널 지식·독서 | nas-telegram-knowledge-pipeline, knowledge-pipeline-closure-verification |
| `telegram` | 봇 무응답·409·토큰·채널 | telegram-multibot-operations, telegram-409-conflict-resolver |
| `ops` | 장애·게이트웨이·systemd·크론·백업·프록시·모델 | systemd-service-recovery, gateway-restart-with-verification, backup-auto-audit |
| `content` | 유튜브→교재, 문서→할일, 회의·메일·웹 | youtube-textbook-delivery, document-to-action-items, blocked-page-recovery |
| `meta` | 스킬 관리·협업·인덱스 | skill-router, pickle-keyring-collab |

## 유지보수

```bash
# 스킬을 추가·이동·아카이브한 뒤에는 목차를 다시 만든다(읽기 전용 스캔, 1~2초)
/usr/bin/python3 ~/.hermes/skills/meta/skill-router/build_skill_index.py
# 결과: skill_index.json(전체) · skill_index.min.jsonl(한 줄 요약) · skill_index.stats.md(통계)
```
- 인덱스 경로는 `HERMES_SKILL_INDEX` 환경변수로 바꿀 수 있다.
- 인덱스·스크립트는 `~/.hermes/skills/meta/skill-router/`에 있고 `~/.hermes/skill_index.json`이 심볼릭 링크로 가리킨다.
- 스킬 파일은 이 라우터가 **수정하지 않는다.** 새 스킬은 별도 폴더로 추가하고 인덱스만 재생성한다.

## Model Tiering (작업별 모델 선택 기준)
- 한국어·긴 문서 요약·일상 대화: `upstage/solar-mini-4-5:free` (Nous)
- 단순 분류·대량 배치·빠른 툴 실행: `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`
- 복잡한 코딩·수식·깊은 추론: `nvidia/nemotron-3-ultra-550b-a55b` (`hermes -m nvidia/nemotron-3-ultra-550b-a55b`)
