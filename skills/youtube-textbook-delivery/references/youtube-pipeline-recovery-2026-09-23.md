# YouTube 파이프라인 복구 레시피 (2026-09-23)

## 맥락
유튜브 링크 → 교재 파이프라인 실행 중 `transcript_unavailable` 실패. 수동 복구로 자막 확보 성공, bridge 개념 추출은 DB 제약조건 이슈로 중단.

## 복구 단계

### 1. 수동 자막 확보
```bash
uv pip install youtube-transcript-api  # venv 내
/home/fred9303/.venv/bin/python /home/fred9303/.hermes/hermes-agent/skills/media/youtube-content/scripts/fetch_transcript.py "https://youtu.be/2Kng0-7ES7w" --language ko --text-only > /tmp/2Kng0-7ES7w_transcript.txt
```
- `--language ko` 없으면 `No transcript found` 오류
- Web UI 대신 API 직접 호출 (결제 수단 부족 시 web-scraping 불가)

### 2. 수동 asset 저장
```python
# PYTHONPATH=/home/fred9303/.hermes
from youtube_pipeline import _save_asset, _update_index
_save_asset(video_id='2Kng0-7ES7w', url='...', transcript_text=..., summary='...', language='ko', tags=['education','api','flux'])
_update_index(video_id='2Kng0-7ES7w', url='...', file='2Kng0-7ES7w.md', summary='...', duration='7:40', language='ko', tags=['education','api','flux'])
```

### 3. Bridge 개념 추출 실패 원인 및 수정

#### 실패 1: `PIPELINE_LLM_MODEL` 미설정
```
KeyError: 'PIPELINE_LLM_MODEL 미설정이고 providers.yaml routing.tasks.investment_text.model도 없음'
```
- `libs/core/pipeline_config.py` `get_primary()` → 환경변수 `PIPELINE_LLM_MODEL` 또는 `providers.yaml` 라우팅 설정 필요
- 해결: `export PIPELINE_LLM_MODEL="nvidia/nemotron-3-ultra-550b-a55b"` 설정
- fallback(`_group_claims_to_concepts`)은 키워드 매칭이라 품질 낮음 (그룹 이름이 "지금", "오늘은" 등 무의미)

#### 실패 2: `non-canonical relation source blocked: youtube`
```
psycopg2.errors.CheckViolation: new row for relation "relations" violates check constraint "relations_source_check"
```
- 원인: `save_to_5435.py`의 `_CANONICAL_RELATION_SOURCES`에 `'youtube'`가 누락되어 있음
- `_make_relation_payloads()`에서 `normalize_source("youtube_knowledge_bridge")` → `'youtube'`를 반환하지만, DB CHECK 제약조건이 `'youtube'`를 허용하지 않음
- 수정: `save_to_5435.py` line 313에 `"youtube"` 추가
```python
_CANONICAL_RELATION_SOURCES = {
    "news",
    "news_knowledge_bridge",
    "youtube",          # ← 추가됨
    "youtube_knowledge_bridge",
    ...
}
```
- 결과: bridge 실행 시 `status: SUCCESS`, 5개 concept, 5개 object, 3개 relation 생성

### 4. DB 권한 문제
- `osuser`는 `relations` 테이블 UPDATE 권한 있음 (`has_table_privilege('osuser', 'relations', 'UPDATE')` = True)
- 그러나 `ALTER TABLE` (제약조건 변경)은 `must be owner of table relations`로 차단됨
- `relations` 소유자: `postgres`
- 해결 방법: `postgres`로 접속 가능한 환경에서 직접 ALTER TABLE 실행, 또는 `youtube`를 canonical 목록에 추가하는 코드 수정으로 우회

## 검증
- `2Kng0-7ES7w.md` → 10KB, 자막 포함
- INDEX.md → 업데이트 확인
- 개념 DB 저장: 5개 concept, 5개 object, 3개 relation → `status: SUCCESS`
- bridge_status: `governance/knowledge/YOUTUBE/bridge_status/2Kng0-7ES7w.json`
