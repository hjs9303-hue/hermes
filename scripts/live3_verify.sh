#!/usr/bin/env bash
# 261217-9931 실시간 정보 3종 — 3단 실사용 검증 (pickle_2)
# 1단: 화면이 받는 스냅샷이 실제 값(일꾼·생활 레이더)을 담고 있는가
# 2단: 1초 SSE 가 정말 1초 간격으로 오는가
# 3단: /collab 이 새 화면 조각을 싣고 있고, 공부앱·음악앱이 그대로 200 인가
set -u
B=http://127.0.0.1:8082
fail=0

echo "[1단] /api/live3/snapshot 값 실측"
python3 - <<'PY' || fail=1
import json, sys, urllib.request
d = json.load(urllib.request.urlopen("http://127.0.0.1:8082/api/live3/snapshot", timeout=8))
w = d.get("workers") or {}
assert d.get("ok") is True, "ok 가 아님"
assert (w.get("total") or 0) > 0, "일꾼이 0명"
assert (d.get("life") or {}).get("line"), "생활 레이더 1줄이 비었음"
print("  일꾼 %d명 · 프록시 %s · 배너: %s" % (w.get("total"), (d.get("proxy") or {}).get("state"),
                                          (d.get("life") or {}).get("line")[:60]))
PY

echo "[2단] /api/live3/stream 1초 간격 실측"
n=$(timeout 4 curl -sN "$B/api/live3/stream" | grep -c '^event: live' || true)
echo "  4초 동안 live 이벤트 ${n}건"
if [ "${n:-0}" -lt 2 ]; then echo "  실패: 1초 스트림이 안 옴"; fail=1; fi

echo "[3단] 화면 연결·주변 앱 무사고"
curl -s -m 8 "$B/collab" | grep -q 'collab-live3' || { echo "  실패: /collab 에 새 화면 조각이 없음"; fail=1; }
for p in /study-app /music-app; do
  code=$(curl -s -m 8 -o /dev/null -w '%{http_code}' "$B$p")
  echo "  $p $code"
  [ "$code" = "200" ] || fail=1
done

if [ "$fail" = "0" ]; then echo "OK 3단 통과"; else echo "FAIL"; fi
exit "$fail"
