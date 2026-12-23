#!/bin/bash
# DB 역할 고정 검증: 5434=hermes 운영, 5435=personalos
EXPECTED_5435="5435.*personalos"
EXPECTED_5435="5435.*personalos"
ERRORS=0
for f in /home/fred9303/.hermes/runtime/config/bots/*.env /home/fred9303/.hermes/runtime/config/bots/*..env; do
  [ -f "$f" ] || continue
  if grep -qE '5435' "$f" && ! grep -qE '5435.*personalos|DATABASE_URL.*5435' "$f"; then
    echo "ROLE_MISMATCH:$f"
    ERRORS=$((ERRORS+1))
  fi
  if grep -qE '5435' "$f" && ! grep -qE '5435.*personalos|DATABASE_URL.*5435' "$f"; then
    echo "ROLE_MISMATCH:$f"
    ERRORS=$((ERRORS+1))
  fi
done
if [ $ERRORS -eq 0 ]; then
  echo "DB_ROLES_OK"
  exit 0
else
  echo "DB_ROLES_ERRORS:$ERRORS"
  exit 1
fi
