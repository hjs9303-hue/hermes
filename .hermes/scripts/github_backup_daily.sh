#!/bin/bash
# 261220 muse_4: 추적 파일 + 핵심 스크립트/앱 소스 스냅샷을 GitHub 비공개 저장소에 매일 백업
set -euo pipefail
cd /home/fred9303/.hermes
LOG=/home/fred9303/.hermes/logs/github_backup.log
if git grep -IlE 'BEGIN (RSA|OPENSSH|EC) PRIVATE KEY|ghp_[A-Za-z0-9]{20}|sk-[A-Za-z0-9]{20}|AKIA[0-9A-Z]{16}' HEAD -- . | grep -q .; then
  echo "$(date -Is) ABORT secret pattern found" >> "$LOG"; exit 1
fi
export GIT_INDEX_FILE=$(mktemp)
trap 'rm -f "$GIT_INDEX_FILE"' EXIT
git read-tree HEAD
# 핵심 소스 추가 (캐시·백업·조립본 제외)
git add -f -- scripts/*.py scripts/*.sh \
  services/runtime/dashboard/music_src/modules services/runtime/dashboard/music_src/parts \
  services/runtime/dashboard/music_src/template.html services/runtime/dashboard/index_src \
  services/runtime/dashboard/release.py services/runtime/dashboard/RELEASE.md 2>/dev/null || true
git rm -r --cached -q --ignore-unmatch -- 'scripts/*.bak*' 'services/runtime/dashboard/music_src/dist' 2>/dev/null || true
# 추가분 비밀 스캔
if git grep --cached -IlE 'BEGIN (RSA|OPENSSH|EC) PRIVATE KEY|ghp_[A-Za-z0-9]{20}|sk-[A-Za-z0-9]{20}|AKIA[0-9A-Z]{16}' -- scripts services 2>/dev/null | grep -q .; then
  echo "$(date -Is) ABORT secret pattern in source" >> "$LOG"; exit 1
fi
TREE=$(git write-tree)
git fetch -q git@github-backup:hjs9303-hue/hermes.git main 2>/dev/null || true
RTREE=$(git rev-parse 'FETCH_HEAD^{tree}' 2>/dev/null || echo none)
if [ "$RTREE" = "$TREE" ]; then
  echo "$(date -Is) skip unchanged $TREE" >> "$LOG"; exit 0
fi
C=$(git commit-tree "$TREE" -m "backup snapshot $(date +%F)")
git push -q --force git@github-backup:hjs9303-hue/hermes.git "$C:refs/heads/main"
echo "$(date -Is) pushed $C files=$(git ls-tree -r --name-only "$TREE" | wc -l)" >> "$LOG"
