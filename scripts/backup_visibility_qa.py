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
# 2) Persistent (261225-P1-TIMER-CRON-UNIFY: 허브 흡수로 타이머 유닛을 backups 로 옮긴 경우 hub 등록으로 대체 확인)
_hub_txt = ""
for _hp in ("timer_hub_core038.py", "timer_hub_27.py", "timer_hub_37.py"):
    try:
        _hub_txt += (HOME / ".hermes/scripts" / _hp).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        pass
for u in ["restic-backup-share","important-data-backup","hermes-weekly-backup","capacity-guard"]:
    _tp = UNIT/f"{u}.timer"
    if _tp.exists():
        t = _tp.read_text()
        check(f"Persistent {u}", "Persistent=true" in t)
    else:
        _absorbed = f'"{u}"' in _hub_txt
        check(f"Persistent {u}", _absorbed, "timer→hub" if _absorbed else "timer missing & not in hub")
# 3) 죽은 cron 없음
cron = subprocess.run(["crontab","-l"], capture_output=True, text=True, timeout=60).stdout
check("죽은 cron news_impact 없음", "news_impact_alerter.py >>" not in cron.replace("#","",0) or
      all(l.strip().startswith("#") for l in cron.splitlines() if "news_impact_alerter" in l))
check("auto_coord 09:30 경합 없음", "*/30 * * * * /usr/bin/python3 /home/fred9303/.hermes/scripts/auto_coord.py" not in cron)
# 4) cron 백업 알림 래퍼 연결 (261225 TIMER-CRON-UNIFY: 크론→timer_hub_core038 daily 로 이관된 몫도 합산)
_wrap_cnt = cron.count("run_with_alert.sh")
try:
    _h38_txt = (HOME / ".hermes/scripts/timer_hub_core038.py").read_text(encoding="utf-8", errors="ignore")
    if "261225-P1-TIMER-CRON-UNIFY" in _h38_txt:
        _wrap_cnt += _h38_txt.count("run_with_alert.sh")
except OSError:
    pass
check("cron 백업 알림 래퍼", _wrap_cnt >= 5, f"count={_wrap_cnt}(cron+hub)")
# 5) Kuma 상태 신선도 (10분 이내 갱신)
st = HOME/".hermes/state/kuma_team_alert.json"
age = time.time() - st.stat().st_mtime if st.exists() else 99999
check("Kuma 감시 생존", age < 600, f"age={int(age)}s")
# 6) restic 공유 최근 스냅샷 48시간 이내 (로그 BACKUP OK 기준)
def log_age_days(log, pat):
    p = HOME/".hermes/logs"/log
    # 261225-P1-QUEUE-TRANSITION-LOOP-FIX: 일일 로그회전으로 현재 로그가 비거나 지워졌을 때
    # 회전본(.1, .1.gz, .2.gz...)까지 뒤져 마지막 성공 기록을 찾는다.
    import gzip
    def _read(cand):
        try:
            if str(cand).endswith(".gz"):
                with gzip.open(cand, "rt", errors="ignore") as fh:
                    return fh.read().splitlines()
            return cand.read_text(errors="ignore").splitlines()
        except OSError:
            return []
    lines = []
    try:
        lines = p.read_text(errors="ignore").splitlines()
    except OSError:
        lines = []
    if not any(re.search(pat, l) for l in lines):
        cands = sorted((HOME/".hermes/logs").glob(p.name+".*"), key=lambda x: x.name)
        for c in cands:
            lines += _read(c)
    best = None
    for l in lines:
        if re.search(pat, l):
            m = re.match(r"(\d{4}-\d{2}-\d{2})", l)
            if m:
                d = datetime.date.fromisoformat(m.group(1))
                if best is None or d > best:
                    best = d
    return (datetime.date.today() - best).days if best else None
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
    # 261225-P1-TIMER-CRON-UNIFY: zero-routines 는 timer-hub-core038-15m 이 실행한다(state-heal 흡수).
    _h38 = subprocess.run(["systemctl","--user","is-enabled","timer-hub-core038-15m.timer"], capture_output=True, text=True, timeout=60).stdout.strip()
    _hub_ok = ('"auth-backup-encrypted"' in _hub) and (_zr == "enabled" or _h38 == "enabled")
except OSError:
    pass
check("인증 암호화 타이머", _state == "enabled" or _hub_ok, _state + (" +hub27(흡수)" if _hub_ok and _state != "enabled" else ""))
d = log_age_days("auth_backup_encrypted.log", r"AUTH_ENCRYPTED_OK")
check("인증 암호화 2일 이내 성공", d is not None and d <= 2, f"days={d}")
msg = f"{time.strftime('%F %T')} QA {'FAIL '+', '.join(fails) if fails else 'PASS 전부 통과'}"
with open(LOG, "a") as f: f.write(msg + "\n")
print(msg)
sys.exit(1 if fails else 0)
