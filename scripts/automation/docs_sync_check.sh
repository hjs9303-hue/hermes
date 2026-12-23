#!/bin/bash
# docs/skills 동기화 검증: 코드 변경 후 docs 업데이트 필요 여부
CHANGED=$(find /home/fred9303/.hermes -name '*.py' -newer /home/fred9303/.hermes/governance/investigation/REPORT/friction-audit-2026-08-15.md 2>/dev/null | head -5)
if [ -n "$CHANGED" ]; then
  echo "DOCS_SYNC_NEEDED"
  echo "$CHANGED"
  exit 1
else
  echo "DOCS_SYNC_OK"
  exit 0
fi
