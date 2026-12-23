#!/bin/bash
# 경로 드리프트 검증: config SSOT 경로만 사용하는지 확인
SSOT="/home/fred9303/.hermes/runtime/config/bots"
VIOLATIONS=0
for f in /home/fred9303/.hermes/profiles/*/runtime/config/bots/*.env /home/fred9303/.hermes/profiles/*/runtime/config/bots/*..env; do
  [ -f "$f" ] || continue
  if [ "$f" != "$SSOT"* ]; then
    echo "DRIFT:$f"
    VIOLATIONS=$((VIOLATIONS+1))
  fi
done
if [ $VIOLATIONS -eq 0 ]; then
  echo "PATH_DRIFT_OK"
  exit 0
else
  echo "PATH_DRIFT_ERRORS:$VIOLATIONS"
  exit 1
fi
