#!/usr/bin/env python3
# 261221 갈래C 검수 패턴: 백업/모니터링 누수 재발 방지 점검 (매일 08:55)
# 하나라도 어긋나면 FAIL 기록 + 종료코드 1 (아침 요약에 ❌로 표시됨)
import datetime, os, pathlib, re, stat, subprocess, sys, time
HOME = pathlib.Path.home()
LOG = HOME / ".hermes/logs/backup_visibility_qa.log"
fails, warns = [], []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" {detail}" if detail else ""))
    if not cond: fails.append(f"{name} {detail}")
UNIT = HOME / ".config/systemd/user"
# 1) 재시도 창: dawn-only가 2-5 전용으로 되돌아가지 않았는지
for u in ["restic-backup-share","important-data-backup","hermes-weekly-backup","hermes-4tb-backup"]:
    conf = UNIT/f"{u}.service.d/dawn-only.conf"
    t = conf.read_text() if conf.exists() else ""
    check(f"재시도창 {u}", "backup_window_gate.sh 2-11" in t)
# 2) Persistent
for u in ["restic-backup-share","important-data-backup","hermes-weekly-backup","capacity-guard"]:
    t = (UNIT/f"{u}.timer").read_text() if (UNIT/f"{u}.timer").exists() else ""
    check(f"Persistent {u}", "Persistent=true" in t)
# 3) 죽은 cron 없음
cron = subprocess.run(["crontab","-l"], capture_output=True, text=True, timeout=60).stdout
check("죽은 cron news_impact 없음", "news_impact_alerter.py >>" not in cron.replace("#","",0) or
      all(l.strip().startswith("#") for l in cron.splitlines() if "news_impact_alerter" in l))
check("auto_coord 09:30 경합 없음", "*/30 * * * * /usr/bin/python3 /home/fred9303/.hermes/scripts/auto_coord.py" not in cron)
# 4) cron 백업 알림 래퍼 연결
check("cron 백업 알림 래퍼", cron.count("run_with_alert.sh") >= 5, f"count={cron.count('run_with_alert.sh')}")
# 5) Kuma 상태 신선도 (10분 이내 갱신)
st = HOME/".hermes/state/kuma_team_alert.json"
age = time.time() - st.stat().st_mtime if st.exists() else 99999
check("Kuma 감시 생존", age < 600, f"age={int(age)}s")
# 6) restic 공유 최근 스냅샷 48시간 이내 (로그 BACKUP OK 기준)
def log_age_days(log, pat):
    p = HOME/".hermes/logs"/log
    try: lines = p.read_text(errors="ignore").splitlines()
    except OSError: return None
    for l in reversed(lines):
        if re.search(pat, l):
            m = re.match(r"(\d{4}-\d{2}-\d{2})", l)
            if m:
                d = datetime.date.fromisoformat(m.group(1))
                return (datetime.date.today() - d).days
    return None
d = log_age_days("restic_backup_share.log", r"BACKUP OK")
check("restic 공유 2일 이내 성공", d is not None and d <= 2, f"days={d}")
d = log_age_days("offsite_backup.log", r"offsite ok")
check("오프사이트 8일 이내 성공", d is not None and d <= 8, f"days={d}")
# 7) 인증 파일 권한
for rel in [".hermes/runtime/config/gateway.env", ".hermes/config/config.yaml"]:
    f = HOME/rel
    mode = stat.S_IMODE(f.stat().st_mode) if f.exists() else 0
    check(f"권한600 {rel}", mode == 0o600, oct(mode))
# 8) 오케스트레이터 실패 기록 구조
t = (HOME/".hermes/scripts/backup_orchestrator.py").read_text()
check("오케스트레이터 FAIL 기록", "FAIL {unit}" in t and "exec-condition" in t)
# 9) 인증 암호화 백업 (2026-12-21 muse_4): 타이머 등록 + 최근 2일 성공
r = subprocess.run(["systemctl","--user","is-enabled","auth-backup-encrypted.timer"], capture_output=True, text=True, timeout=60)
_state = r.stdout.strip()
_hub_ok = False
try:
    _hub = (HOME/".hermes/scripts/timer_hub_27.py").read_text(encoding="utf-8", errors="ignore")
    _zr = subprocess.run(["systemctl","--user","is-enabled","zero-routines.timer"], capture_output=True, text=True, timeout=60).stdout.strip()
    _hub_ok = ('"auth-backup-encrypted"' in _hub) and (_zr == "enabled")
except OSError:
    pass
check("인증 암호화 타이머", _state == "enabled" or _hub_ok, _state + (" +hub27(흡수)" if _hub_ok and _state != "enabled" else ""))
d = log_age_days("auth_backup_encrypted.log", r"AUTH_ENCRYPTED_OK")
check("인증 암호화 2일 이내 성공", d is not None and d <= 2, f"days={d}")
msg = f"{time.strftime('%F %T')} QA {'FAIL '+', '.join(fails) if fails else 'PASS 전부 통과'}"
with open(LOG, "a") as f: f.write(msg + "\n")
print(msg)
sys.exit(1 if fails else 0)
