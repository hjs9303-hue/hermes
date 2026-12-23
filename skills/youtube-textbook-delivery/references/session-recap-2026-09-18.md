# 2026-09-18 YouTube 교재 생성 세션 기록

## Task
- Video: sRILHNf2AsU (저는 주식 팔고 현금만 들고 있습니다(ft.미국주식인사이더))
- Goal: Extract full transcript → save to DB → generate release-style textbook → show to user → transfer file

## Results
- Video collected: ✅ transcript saved to YOUTUBE/sRILHNf2AsU.md (24,217 bytes)
- DB saved: ✅ youtube_assets record exists (video_id, title, transcript_status=ok, analysis_level=2)
- Textbook generated: ✅ /home/fred9303/.hermes/knowledge/textbooks/general/sRILHNf2AsU.md (9,147 bytes, 9 sections)
- File transferred: ✅ shown to user in conversation

## Issues Encountered

### 1. textbook_builder.py timeout (exit 124)
- `_call_llm()` inside textbook_builder.py timed out consistently
- Gateway was running but LLM proxy was unresponsive
- Diagnosis: `curl localhost:18081/health` returned 200 but actual completions were timing out

### 2. HTTP 504 proxy deadline exceeded
- 8192-token requests → 504 `proxy request deadline exceeded`
- 4096-token requests → succeeded (30-120s)
- Resolution: reduce max_tokens, retry with lower temperature

### 3. _pg_connect returns None
- `_pg_connect()` helper in youtube_pipeline.py returned None (env var not exposed)
- Workaround: direct `psycopg2.connect(host="127.0.0.1", port=5435, ...)`

### 4. Empty LLM response (status=200, len=0)
- Sometimes proxy returned 200 but empty content
- Diagnosis: proxy routing issue or model cold-start

### 5. Part-based generation approach
- Full prompt (12K+ tokens) → 504 every time
- Solution: Split into 3 parts and call sequentially
- Part 0: 5969 tokens → success
- Part 1: 5969 tokens → success  
- Part 2: 5969 tokens → success

## Key Learnings

### LLM Proxy Behavior
- `localhost:18081` health check ≠ actual inference capability
- Always test with actual completion request before assuming proxy is healthy
- 504 = proxy deadline exceeded, NOT model error
- 8192 tokens too large for this model → use 4096 max

### Textbook Builder Architecture
- `textbook_builder.py` calls `_call_llm()` internally
- `_call_llm()` doesn't properly pass env vars to subprocess
- `textbook_prompt.py::get_system_prompt()` is the system prompt source
- Prompt text can be extracted and called manually via httpx

### DB Connection
- `_pg_connect()` fails silently (returns None)
- Direct `psycopg2.connect()` works when env vars are set
- DB credentials: host=127.0.0.1 port=5435 db=personalos user=osuser password=[REDACTED]

### File Structure
- Original transcript: `/home/fred9303/.hermes/governance/knowledge/YOUTUBE/sRILHNf2AsU.md`
- Textbook: `/home/fred9303/.hermes/knowledge/textbooks/general/sRILHNf2AsU.md`
- Both files exist and are consistent

## Skill Updates Made
- Updated `youtube-textbook-delivery` skill with LLM obstacle handling section
- Added `references/llm-proxy-timeout-pitfall-2026-09-18.md` to skill
