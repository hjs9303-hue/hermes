#!/bin/bash
# 261221 muse_4 갈래A 수리: 드라이브 제미나이_함 -> NAS 공유/제미나이_함 동기화
# - rc를 명령 직후 캡처한다. $(date) 뒤 $?는 date의 rc라 항상 0이던 성공 위장 제거.
# - 실패 시 #긴급비상 알림(상태 전이 또는 1시간 간격만, 스팸 방지), 복구 시 #총괄 알림.
# - 마운트 실패도 성공(exit 0)으로 숨기지 않는다.
# - 상위 폴더 .md.md 복제 정리: .md와 동일하면 아카이브, 짝이 없으면 .md로 정본화.
set -uo pipefail
DST=/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함
LOG=/home/fred9303/.hermes/logs/gemini_box_sync.log
STATE=/home/fred9303/.hermes/state/gemini_box_sync_alert.json
BUS=/home/fred9303/.hermes/scripts/team_bus.py
mkdir -p "$(dirname "$LOG")" "$(dirname "$STATE")"

alert() { # $1=topic $2=msg $3=kind
  /usr/bin/python3 "$BUS" send "$1" "$2" --from muse_4 --kind "$3" >> "$LOG" 2>&1 || true
}
# 상태 기록 + 알림 필요 여부 판정 (fail 전이/1시간 경과 시에만 긴급 알림)
decide() { # $1=ok|fail $2=rc ; 출력: alert|recover|none
  /usr/bin/python3 - "$STATE" "$1" "$2" <<'PY'
import json, pathlib, sys, time
p = pathlib.Path(sys.argv[1]); status = sys.argv[2]; rc = sys.argv[3]
try: st = json.loads(p.read_text())
except Exception: st = {}
now = int(time.time()); prev = st.get("status", "")
out = "none"
if status == "fail" and (prev != "fail" or now - int(st.get("last_alert", 0)) >= 3600):
    out = "alert"; st["last_alert"] = now
if status == "ok" and prev == "fail":
    out = "recover"
st.update({"status": status, "rc": rc, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
p.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
print(out)
PY
}

if ! mountpoint -q /mnt/nas_10tb; then
  echo "$(date -Is) sync rc=1 reason=nas_not_mounted" >> "$LOG"
  [ "$(decide fail 1)" = "alert" ] && alert "#긴급비상" "[제미나이_함 동기화 실패] NAS 미마운트로 동기화 불가 (rc=1). 로그: gemini_box_sync.log" wake
  exit 1
fi
mkdir -p "$DST"
nice -n 15 rclone copy gemini_box: "$DST" --drive-export-formats md --max-age 7d --timeout 120s >> "$LOG" 2>&1
RC=$?
echo "$(date -Is) sync rc=$RC" >> "$LOG"
if [ "$RC" -ne 0 ]; then
  [ "$(decide fail "$RC")" = "alert" ] && alert "#긴급비상" "[제미나이_함 동기화 실패] rclone rc=$RC (gemini_box 원격/인증 확인 필요). 로그: gemini_box_sync.log" wake
  exit "$RC"
fi
# .md.md 복제 정리 (상위 폴더만; 하위 반영완료/ 등은 동기화 원본 명명이라 건드리지 않음)
/usr/bin/python3 - "$DST" >> "$LOG" 2>&1 <<'PY'
import pathlib, shutil, sys, time
D = pathlib.Path(sys.argv[1])
arch = D / "_복제아카이브_20261221"
moved = renamed = kept = 0
for p in sorted(D.glob("*.md.md")):
    sib = D / p.name[:-3]
    if sib.exists() and sib.read_bytes() == p.read_bytes():
        arch.mkdir(exist_ok=True)
        dst = arch / p.name
        if dst.exists() and dst.read_bytes() == p.read_bytes():
            p.unlink()  # 아카이브에 동일본 이미 있음(반복 동기화 재다운로드분)
        else:
            shutil.move(str(p), str(dst))
        moved += 1
    elif not sib.exists():
        p.rename(sib); renamed += 1
    else:
        kept += 1  # 내용 다른 짝은 임의로 지우지 않고 남겨 경고로 드러낸다
print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} mdmd_cleanup archived={moved} renamed={renamed} kept_diff={kept}")
PY
PRC=$?
echo "$(date -Is) mdmd_cleanup rc=$PRC" >> "$LOG"
if [ "$PRC" -ne 0 ]; then
  [ "$(decide fail "$PRC")" = "alert" ] && alert "#긴급비상" "[제미나이_함 복제 정리 실패] rc=$PRC. 로그: gemini_box_sync.log" wake
  exit "$PRC"
fi
[ "$(decide ok 0)" = "recover" ] && alert "#총괄" "[제미나이_함 동기화 복구] rclone rc=0 실측 확인." info
exit 0
