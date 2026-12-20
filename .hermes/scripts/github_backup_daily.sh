#!/bin/bash
# 261220 muse_4 / 261221 갈래C: force-push 1벌 -> 부모 체인 이력 + 날짜 태그 14일, 비밀 패턴 확장
set -euo pipefail
cd /home/fred9303/.hermes
LOG=/home/fred9303/.hermes/logs/github_backup.log
SECRET_RE='BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{20}|github_pat_[A-Za-z0-9_]{20}|sk-[A-Za-z0-9]{20}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10}|AIza[A-Za-z0-9_-]{30}|glpat-[A-Za-z0-9_-]{15}|npm_[A-Za-z0-9]{30}|pypi-[A-Za-z0-9_-]{20}|[0-9]{8,10}:AA[A-Za-z0-9_-]{30}|eyJ[A-Za-z0-9_-]{20}\.[A-Za-z0-9_-]{10}\.'
if git grep -IlE "$SECRET_RE" HEAD -- . | grep -q .; then
  echo "$(date -Is) ABORT secret pattern found" >> "$LOG"; exit 1
fi
export GIT_INDEX_FILE=$(mktemp)
trap 'rm -f "$GIT_INDEX_FILE"' EXIT
git read-tree HEAD
git add -f -- scripts/*.py scripts/*.sh \
  services/runtime/dashboard/music_src/modules services/runtime/dashboard/music_src/parts \
  services/runtime/dashboard/music_src/template.html services/runtime/dashboard/index_src \
  services/runtime/dashboard/release.py services/runtime/dashboard/RELEASE.md 2>/dev/null || true
git rm -r --cached -q --ignore-unmatch -- 'scripts/*.bak*' 'services/runtime/dashboard/music_src/dist' 2>/dev/null || true
if git grep --cached -IlE "$SECRET_RE" -- scripts services 2>/dev/null | grep -q .; then
  echo "$(date -Is) ABORT secret pattern in source" >> "$LOG"; exit 1
fi
TREE=$(git write-tree)
git fetch -q git@github-backup:hjs9303-hue/hermes.git main 2>/dev/null || true
PARENT=$(git rev-parse -q --verify FETCH_HEAD 2>/dev/null || echo none)
RTREE=$(git rev-parse -q --verify 'FETCH_HEAD^{tree}' 2>/dev/null || echo none)
if [ "$RTREE" = "$TREE" ]; then
  echo "$(date -Is) skip unchanged $TREE" >> "$LOG"; exit 0
fi
if [ "$PARENT" != "none" ]; then
  C=$(git commit-tree "$TREE" -p "$PARENT" -m "backup snapshot $(date +%F)")
else
  C=$(git commit-tree "$TREE" -m "backup snapshot $(date +%F)")
fi
# force 없이 fast-forward만. 실패하면 알림 래퍼가 잡는다.
git push -q git@github-backup:hjs9303-hue/hermes.git "$C:refs/heads/main"
git push -q git@github-backup:hjs9303-hue/hermes.git "$C:refs/tags/backup-$(date +%F)" 2>/dev/null || true
# 14일 지난 날짜 태그 정리 (실패해도 백업 자체는 성공)
CUTOFF=$(date -d '14 days ago' +%F)
git ls-remote --tags git@github-backup:hjs9303-hue/hermes.git 'refs/tags/backup-*' 2>/dev/null | \
  awk '{print $2}' | sed 's|refs/tags/backup-||' | while read -r d; do
    if [ "$d" \< "$CUTOFF" ]; then
      git push -q git@github-backup:hjs9303-hue/hermes.git ":refs/tags/backup-$d" 2>/dev/null || true
    fi
  done
echo "$(date -Is) pushed $C parent=$PARENT files=$(git ls-tree -r --name-only "$TREE" | wc -l)" >> "$LOG"
