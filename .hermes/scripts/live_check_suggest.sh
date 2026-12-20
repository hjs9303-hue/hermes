#!/bin/bash
# live_check_suggest.sh — 티켓에 붙일 verify_cmd 한 줄을 만들어 준다.
#   사용: live_check_suggest.sh <티켓.md>            # 화면만 보여줌
#         live_check_suggest.sh <티켓.md> --write    # 티켓 frontmatter 에 verify_cmd 로 적는다(백업 먼저)
set -uo pipefail
T="${1:?티켓 경로 필요}"
MODE="${2:-}"
FILES=$(python3 - "$T" <<'PYEOF'
import re,sys
from pathlib import Path
p=Path(sys.argv[1]); text=p.read_text(encoding="utf-8",errors="replace")
found=[]
for m in re.finditer(r"(/(?:home|opt|mnt|srv|var|tmp)/[^\s\"'`,;:()\[\]<>]+\.(?:py|js|sh|json|html|css|yaml|yml))", text):
    f=m.group(1).rstrip(".,)")
    if ".bak" in f or "/인우/" in f or f.endswith("/flag") or "/flag/" in f:
        continue
    if f not in found:
        found.append(f)
print(",".join(found))
PYEOF
)
if [ -z "$FILES" ]; then echo "[suggest] 이 티켓에는 파일 경로가 없어요 — 화면 검사가 필요 없으면 verify_cmd 를 붙이지 마세요."; exit 2; fi
CMD="python3 \$HOME/.hermes/scripts/live_check.py --files $FILES"
echo "$CMD"
if [ "$MODE" = "--write" ]; then
  TS=$(date +%Y%m%d_%H%M%S)
  cp "$T" "$T.bak_livecheck_$TS"
  python3 - "$T" "$CMD" <<'PYEOF'
import sys
from pathlib import Path
p=Path(sys.argv[1]); cmd=sys.argv[2]
text=p.read_text(encoding="utf-8")
if "verify_cmd:" in text.split("---",2)[1] if text.startswith("---") else False:
    print("[suggest] 이미 verify_cmd 가 있습니다 — 그대로 둡니다."); raise SystemExit(0)
if text.startswith("---"):
    parts=text.split("---",2)
    head=parts[1].rstrip("\n")
    new="---"+head+f'\nverify_cmd: "{cmd}"'+"\n---"+parts[2]
else:
    new=f'---\nverify_cmd: "{cmd}"\n---\n\n'+text
p.write_text(new,encoding="utf-8")
print("[suggest] verify_cmd 를 티켓에 적었습니다.")
PYEOF
  echo "[suggest] 백업: $T.bak_livecheck_$TS"
fi

