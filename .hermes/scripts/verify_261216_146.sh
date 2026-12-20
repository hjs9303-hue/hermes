#!/usr/bin/env bash
# 261216-146 3단 실사용 검증 — 설치형 앱 9종.
#   1단: 설치 정보(매니페스트·아이콘·서비스워커)가 로그인 없이 200 으로 열리는가
#   2단: 브라우저가 '설치 가능'으로 보는가(매니페스트 파싱·아이콘 로드·서비스워커 활성·설치가능 오류 0)
#   3단: 폰(390x844)·PC(1280x800)에서 가로 넘침 0 · 콘솔 오류 0
# 통과하면 rc=0, 하나라도 어긋나면 rc=1.
set -u
HOST="${PWA_HOST:-https://musewave.tail62e386.ts.net:8443}"
fail=0
say() { printf '%s\n' "$*"; }

say "== 1단 설치 정보 URL =="
for u in /manifest-collab.json /manifest-study.json /manifest-invest.json /manifest-aptech.json \
         /manifest-life.json /manifest-news.json /shift-app/manifest.json /music-app/manifest.json \
         /work-app/manifest.webmanifest /collab-sw.js /invest-sw.js /study-sw.js /aptech-sw.js \
         /life-sw.js /news-sw.js /shift-app/sw.js /music-app/sw.js /work-app/sw.js \
         /collab-icon-192.png /collab-icon-512.png /collab-maskable-512.png \
         /study-app-192.png /study-app-512.png /study-app-maskable-512.png \
         /invest-icon-192.png /invest-icon-512.png /invest-maskable-512.png \
         /aptech-icon-192.png /aptech-icon-512.png /aptech-maskable-512.png \
         /life-icon-192.png /life-icon-512.png /life-maskable-512.png \
         /news-icon-192.png /news-icon-512.png /news-maskable-512.png \
         /music-maskable-512.png /shift-app/img/icon-192.png /shift-app/img/icon-512.png \
         /shift-app/img/icon-maskable-512.png /work-app/img/work-icon-192.png \
         /work-app/img/work-icon-512.png /work-app/img/work-icon-maskable-512.png \
         /static/shared/pwa-install.js; do
  code=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 12 "$HOST$u")
  if [ "$code" != "200" ]; then say "FAIL $code $u"; fail=1; fi
done
[ "$fail" = "0" ] && say "1단 OK (45개 주소 200)"

say "== 2·3단 브라우저 검수 =="
OUT=$(/home/fred9303/.hermes/venvs/ui-check/bin/python /home/fred9303/.hermes/scripts/verify_261216_146_browser.py 2>&1)
rc=$?
printf '%s\n' "$OUT"
[ "$rc" != "0" ] && fail=1

if [ "$fail" = "0" ]; then say "RESULT: PASS"; else say "RESULT: FAIL"; fi
exit "$fail"
