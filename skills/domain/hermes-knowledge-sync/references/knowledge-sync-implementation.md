# Knowledge Sync 구현 레시피 (실측 기반 — 2026-07-15)

## 대상 파일 (4개, 모두 HIGH 영향)
1. `hermes-agent/agent/prompt_builder.py` — 로더 함수 신규
2. `hermes-agent/run_agent.py` — re-export 목록 추가 (159줄대)
3. `hermes-agent/agent/system_prompt.py` — insert(2) 주입 단계 (161줄 뒤)
4. `거버넌스/정책/authority_policy/identity_policy.py` — 가드 allowed_paths 추가

## 사전 조사 (실측 FACT)
- 공용 스킬: `~/.hermes/skills` (모든 봇 external_dirs 등록 → 이미 공유)
- 봇별 메모리: `profiles/<bot>/memories/MEMORY.md` (봇별 분리 → 파편화 소스)
- 공용 지식: `~/.hermes/거버넌스/knowledge/` (147파일/569KB, 자동 주입 코드 0건 → 미공유 원인)
- 헌법/언어정책은 이미 `system_prompt.py` insert(0)/insert(1)로 강제 주입 중 (검증된 패턴)

## 단계

### A. 백업 (롤백 기준점)
```bash
TS=$(date +%Y%m%d_%H%M%S)
BK=~/hermes_backup_knowledge_sync_$TS
mkdir -p $BK
cp hermes-agent/agent/system_prompt.py $BK/
cp hermes-agent/agent/prompt_builder.py $BK/
cp hermes-agent/run_agent.py $BK/
cp 거버넌스/정책/authority_policy/identity_policy.py $BK/
```

### B. INDEX.md 생성 (주입 대상)
`거버넌스/knowledge/INDEX.md` — 카테고리별 최근 파일 목차 (~2KB).
생성기: `scripts/gen_kb_index.py` (매일 크론 권장).

### C. 로더 추가 (prompt_builder.py, load_language_policy_md 뒤)
```python
def load_knowledge_index_md(context_length: Optional[int] = None) -> Optional[str]:
    kb_index = Path.home() / ".hermes" / "거버넌스" / "knowledge" / "INDEX.md"
    if not kb_index.exists():
        return None
    try:
        text = kb_index.read_text(encoding="utf-8")
        if not text.strip():
            return None
        body = _strip_yaml_frontmatter(text)
        _budget = 28000
        if context_length and context_length < _budget:
            _budget = context_length
        if len(body) > _budget:
            body = body[:_budget] + "\n\n[INDEX truncated to token budget]"
        return body
    except Exception as e:
        logger.debug("Could not read knowledge INDEX: %s", e)
        return None
```

### D. re-export (run_agent.py)
`from agent.prompt_builder import (... load_knowledge_index_md, ...)` 에 추가.
⚠️ 패치 시 중복 삽입 주의 (이 세션에서 insert(0) 패턴 오타로 중첩됨 → 문법오류).

### E. 주입 (system_prompt.py)
```python
_lang_policy = _r.load_language_policy_md(_ctx_len)
if _lang_policy:
    stable_parts.insert(1, _lang_policy)

_knowledge_index = _r.load_knowledge_index_md(_ctx_len)
if _knowledge_index:
    stable_parts.insert(2, _knowledge_index)
```

### F. 가드 (identity_policy.py)
`_RESPONSIBILITY[봇]["allowed_paths"]` 에 `"거버넌스/knowledge/"` 추가.
- gpt12(실행봇): 누락돼 있음 → 지식 축적 누수 → 반드시 추가
- gpt4(검증봇): LESSON/VERIFY 허용 (교훈/검증기록은 축적이므로)
- 핵심보호영역(헌법/권한표/SOUL/ROLE_MAP)은 denied_paths 유지

## 검증 (V3 라이브)
`scripts/verify_knowledge_sync.py` 실행:
1. 4개 파일 py_compile
2. load_knowledge_index_md() 호출 → 본문 반환
3. run_agent.load_knowledge_index_md() 연결
4. check_scope(봇, "거버넌스/knowledge/X") → ALLOW
5. system_prompt.py insert(2) 존재
