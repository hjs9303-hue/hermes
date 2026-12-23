#!/usr/bin/env bash
# 261223-CORE-025: last-good 태그 기준 안전 롤백 스크립트 (파일 삭제 금지)
set -euo pipefail

REPO_DIR="${HERMES_REPO_DIR:-/home/fred9303/.hermes}"
TAG_NAME="last-good"

usage() {
  cat <<'EOF'
사용법: safe_rollback_last_good.sh <명령> [옵션]

명령:
  status              현재 HEAD와 last-good 태그 상태 비교 (읽기 전용)
  mark-good           현재 HEAD를 last-good 태그로 지정 (git tag -f last-good HEAD)
  rollback [--apply]  last-good 이후 커밋을 git revert로 안전 복구 (기본: 미리보기)
  ruff-check          ~/.hermes/scripts/*.py 치명 문법/빈 except 0토큰 검사

안전 원칙:
  - git reset --hard, git clean, rm 등 파일 삭제 명령을 절대 사용하지 않습니다.
  - rollback은 --apply 옵션을 주어야 실제 revert 및 커밋을 수행합니다.
EOF
}

cmd="${1:-status}"
shift || true

case "$cmd" in
  -h|--help|help)
    usage
    exit 0
    ;;
  status)
    echo "[repo] $REPO_DIR"
    echo "[HEAD] $(git -C "$REPO_DIR" rev-parse --short HEAD) ($(git -C "$REPO_DIR" log -1 --format=%s))"
    if git -C "$REPO_DIR" rev-parse -q --verify "refs/tags/$TAG_NAME" >/dev/null; then
      TAG_SHA=$(git -C "$REPO_DIR" rev-parse --short "$TAG_NAME")
      echo "[last-good] $TAG_SHA"
      COUNT=$(git -C "$REPO_DIR" rev-list --count "${TAG_NAME}..HEAD")
      echo "[commits since last-good] $COUNT"
      if [[ "$COUNT" -gt 0 ]]; then
        git -C "$REPO_DIR" log --oneline "${TAG_NAME}..HEAD"
      fi
    else
      echo "[last-good] 태그 없음 (필요 시 mark-good 명령으로 현재 HEAD에 지정)"
    fi
    ;;
  mark-good)
    git -C "$REPO_DIR" tag -f "$TAG_NAME" HEAD
    echo "[mark-good] $TAG_NAME -> $(git -C "$REPO_DIR" rev-parse --short HEAD)"
    ;;
  rollback)
    APPLY=0
    if [[ "${1:-}" == "--apply" ]]; then
      APPLY=1
    fi
    if ! git -C "$REPO_DIR" rev-parse -q --verify "refs/tags/$TAG_NAME" >/dev/null; then
      echo "[error] '$TAG_NAME' 태그가 없습니다. 먼저 mark-good로 기준점을 지정하세요." >&2
      exit 1
    fi
    COUNT=$(git -C "$REPO_DIR" rev-list --count "${TAG_NAME}..HEAD")
    if [[ "$COUNT" -eq 0 ]]; then
      echo "[rollback] HEAD가 이미 $TAG_NAME 와 동일합니다. 되돌릴 커밋이 없습니다."
      exit 0
    fi
    echo "[rollback] 대상 커밋 ($COUNT 건):"
    git -C "$REPO_DIR" log --oneline "${TAG_NAME}..HEAD"
    if [[ "$APPLY" -eq 0 ]]; then
      echo "[dry-run] 실제 실행하려면: $0 rollback --apply"
      exit 0
    fi
    if [[ -n "$(git -C "$REPO_DIR" status --porcelain --untracked-files=no)" ]]; then
      echo "[error] 추적 파일에 커밋되지 않은 변경사항이 있습니다. 정리 후 다시 실행하세요." >&2
      exit 1
    fi
    git -C "$REPO_DIR" revert --no-commit "${TAG_NAME}..HEAD"
    git -C "$REPO_DIR" commit -m "rollback: restore ${TAG_NAME} ($(git -C "$REPO_DIR" rev-parse --short "$TAG_NAME"))"
    echo "[rollback] 완료: 파일 삭제 없이 $TAG_NAME 상태로 안전 복구 커밋 생성됨"
    ;;
  ruff-check)
    ruff check --select E9,F63,F7,F82,S110 "$REPO_DIR"/scripts/*.py --statistics
    ;;
  *)
    echo "[error] 알 수 없는 명령: $cmd" >&2
    usage
    exit 1
    ;;
esac
