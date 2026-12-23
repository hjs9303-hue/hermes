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

> 상세 예시·절차 전체는 `references/detail.md` 참고 (`safe_read.py`로 필요한 줄만 읽기).
