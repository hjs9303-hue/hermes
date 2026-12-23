#!/usr/bin/env bash
set -euo pipefail

BASE="${1:-.}"
echo "=== Hermes Migration Verification ==="
echo "base: $BASE"

# 1. Token location
echo ""
echo "--- Telegram Token ---"
count=$(grep -r "^TELEGRAM_BOT_TOKEN=" "$BASE/profiles" 2>/dev/null | grep -v ".env.example" | wc -l || true)
echo "profile .env tokens: $count"
if [ -f "$BASE/runtime/registry/telegram_token.env" ]; then
  echo "canonical token: EXISTS"
else
  echo "canonical token: MISSING"
fi

# 2. Cron checks
echo ""
echo "--- Cron Jobs ---"
if [ -f "$BASE/runtime/jobs/jobs.json" ]; then
  total=$(jq '.jobs | length' "$BASE/runtime/jobs/jobs.json")
  direct=$(grep -c "HERMES_PROFILE=" "$BASE/runtime/jobs/jobs.json" || true)
  profile_path=$(grep -c "profiles/" "$BASE/runtime/jobs/jobs.json" || true)
  with_worker=$(jq '[.jobs[] | select(has("worker_id"))] | length' "$BASE/runtime/jobs/jobs.json")
  echo "total: $total"
  echo "HERMES_PROFILE refs: $direct"
  echo "profile path refs: $profile_path"
  echo "with worker_id: $with_worker"
else
  echo "jobs.json: MISSING"
fi

# 3. Registry checks
echo ""
echo "--- Registries ---"
for f in runtime/registry/worker_registry.yaml runtime/registry/migration_lock.yaml; do
  if [ -f "$BASE/$f" ]; then
    echo "$f: EXISTS"
  else
    echo "$f: MISSING"
  fi
done

# 4. Enforcement checks
echo ""
echo "--- Enforcement ---"
if [ -f "$BASE/governance/runtime/enforcement_registry.yaml" ]; then
  rules=$(grep -c '"rule_id"' "$BASE/governance/runtime/enforcement_registry.yaml" || true)
  echo "rules: $rules"
else
  echo "enforcement_registry.yaml: MISSING"
fi

echo ""
echo "=== Verification Complete ==="
