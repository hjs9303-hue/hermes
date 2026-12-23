# Repomix 자문(ASK)용 1파일 압축 가이드 (261223-REPOMIX1)

- **보안 제외 파일:** `~/.hermes/.repomixignore` (`.env`, `secrets/`, `llm-proxy.env`, `*인우*`, `*.db`, `*.bak*`, `archive/`, `logs/` 자동 차단).
- **실행 예시 (상시 데몬 0개):**
  ```bash
  npx --yes repomix --ignore-file ~/.hermes/.repomixignore --include "scripts/*.py" -o /tmp/ask_pack.xml
  ```
