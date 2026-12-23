#!/usr/bin/env bash
# change_ledger.sh — Stage 6: 변경장부 + 1명령 되돌림 (비설정 거버넌스 아티팩트)
#
# 목적: 실행자(gpt12)가 SOUL/ROLE_MAP/skills/prompt_builder/scripts/헌법 등을
#       변경할 때, 변경 전 스냅샷+해시를 장부에 기록하고 되돌림을 1명령으로 만든다.
# 범위: config.yaml / .env 는 제외 (config-drift-guard 소유).
#
# 흐름:
#   begin ID 설명 대상...   → 변경 전 스냅샷 생성 + PENDING 기록
#   (실제 변경 수행)
#   commit ID               → 변경 후 해시 기록 + COMMITTED
#   verify ID               → live 해시 == committed ? OK : DRIFT(추가편집)
#   rollback ID             → live==committed 면 스냅샷 복원 / 다르면 ABORT(편집보존)
#   list                    → 장부 요약
set -euo pipefail

PROFILE_DIR="${HERMES_HOME:-$HOME/.hermes/profiles/hermes_gpt12_bot}"
CHANGES_DIR="$PROFILE_DIR/changes"
LEDGER="$CHANGES_DIR/ledger.json"
SNAP_BASE="$CHANGES_DIR/snapshots"

ensure_ledger() {
  mkdir -p "$CHANGES_DIR" "$SNAP_BASE"
  [[ -f "$LEDGER" ]] || echo '{"entries":{}}' > "$LEDGER"
}

resolve() {
  # 절대경로 그대로, 상대경로는 PROFILE_DIR 기준
  if [[ "$1" == /* ]]; then echo "$1"; else echo "$PROFILE_DIR/$1"; fi
}

usage() {
  cat <<'EOF'
change_ledger.sh — Stage 6 변경장부 + 1명령 되돌림 (비설정 거버넌스 아티팩트)
사용법:
  change_ledger.sh begin   <ID> <설명> <대상파일...>
  change_ledger.sh commit  <ID>
  change_ledger.sh verify  <ID>
  change_ledger.sh rollback <ID>
  change_ledger.sh list
범위: SOUL/ROLE_MAP/skills/prompt_builder/scripts/헌법 (config.yaml/.env 제외)
EOF
}

cmd_begin() {
  ensure_ledger
  local id="$1"; shift; local desc="$1"; shift
  [[ $# -ge 1 ]] || { echo "오류: 대상 파일이 필요합니다"; exit 2; }
  # 중복 ID 확인 (command substitution으로 상태 확보 후 분기)
  local dup_status
  dup_status=$(python3 - "$LEDGER" "$id" <<'PY'
import sys,json
l,i=sys.argv[1:3]
d=json.load(open(l))
if i in d["entries"] and d["entries"][i]["status"]!="ROLLED_BACK":
    print(d["entries"][i]["status"])
else:
    print("NONE")
PY
)
  if [[ "$dup_status" != "NONE" ]]; then
    echo "오류: ID '$id' 이미 존재 (status=$dup_status). 다른 ID 쓰거나 rollback 후 재시도"; exit 3
  fi
  for t in "$@"; do
    local abs; abs=$(resolve "$t")
    [[ -f "$abs" ]] || { echo "오류: 대상 없음: $t ($abs)"; exit 4; }
    local snap="$SNAP_BASE/$id/$t"
    mkdir -p "$(dirname "$snap")"
    cp "$abs" "$snap"
    local h; h=$(sha256sum "$abs" | cut -d' ' -f1)
    python3 - "$LEDGER" "$id" "$t" "$snap" "$h" "$desc" <<'PY'
import sys, json
from datetime import datetime, timezone
l,eid,target,snap,h,desc=sys.argv[1:7]
d=json.load(open(l))
e=d["entries"].get(eid,{"id":eid})
e["id"]=eid; e["desc"]=desc
e["created"]=datetime.now(timezone.utc).isoformat()
e["status"]="PENDING"
e.setdefault("targets",{})[target]={"snapshot":snap,"pre_hash":h,"post_hash":None}
d["entries"][eid]=e
json.dump(d,open(l,"w"),indent=2,ensure_ascii=False)
PY
    echo "  snapshot: $t -> $snap"
    echo "           pre_hash=${h:0:12}..."
  done
  echo "BEGIN $id (PENDING) — 변경 수행 후 'commit $id'"
}

cmd_commit() {
  local id="$1"
  # bash 가드: ID 없으면 깔끔히 exit 5 (set -e + python 예외 회피)
  if ! python3 - "$LEDGER" "$id" <<'PY' >/dev/null 2>&1
import sys, json
d=json.load(open(sys.argv[1]))
sys.exit(0 if sys.argv[2] in d["entries"] else 1)
PY
  then echo "오류: ID 없음: $id"; exit 5; fi
  export HERMES_HOME="$PROFILE_DIR"
  python3 - "$LEDGER" "$id" <<'PY'
import sys, json, os, hashlib
from datetime import datetime, timezone
l,eid=sys.argv[1:3]; home=os.environ["HERMES_HOME"]
def h(p):
    try: return hashlib.sha256(open(p,'rb').read()).hexdigest()
    except: return "MISSING"
d=json.load(open(l)); e=d["entries"][eid]
for t,info in e["targets"].items():
    live=t if t.startswith("/") else os.path.join(home,t)
    info["post_hash"]=h(live)
e["status"]="COMMITTED"; e["committed"]=datetime.now(timezone.utc).isoformat()
json.dump(d,open(l,"w"),indent=2,ensure_ascii=False)
PY
  echo "COMMIT $id (COMMITTED) — 변경 적용 기록됨"
}

cmd_verify() {
  local id="$1"
  export HERMES_HOME="$PROFILE_DIR"
  python3 - "$LEDGER" "$id" <<'PY'
import sys, json, os, hashlib
l,eid=sys.argv[1:3]; home=os.environ["HERMES_HOME"]
def h(p):
    try: return hashlib.sha256(open(p,'rb').read()).hexdigest()
    except: return "MISSING"
d=json.load(open(l)); e=d["entries"][eid]; drift=False
for t,info in e["targets"].items():
    live=t if t.startswith("/") else os.path.join(home,t)
    cur=h(live)
    if cur!=info.get("post_hash"):
        print(f"DRIFT  {t}  committed={str(info.get('post_hash'))[:10]} current={cur[:10]}")
        drift=True
    else:
        print(f"OK     {t}")
if drift:
    print("VERIFY: DRIFT 감지 (추가 편집 발생) — rollback 시 live 편집 보존"); sys.exit(1)
else:
    print("VERIFY: 모든 대상이 committed 상태와 일치")
PY
}

cmd_rollback() {
  local id="$1"
  export HERMES_HOME="$PROFILE_DIR"
  python3 - "$LEDGER" "$id" <<'PY'
import sys, json, os, shutil, hashlib
from datetime import datetime, timezone
l,eid=sys.argv[1:3]; home=os.environ["HERMES_HOME"]
def h(p):
    try: return hashlib.sha256(open(p,'rb').read()).hexdigest()
    except: return "MISSING"
d=json.load(open(l)); e=d["entries"][eid]
if e["status"]!="COMMITTED":
    print(f"오류: rollback 불가 status={e['status']} (COMMITTED만 가능)"); sys.exit(6)
# 안전: live==committed 가 아니면 diverge -> ABORT (추가 편집 보존)
for t,info in e["targets"].items():
    live=t if t.startswith("/") else os.path.join(home,t)
    if h(live)!=info.get("post_hash"):
        print(f"ABORT  {t} : live가 committed와 다름 (추가 편집 보존, 덮어쓰기 거부)"); sys.exit(7)
# 모두 안전 -> 복원
for t,info in e["targets"].items():
    live=t if t.startswith("/") else os.path.join(home,t)
    os.makedirs(os.path.dirname(live),exist_ok=True)
    shutil.copy2(info["snapshot"],live)
    print(f"RESTORE {t} <- {info['snapshot']}")
e["status"]="ROLLED_BACK"; e["rolled_back"]=datetime.now(timezone.utc).isoformat()
json.dump(d,open(l,"w"),indent=2,ensure_ascii=False)
print("ROLLBACK 완료 — 변경 이전 스냅샷으로 복원됨")
PY
}

cmd_list() {
  ensure_ledger
  python3 - "$LEDGER" <<'PY'
import sys, json
d=json.load(open(sys.argv[1]))
if not d["entries"]: print("(장부 비어있음)")
for eid,e in d["entries"].items():
    print(f"{eid} | {e['status']:12} | {(e.get('desc','') or '')[:38]} | targets={len(e.get('targets',{}))}")
PY
}

[[ $# -ge 1 ]] || { usage; exit 1; }
case "$1" in
  begin)   shift; [[ $# -ge 3 ]] || { usage; exit 1; }; cmd_begin "$@" ;;
  commit)  shift; [[ $# -eq 1 ]] || { usage; exit 1; }; cmd_commit "$@" ;;
  verify)  shift; [[ $# -eq 1 ]] || { usage; exit 1; }; cmd_verify "$@" ;;
  rollback)shift; [[ $# -eq 1 ]] || { usage; exit 1; }; cmd_rollback "$@" ;;
  list)    cmd_list ;;
  *) usage; exit 1 ;;
esac
