# LLM Proxy Timeout & 504 Pitfalls (2026-09-18)

## Context
During YouTube textbook generation (sRILHNf2AsU), `textbook_builder.py` consistently failed with exit 124 (timeout) or HTTP 504 errors when calling `http://localhost:18081/v1/chat/completions`.

## Root Cause Patterns

### 1. `_call_llm()` timeout (exit 124)
- `textbook_builder.py`'s internal `_call_llm()` function timed out at ~120s
- Gateway process was running but LLM proxy was not responding
- The `_pg_connect()` helper returned None (env var not exposed to subprocess)
- Direct `psycopg2.connect()` worked (env var set in shell)

### 2. HTTP 504 `proxy request deadline exceeded`
- When calling proxy directly via `httpx`, 8192-token requests returned 504
- 4096-token requests succeeded (30-120s depending on load)
- 504 = proxy's internal deadline exceeded, not model error

### 3. `_call_llm` returning empty string (len=0)
- Sometimes `_call_llm()` returned empty without error
- `status=200` but no content in response
- Likely a proxy routing issue or model cold-start

## Diagnosis Flow

```
textbook_builder.py fails (exit 124 or 504)
  → Check gateway process: ps aux | grep gateway
  → Check proxy health: curl localhost:18081/health
  → Check models: curl localhost:18081/v1/models
  → Direct test: curl -X POST localhost:18081/v1/chat/completions
  → If 504: reduce max_tokens (8192 → 4096)
  → If still failing: restart gateway + retry
  → If gateway dead: start proxy manually
```

## Workarounds

### Manual LLM Call via httpx
```python
import sys, os, json
sys.path.insert(0, 'scripts/knowledge_base')
sys.path.insert(0, 'hermes-agent')
os.environ['DB_HOST']='127.0.0.1'
os.environ['DB_PORT']='5435'
os.environ['DB_NAME']='personalos'
os.environ['DB_USER']='osuser'
os.environ['DB_PASSWORD']='@jwlw939812'

from textbook_prompt import get_system_prompt

prompt = open('/tmp/textbook_prompt.txt').read()
system = get_system_prompt()

payload = {
    "model": "nvidia/nemotron-3-ultra-550b-a55b",
    "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ],
    "temperature": 0.3,
    "max_tokens": 4096,
}
# POST to http://localhost:18081/v1/chat/completions
```

### DB Save Workaround
When `_pg_connect()` returns None but `psycopg2.connect()` works:
- Set env vars explicitly before importing
- Use direct `psycopg2.connect(host="127.0.0.1", port=5435, user="osuser", password="...", dbname="personalos")`

## Key Findings
- Gateway PID can be running but proxy inside may be unresponsive
- `_call_llm()` in youtube_pipeline.py doesn't expose env vars correctly
- `textbook_prompt.py::get_system_prompt()` is the correct system prompt source
- `textbook_prompt.txt` in `/tmp/` contains the full prompt for direct calls
- Model name must be exact: `nvidia/nemotron-3-ultra-550b-a55b`
- Temperature 0.3 works well for textbook generation

## Related Files
- `/home/fred9303/.hermes/scripts/knowledge_base/textbook_builder.py`
- `/home/fred9303/.hermes/scripts/knowledge_base/textbook_prompt.py`
- `/home/fred9303/.hermes/scripts/knowledge_base/textbook_verify.py`
- `/home/fred9303/.hermes/scripts/knowledge_base/textbook_format.py`
- `/home/fred9303/.hermes/knowledge/textbooks/TEXTBOOK_RULES.md`
