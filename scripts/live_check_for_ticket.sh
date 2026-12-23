#!/bin/bash
# live_check_for_ticket.sh — 티켓 하나를 받아 '바뀐 파일'을 뽑고 브라우저 자동 검사를 돌린다.
#   사용: live_check_for_ticket.sh <티켓.md 경로> [--promote]
# 티켓의 --files/변경 파일/산출물 에 적힌 경로와 본문의 절대경로를 모아 검사한다.
set -uo pipefail
T="${1:?티켓 경로 필요}"
shift || true
FILES=$(python3 - "$T" <<'PYEOF'
import re,sys
from pathlib import Path
p=Path(sys.argv[1]); text=p.read_text(encoding="utf-8",errors="replace")
blob=text
found=[]
for m in re.finditer(r"(/(?:home|opt|mnt|srv|var|tmp)/[^\s\"'`,;:()\[\]<>]+\.(?:py|js|sh|json|html|css|yaml|yml))", blob):
    f=m.group(1).rstrip(".,)")
    if ".bak" in f or "/인우/" in f or f.endswith("/flag") or "/flag/" in f:
        continue
    if f not in found:
        found.append(f)
print(",".join(found))
PYEOF
)
if [ -z "$FILES" ]; then
  echo "[live_check] 티켓에 파일 경로가 없습니다 — 화면을 직접 지정하세요(--url)."
  exit 2
fi
echo "[live_check] 검사 파일: $FILES"
exec python3 "$HOME/.hermes/scripts/live_check.py" --files "$FILES" "$@"
