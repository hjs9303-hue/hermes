#!/usr/bin/env bash
# stage_change.sh — Stage 2: staging → canary → promote (위험 변경 격리 적용)
# live 는 promote 전까지 untouched. staging 실패 시 live 깨지지 않음.
# Stage 4(멱등)는 promote 의 pre-check 로 내장: live==staging 이면 복사 스킵.
set -euo pipefail
PROFILE_DIR="${HERMES_HOME:-$HOME/.hermes/profiles/hermes_gpt12_bot}"
CHANGES_DIR="$PROFILE_DIR/changes"
STAGING="$CHANGES_DIR/staging"
LEDGER="${LEDGER_TOOL:-$PROFILE_DIR/skills/verification/hermes-applied-verification/scripts/change_ledger.sh}"
[[ -x "$LEDGER" ]] || { echo "오류: change_ledger.sh 없음 ($LEDGER)"; exit 1; }

resolve() { [[ "$1" == /* ]] && echo "$1" || echo "$PROFILE_DIR/$1"; }

usage() { cat <<'EOF'
stage_change.sh — Stage 2: staging → canary → promote
  init    <ID> <설명> <대상...>   # live 복사본을 staging 에 생성 + 장부 begin
  diff    <ID>                    # staging vs live diff (변경 범위 확인)
  promote <ID>                    # staging→live (이미 동일하면 스킵=멱등) + 장부 commit
  drop    <ID>                    # staging 폐기 + 장부 DROPPED (live 보존)
canary(새 세션 출력 관측)은 자동화 불가 → promote 전 운영자 판정.
EOF
}

cmd_init() {
  local id="$1"; shift; local desc="$1"; shift
  [[ $# -ge 1 ]] || { echo "오류: 대상 파일 필요"; exit 2; }
  mkdir -p "$STAGING/$id"
  for t in "$@"; do
    local abs; abs=$(resolve "$t")
    [[ -f "$abs" ]] || { echo "오류: 대상 없음: $t ($abs)"; exit 4; }
    local st="$STAGING/$id/$t"; mkdir -p "$(dirname "$st")"; cp "$abs" "$st"
    echo "  staging: $t -> $st"
  done
  bash "$LEDGER" begin "$id" "$desc" "$@"
}

cmd_diff() {
  local id="$1"; local d="$STAGING/$id"
  [[ -d "$d" ]] || { echo "오류: staging 없음: $id"; exit 5; }
  ( cd "$d" && find . -type f ) | while read -r f; do
    f="${f#./}"; local live; live=$(resolve "$f")
    if [[ -f "$live" ]]; then
      if diff -u "$live" "$d/$f" >/tmp/sc.diff 2>/dev/null; then echo "  SAME  $f"; else echo "  DIFF  $f"; cat /tmp/sc.diff; fi
    else echo "  NEW   $f (live 없음)"; fi
  done
}

cmd_promote() {
  local id="$1"; local d="$STAGING/$id"
  [[ -d "$d" ]] || { echo "오류: staging 없음: $id"; exit 5; }
  ( cd "$d" && find . -type f ) | while read -r f; do
    f="${f#./}"; local live; live=$(resolve "$f"); local st="$d/$f"
    mkdir -p "$(dirname "$live")"
    if cmp -s "$st" "$live"; then
      echo "  IDEMPOTENT $f (live와 동일 → 스킵, 재적용 안전)"
    else
      cp "$st" "$live"; echo "  PROMOTE    $f -> $live"
    fi
  done
  bash "$LEDGER" commit "$id"
}

cmd_drop() {
  local id="$1"; local d="$STAGING/$id"
  rm -rf "$d"
  python3 - "$PROFILE_DIR/changes/ledger.json" "$id" <<'PY'
import sys, json
l, i = sys.argv[1:3]
d = json.load(open(l))
if i in d["entries"]:
    d["entries"][i]["status"] = "DROPPED"
    json.dump(d, open(l, "w"), indent=2, ensure_ascii=False)
PY
  echo "DROP $id — staging 폐기, live 보존, 장부 DROPPED"
}

[[ $# -ge 1 ]] || { usage; exit 1; }
case "$1" in
  init)    shift; [[ $# -ge 3 ]] || { usage; exit 1; }; cmd_init "$@" ;;
  diff)    shift; [[ $# -eq 1 ]] || { usage; exit 1; }; cmd_diff "$@" ;;
  promote) shift; [[ $# -eq 1 ]] || { usage; exit 1; }; cmd_promote "$@" ;;
  drop)    shift; [[ $# -eq 1 ]] || { usage; exit 1; }; cmd_drop "$@" ;;
  *) usage; exit 1 ;;
esac
