"""zero_routines domain module: zr_infra (19 routines, ZR_4SPLIT_V1)."""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
from zr_modules.zr_core import *
from zr_modules.zr_core import _chrome_is_orphan, _is_real_notify, _l21_flag, _notify_cmd, _pump_notify, _run, _run_zero_script, _z5_enabled, _z5_skip  # [AUTO_PRIV_FIX]
from zr_modules import zr_core as _core

def r03_app_health(apply=False):
    targets = ["music-app", "study-app", "shift-app", ""]
    bad, ok = [], 0
    for t in targets:
        url = "http://127.0.0.1:8082/" + t
        try:
            r = urllib.request.urlopen(url, timeout=4)
            if r.status == 200:
                ok += 1
            else:
                bad.append("%s=%s" % (t or "/", r.status))
        except Exception as e:
            bad.append("%s=%s" % (t or "/", type(e).__name__))
    return {"name": "r03_app_health", "field": "앱", "ok": not bad,
            "summary": "8082 4대 화면 HTTP: %d/4 정상 %s" % (ok, ("이상 " + ",".join(bad)) if bad else ""),
            "detail": bad}



def r07_rogue_process(apply=False):
    """CPU를 오래 잡아먹는 파이썬 프로세스 후보를 ps로 찾는다(죽이지 않음)."""
    code, out = _run(["ps", "-eo", "pid,pcpu,etimes,args", "--sort=-pcpu"], 20)
    hits = []
    for line in out.splitlines()[1:15]:
        p = line.split(None, 3)
        if len(p) < 4:
            continue
        try:
            pcpu = float(p[1]); et = int(p[2])
        except ValueError:
            continue
        if pcpu >= 50 and et >= 600 and ("python" in p[3] or "node" in p[3]):
            hits.append("%s %s%% %d초 %s" % (p[0], p[1], et, p[3][:50]))
    return {"name": "r07_rogue_process", "field": "서버·NAS", "ok": True, "warn": bool(hits),
            "summary": "10분 넘게 CPU 50%% 이상인 프로세스 %d건%s" % (len(hits), " (경고)" if hits else ""), "detail": hits[:5]}



def r08_shm_and_lock(apply=False):
    parts, ok = [], True
    if apply:
        code, out = _run([PY, SCRIPTS + "/shm_index_sync.py"], 120)
        parts.append("shm_index_sync rc=%s" % code)
        ok = ok and code == 0
    else:
        parts.append("shm_index_sync(미리보기)")
    code, out = _run([PY, SCRIPTS + "/core_lock.py", "due"] + (["--apply"] if apply else []), 60)
    parts.append("core_lock due: " + (out.splitlines()[-1][:100] if out.strip() else "rc=%s" % code))
    try:
        has = os.path.exists(os.path.join(SHM_CACHE, "queue_index.json"))
    except OSError:
        has = False
    parts.append("/dev/shm 캐시 %s" % ("있음" if has else "없음"))
    return {"name": "r08_shm_and_lock", "field": "서버·NAS", "ok": ok,
            "summary": " · ".join(parts)[:200], "detail": []}



def r81_silent_failure_watch(apply=False):
    """261219-Z05: 평시 0알림·0티켓·0AI, 실제 고장 시에만 소통버스+0순위 티켓 발행."""
    import sqlite3
    watch_state_path = pathlib.Path.home() / ".hermes/state/silent_failure_watch.json"
    try:
        ws = json.loads(watch_state_path.read_text(encoding="utf-8")) if watch_state_path.is_file() else {}
    except Exception:
        ws = {}

    failed_units = []
    rc, out = _run(["systemctl", "--user", "--failed", "--no-pager", "--plain", "--no-legend"], timeout=15)
    if rc == 0 and out.strip():
        failed_units = [ln.split()[0] for ln in out.strip().splitlines() if ln.strip()]

    err_burst = 0
    rc2, out2 = _run(["journalctl", "--user", "--since", "15 min ago", "--no-pager", "-p", "err..emerg", "-n", "120"], timeout=15)
    if rc2 == 0 and out2:
        err_burst = len(re.findall(r"No such file or directory|Traceback \(most recent call last\)", out2))

    ghost_cnt = 0
    wal_db = pathlib.Path.home() / ".hermes/state/tickets_wal.db"
    if wal_db.is_file():
        try:
            with sqlite3.connect(wal_db, timeout=3) as con:
                ghost_cnt = con.execute("SELECT COUNT(*) FROM tickets WHERE folder='대기' AND claimed_by!=''").fetchone()[0]
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    prev_ghost = int(ws.get("prev_ghost", 0))
    ghost_streak = (ghost_cnt > 0 and prev_ghost > 0)

    faults = []
    if failed_units:
        faults.append(f"failed_units={len(failed_units)}({','.join(failed_units[:3])})")
    if err_burst >= 3:
        faults.append(f"err_burst={err_burst}")
    if ghost_streak:
        faults.append(f"ghost_streak={prev_ghost}->{ghost_cnt}")

    now_ts = time.time()
    last_alert_ts = float(ws.get("last_alert_ts", 0))
    acted = []
    if faults and apply and (now_ts - last_alert_ts >= 7200):
        msg = f"[0토큰 감시] 조용한 고장 감지: {'; '.join(faults)}"
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:8090/events",
                data=json.dumps({"source": "zero_watch", "to": "muse", "task": "silent_failure", "status": "blocked", "summary": msg}).encode(),
                headers={"Content-Type": "application/json"},
            )
            urllib.request.urlopen(req, timeout=5)
            acted.append("bus_notified")
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

        # 0순위 수리 티켓 중복 방지 확인 후 생성
        wait_dir = pathlib.Path(QROOT) / "대기"
        prog_dir = pathlib.Path(QROOT) / "진행중"
        dup = any(wait_dir.glob("*silent_failure_auto*")) or any(prog_dir.rglob("*silent_failure_auto*"))
        if not dup and wait_dir.is_dir():
            tid = f"261219-Z{int(now_ts) % 10000:04d}"
            tfile = wait_dir / f"auto_silent_failure_auto_{tid}.md"
            tfile.write_text(
                f"---\nid: {tid}\ntitle: \"[0토큰감시] 자동 감지된 조용한 고장 수리 ({'; '.join(faults)[:60]})\"\n"
                f"owner: any\nprio: 0\npriority: 0\nstatus: \"대기\"\nready: true\ntier: light\nstage: 실행\n"
                f"project: 협업관제_큐구조\ncreated: \"{datetime.now().strftime('%Y-%m-%d %H:%M')}\"\n---\n\n"
                f"## 감지 내용\n- {msg}\n",
                encoding="utf-8",
            )
            acted.append(f"ticket:{tid}")
        ws["last_alert_ts"] = now_ts

    ws["prev_ghost"] = ghost_cnt
    ws["last_checked"] = datetime.now().isoformat(timespec="seconds")
    if apply:
        try:
            watch_state_path.parent.mkdir(parents=True, exist_ok=True)
            watch_state_path.write_text(json.dumps(ws, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    if not faults:
        return {"name": "r81_silent_failure_watch", "field": "고장감시", "ok": True,
                "summary": "정상 (failed=0, burst=0, ghost=0 · 무알림)", "detail": []}
    # 261221: 남의 유닛 failed 는 '경보'지 이 러너의 고장이 아니다.
    # failed_units 를 NG 로 승격하면 zero-routines 자신이 failed 가 되고 다음 회차가
    # 그것을 또 감지해 self-sustaining streak(7일 257회)이 됐다. 경보 발행은 그대로 두고 ok 만 분리한다.
    warn_only = all(f.startswith("failed_units=") for f in faults)
    return {"name": "r81_silent_failure_watch", "field": "고장감시", "ok": warn_only,
            "summary": f"고장{'경보' if warn_only else '감지'}: {'; '.join(faults)} ({','.join(acted) or 'cool/dry'})",
            "detail": faults}



def r18_db_backup_integrity(apply=False):
    """하루 1회 주요 SQLite DB 를 백업하고 백업본에 PRAGMA integrity_check 를 돌린다(0원).

    24시간 주기는 state 파일(zero_db_backup_integrity.json)에 기록한다.
    백업은 sqlite3 온라인 백업 API 로 뜨고(WAL 이 있어도 안전), 무결성 검사는 원본이 아니라
    백업본에만 돌린다. --apply 없이는 대상과 24시간 경과 여부만 보여 준다.
    """
    import shutil
    import sqlite3
    now = time.time()
    try:
        st = json.load(open(DB_INTEG_STATE, encoding="utf-8"))
        if not isinstance(st, dict):
            st = {}
    except Exception:
        st = {}
    try:
        last = float(st.get("last_run_ts") or 0)
    except Exception:
        last = 0.0
    force = "--force" in sys.argv
    due = force or (now - last) >= DB_INTEG_PERIOD
    targets = []
    for name, path in DB_INTEG_TARGETS:
        try:
            if os.path.isfile(path):
                targets.append((name, path, os.path.getsize(path)))
        except OSError:
            pass
    if not targets:
        return {"name": "r18_db_backup_integrity", "field": "서버·NAS", "ok": False,
                "summary": "SQLite DB 대상 0개 — 경로 확인 필요", "detail": []}
    if not due:
        hrs = (now - last) / 3600.0
        return {"name": "r18_db_backup_integrity", "field": "서버·NAS", "ok": bool(st.get("ok", True)),
                "summary": "24시간 내 완료(%.1f시간 전) · DB %d개 · 최근 integrity=%s — 생략"
                           % (hrs, len(targets), st.get("integrity_result") or "?"),
                "detail": []}
    label = datetime.now().strftime("%Y%m%d_%H%M%S")
    daydir = os.path.join(DB_INTEG_DIR, label)
    detail = []
    total_mb = sum(t[2] for t in targets) / 1048576.0
    if not apply:
        for name, path, size in targets:
            detail.append("%s %.1fMB <- %s" % (name, size / 1048576.0, path))
        return {"name": "r18_db_backup_integrity", "field": "서버·NAS", "ok": True,
                "summary": "백업+integrity_check 미리보기(24h 경과): DB %d개 %.1fMB 대상 — --apply 로 실행"
                           % (len(targets), total_mb),
                "detail": detail[:10]}
    os.makedirs(daydir, exist_ok=True)
    results = []
    ok_all = True
    t0 = time.time()
    for name, path, size in targets:
        dst = os.path.join(daydir, name)
        one = {"db": name, "src": path, "backup": dst, "src_bytes": size}
        try:
            scon = sqlite3.connect(path, timeout=15)
            dcon = sqlite3.connect(dst, timeout=15)
            try:
                with dcon:
                    scon.backup(dcon, pages=1024)
            finally:
                dcon.close()
                scon.close()
            c = sqlite3.connect(dst, timeout=15)
            try:
                rows = c.execute("PRAGMA integrity_check").fetchall()
            finally:
                c.close()
            ic = "; ".join(str(r[0]) for r in rows[:3]) if rows else "no rows"
            good = (len(rows) == 1 and str(rows[0][0]).lower() == "ok")
            one.update({"integrity": ic, "ok": good, "backup_bytes": os.path.getsize(dst)})
            if not good:
                ok_all = False
        except Exception as e:
            one.update({"ok": False, "integrity": "ERR %s: %s" % (type(e).__name__, str(e)[:120])})
            ok_all = False
        results.append(one)
        detail.append("%s: %s (%s) %.1fMB" % (name, "OK" if one.get("ok") else "FAIL",
                                              one.get("integrity"), one.get("backup_bytes", 0) / 1048576.0))
    # 오래된 백업 폴더 정리(최근 DB_INTEG_KEEP 개만 남김)
    try:
        olds = sorted(d for d in os.listdir(DB_INTEG_DIR)
                      if os.path.isdir(os.path.join(DB_INTEG_DIR, d)) and d != label)
        for d in (olds[:-DB_INTEG_KEEP] if len(olds) > DB_INTEG_KEEP else []):
            shutil.rmtree(os.path.join(DB_INTEG_DIR, d), ignore_errors=True)
    except Exception:
        pass
    if ok_all:
        state = {"last_run_ts": now, "last_run_at": datetime.now().isoformat(timespec="seconds"),
                 "ok": True, "integrity_result": "PASS", "backup_dir": daydir,
                 "elapsed_s": round(time.time() - t0, 1),
                 "results": [{k: v for k, v in r.items() if k != "src"} for r in results]}
    else:
        state = dict(st)
        state.update({"last_fail_ts": now, "last_fail_at": datetime.now().isoformat(timespec="seconds"),
                      "ok": False, "integrity_result": "FAIL", "backup_dir": daydir,
                      "elapsed_s": round(time.time() - t0, 1),
                      "results": [{k: v for k, v in r.items() if k != "src"} for r in results]})
    try:
        os.makedirs(os.path.dirname(DB_INTEG_STATE), exist_ok=True)
        tmp = DB_INTEG_STATE + ".tmp"
        json.dump(state, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, DB_INTEG_STATE)
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    good_n = sum(1 for r in results if r.get("ok"))
    return {"name": "r18_db_backup_integrity", "field": "서버·NAS", "ok": ok_all,
            "summary": "DB 백업 %d/%d · integrity_check %s (%.1fs) → %s"
                       % (good_n, len(results), "PASS" if ok_all else "FAIL",
                          time.time() - t0, daydir),
            "detail": detail[:12]}



def r19_zombie_chrome_cleanup(apply=False):
    """30분 이상 된 고아(ppid=1) chrome/chromium headless 프로세스만 골라 정리한다(261219-484).

    부모가 살아 있는(실제 서비스 중) 프로세스와 30분 미만(etimes<1800)은 건드리지 않는다.
    --apply 없이는 목록만 보여 준다.
    """
    import signal as _sig
    rc, out = _run(["ps", "-eo", "pid,ppid,etimes,args"], 20)
    if rc != 0:
        return {"name": "r19_zombie_chrome_cleanup", "field": "서버·NAS", "ok": False,
                "summary": "ps 실패: " + out[:120], "detail": []}
    z = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid, ppid, et = int(parts[0]), int(parts[1]), int(parts[2])
        except ValueError:
            continue
        args = parts[3]
        low = args.lower()
        if "chrom" not in low or "headless" not in low:
            continue
        if pid == os.getpid() or et < 1800:
            continue
        if not _chrome_is_orphan(ppid, pid):
            continue
        z.append({"pid": pid, "ppid": ppid, "etimes": et, "args": args[:160]})
    detail = ["pid %d ppid %d %d분 %s" % (x["pid"], x["ppid"], x["etimes"] // 60, x["args"][:90]) for x in z]
    if not z:
        return {"name": "r19_zombie_chrome_cleanup", "field": "서버·NAS", "ok": True,
                "summary": "30분↑ 고아 chrome-headless 0건 — 정리할 것 없음", "detail": []}
    if not apply:
        return {"name": "r19_zombie_chrome_cleanup", "field": "서버·NAS", "ok": True,
                "summary": "30분↑ 고아 chrome-headless %d건 (미리보기 — --apply 로 정리): %s"
                           % (len(z), ", ".join(str(x["pid"]) for x in z[:8])),
                "detail": detail[:10]}
    killed, failed = [], []
    for x in z:
        pid = x["pid"]
        try:
            os.kill(pid, _sig.SIGTERM)
        except ProcessLookupError:
            continue
        except Exception as e:
            failed.append("%d:%s" % (pid, type(e).__name__))
            continue
        time.sleep(0.3)
        if os.path.exists("/proc/%d" % pid):
            try:
                os.kill(pid, _sig.SIGKILL)
            except Exception:
                pass
        killed.append(pid)
    return {"name": "r19_zombie_chrome_cleanup", "field": "서버·NAS", "ok": not failed,
            "summary": "30분↑ 고아 chrome-headless %d건 정리: %s"
                       % (len(killed), ", ".join(str(p) for p in killed[:10])),
            "detail": detail[:10] + (["실패: " + ",".join(failed)] if failed else [])}



def r24_app_health_zero_check(apply=False):
    return _run_zero_script("app_health_zero_check.py", "r24_app_health_zero_check", "앱·품질", apply)



def r29_patch_verify_audit(apply=False):
    import patch_verify_gate as _pvg
    return _pvg.audit_recent_done(apply=apply, hours=24)



def r31_self_heal_error_watch(apply=False, _now=None, _lines=None, _zr_fail=None):
    """261220-911: 최근 1시간 같은 에러 2회 반복 → 0원 P0 자가치유 티켓 발행(해시당 24시간 1건)."""
    import hashlib
    name = "r31_self_heal_error_watch"
    state_p = pathlib.Path("/home/fred9303/.hermes/state/self_heal_errors.json")
    now = float(_now if _now is not None else time.time())
    try:
        st = json.loads(state_p.read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            st = {}
    except Exception:
        st = {}
    hashes = st.get("hashes") if isinstance(st.get("hashes"), dict) else {}

    def _norm(line):
        s = re.sub(r"[0-9a-f]{8,}", "<id>", line)
        s = re.sub(r"\d+", "<n>", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s[:200]

    if _lines is None:
        rc, out = _run(["journalctl", "--user", "--since", "60 min ago", "--no-pager",
                        "-p", "err..emerg", "-n", "300"], timeout=15)
        lines = out.splitlines() if rc == 0 and out else []
    else:
        lines = list(_lines)

    if _zr_fail is None:
        try:
            zr = json.loads(pathlib.Path(STATE).read_text(encoding="utf-8"))
            zfail = ["zero_routines " + str(r.get("name", "")) + " " + str(r.get("summary", ""))[:80]
                     for r in (zr.get("results") or []) if not r.get("ok")]
        except Exception:
            zfail = []
    else:
        zfail = list(_zr_fail)

    counts, samples, norms = {}, {}, {}
    for ln in list(lines) + list(zfail):
        if not ln or not str(ln).strip():
            continue
        n = _norm(str(ln))
        h = hashlib.sha1(n.encode("utf-8")).hexdigest()[:12]
        counts[h] = counts.get(h, 0) + 1
        samples.setdefault(h, str(ln).strip()[:160])
        norms.setdefault(h, n)

    cands = sorted([h for h, c in counts.items() if c >= 2], key=lambda x: -counts[x])

    open_hashes = set()
    try:
        for lane in ("대기", "진행중"):
            base = pathlib.Path(QROOT) / lane
            it = base.glob("*.md") if lane == "대기" else base.glob("*/*.md")
            for tp in it:
                if ".bak" in tp.name or tp.name.startswith("."):
                    continue
                try:
                    head = tp.read_text(encoding="utf-8", errors="ignore")[:3000]
                except OSError:
                    continue
                m = re.search(r"^selfheal_hash:\s*\"?([0-9a-f]{12})", head, re.M)
                if m:
                    open_hashes.add(m.group(1))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

    due, skip_open, skip_24h = [], 0, 0
    for h in cands:
        if h in open_hashes:
            skip_open += 1
            continue
        rec = hashes.get(h) or {}
        try:
            issued = float(rec.get("issued_at") or 0)
        except Exception:
            issued = 0.0
        if issued and (now - issued) < 86400:
            skip_24h += 1
            continue
        due.append(h)

    issued_ids = []
    if apply and due:
        wait_dir = pathlib.Path(QROOT) / "대기"
        if wait_dir.is_dir():
            try:
                from ticket_number import alloc_id
                _alloc = alloc_id
            except Exception:
                _alloc = None
            for h in due:
                try:
                    tid = _alloc(QROOT) if _alloc else ("261220-Z%04d" % int(now % 10000))
                except Exception:
                    tid = "261220-Z%04d" % int(now % 10000)
                iso = datetime.now().astimezone().isoformat(timespec="seconds")
                ttl = "[자가치유] 같은 에러 2회 반복 자동 수리 (%s)" % norms.get(h, h)[:40]
                ttl = ttl.replace('"', "'")
                body = (
                    "---\n"
                    "id: \"%s\"\n"
                    "title: \"%s\"\n"
                    "priority: P0\nprio: 0\nowner: any\nstatus: \"대기\"\n"
                    "ready: true\ntier: light\nstage: 실행\n"
                    "created_at: \"%s\"\n"
                    "selfheal_hash: \"%s\"\n"
                    "---\n\n"
                    "## 감지 내용\n"
                    "- 에러 해시: %s (최근 60분 %d회)\n"
                    "- 표본: `%s`\n"
                    "- 정규화: `%s`\n\n"
                    "## 할 일\n"
                    "- 이 에러의 원인을 확인해 고친다. 고친 뒤 같은 해시가 다시 2회 이상 찍히지 않는지 확인한다.\n"
                ) % (tid, ttl, iso, h, h, counts.get(h, 0), samples.get(h, "")[:160], norms.get(h, "")[:200])
                fp = wait_dir / ("auto_selfheal_%s_%s.md" % (tid, h))
                try:
                    fp.write_text(body, encoding="utf-8")
                    issued_ids.append(tid)
                    hashes[h] = {"issued_at": now, "ticket": tid, "count": counts.get(h, 0)}
                except OSError:
                    pass
            if issued_ids:
                _pump_notify("[자가치유] 에러 2회 반복 %d건 — P0 수리 티켓 발행: %s"
                             % (len(issued_ids), ", ".join(issued_ids)))
        st["hashes"] = hashes
        st["last_apply"] = now
        try:
            state_p.parent.mkdir(parents=True, exist_ok=True)
            tmp = state_p.with_suffix(".json.kr2tmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, state_p)
        except OSError:
            pass

    summary = "후보 %d(반복2+) · 열린티켓제외 %d · 24시간중복 %d · 발행 %d" % (
        len(cands), skip_open, skip_24h, len(issued_ids))
    if not apply:
        summary = "(미리보기) " + summary
    return {"name": name, "field": "고장감시", "ok": True, "summary": summary,
            "detail": [h + " x%d" % counts[h] for h in cands[:5]]}



def r76_db_folder_sync(apply=False):
    """state/queue.db ↔ 백로그_큐 폴더 불일치·빈 바이트 파일 감지·복구(sync 호출)."""
    name = "r76_db_folder_sync"; field = "큐·정합"
    if not _z5_enabled():
        return _z5_skip(name, field)
    import sqlite3
    db = os.path.join(Z5_STATE_DIR, "queue.db")
    try:
        con = sqlite3.connect(db, timeout=10)
        rows = list(con.execute("select filename, folder from tickets where folder in ('대기','보류','진행중','완료','보조')"))
        con.close()
    except Exception as e:
        return {"name": name, "field": field, "ok": False,
                "summary": "queue.db 읽기 실패: %s" % str(e)[:120], "detail": []}
    ondisk = {}
    for root, _dirs, files in os.walk(QROOT):
        for f in files:
            ondisk[f] = os.path.join(root, f)
    missing, empty = [], []
    for fn, folder in rows:
        base = os.path.basename(fn)
        p = ondisk.get(base)
        if not p:
            missing.append(fn[:50])
        else:
            try:
                if os.path.getsize(p) == 0:
                    empty.append(fn[:50])
            except OSError:
                pass
    act = ""
    if apply:
        # 2026-12-22 A담당: queue_board sync 는 queue_state.json(은퇴)만
        # 다시 썼다. 실제 거울 복구는 queue_db 대조로 한다.
        rc, out = _run([PY, SCRIPTS + "/queue_db.py", "check", "--apply"], 90)
        act = " · sync rc=%d" % rc
    return {"name": name, "field": field, "ok": True,
            "summary": "DB %d행 · 파일없음 %d · 빈바이트 %d%s" % (len(rows), len(missing), len(empty), act),
            "detail": (missing + empty)[:8]}



def r37_quota_human_recover(apply=False):
    """gemini_worker_2 quota reached 감지·리셋까지 스킵 + 2시간 지난 human 꼬리표 자동 해제."""
    name = "r37_quota_human_recover"; field = "큐·일꾼"
    if not _z5_enabled():
        return _z5_skip(name, field)
    wdir = "/home/fred9303/.hermes/worker_status"
    now = time.time(); quota = []; stale = []; cleared = []
    try:
        files = [f for f in os.listdir(wdir) if f.endswith(".json")]
    except OSError:
        files = []
    for f in files:
        p = os.path.join(wdir, f)
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        who = f[:-5]
        st = str(d.get("status") or "").lower()
        rst = str(d.get("reset_at") or "")
        upd = str(d.get("updated_at") or "")
        if st in ("quota", "limit_waiting", "near_limit") and rst:
            quota.append("%s(%s)" % (who, rst[:16]))
        if st == "human":
            age_min = None
            try:
                ut = datetime.fromisoformat(upd.replace("Z", "+00:00"))
                if ut.tzinfo is None:
                    ut = ut.astimezone()
                age_min = (now - ut.timestamp()) / 60.0
            except Exception:
                age_min = None
            if age_min is not None and age_min >= 120:
                stale.append("%s(%.0f분)" % (who, age_min))
                if apply:
                    try:
                        open(p + ".bak_z5", "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False))
                        d["status"] = "idle"
                        d["updated_at"] = datetime.now().isoformat(timespec="seconds")
                        d["z5_cleared_from"] = "human"
                        tmp = p + ".z5tmp"
                        open(tmp, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False))
                        os.replace(tmp, p)
                        cleared.append(who)
                    except OSError as e:
                        cleared.append("FAIL %s:%s" % (who, e))
    return {"name": name, "field": field, "ok": True,
            "summary": "한도대기 %d · human 2시간↑ %d%s" % (len(quota), len(stale), (" · 해제 %d" % len(cleared)) if apply else " (미리보기)"),
            "detail": (quota + stale)[:8]}



def r39_dialog_watch(apply=False):
    """공유/대화록/ 깨진 파일명 archive/ 이동 + 미등록 에이전트 감지."""
    name = "r39_dialog_watch"; field = "문서"
    if not _z5_enabled():
        return _z5_skip(name, field)
    badch = set(",()[]· ")
    try:
        names = os.listdir(Z5_DIALOG_DIR)
    except OSError as e:
        return {"name": name, "field": field, "ok": False,
                "summary": "대화록 폴더 접근 실패: %s" % str(e)[:100], "detail": []}
    try:
        known = set(json.load(open(os.path.join(Z5_STATE_DIR, "agent_state.json"), encoding="utf-8")).get("agents", {}).keys())
    except Exception:
        known = set()
    broken = []; unreg = set()
    for n in names:
        if not n.endswith(".md") or n.startswith("archive"):
            continue
        if any(c in n for c in badch):
            broken.append(n)
            continue
        who = n.split("_")[0]
        if known and who not in known and not who[:4].isdigit():
            unreg.add(who)
    moved = []
    if apply and broken:
        adir = os.path.join(Z5_DIALOG_DIR, "archive")
        try:
            os.makedirs(adir, exist_ok=True)
        except OSError:
            pass
        for n in broken:
            src = os.path.join(Z5_DIALOG_DIR, n); dst = os.path.join(adir, n)
            try:
                if not os.path.exists(dst):
                    os.replace(src, dst)
                    moved.append(n[:40])
            except OSError as e:
                moved.append("FAIL %s:%s" % (n[:20], e))
    return {"name": name, "field": field, "ok": True,
            "summary": "깨진 파일명 %d · 미등록 에이전트 %d%s" % (len(broken), len(unreg), (" · archive %d" % len(moved)) if apply else " (미리보기)"),
            "detail": (broken[:6] + sorted(unreg)[:4])}



DR_DBS = [
    "/home/fred9303/.hermes/services/runtime/dashboard/shift_dia.db",
    "/home/fred9303/.hermes/services/runtime/dashboard/music_search.db",
    "/home/fred9303/.hermes/services/runtime/dashboard/life_items.db",
    "/home/fred9303/.hermes/services/runtime/dashboard/content.db",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/queue.db",
]
DR_DRILL_STATE = pathlib.Path.home() / ".hermes/state/dr_restore_drill.json"


def run_dr_restore_drill() -> dict:
    """SQLite 5종을 /tmp/dr_test/에 온라인 백업 API로 복제해 무결성·행 수를 검증한다 (DR_DRILL_V1=0 즉시 OFF)."""
    if os.getenv("DR_DRILL_V1", "1") == "0":
        return {"skipped": True}
    import sqlite3
    import tempfile
    dr_root = pathlib.Path("/tmp/dr_test")
    dr_root.mkdir(parents=True, exist_ok=True)
    out = {}
    try:
        with tempfile.TemporaryDirectory(dir=str(dr_root), prefix="run_") as td:
            for raw in DR_DBS:
                src_p = pathlib.Path(raw)
                if not src_p.exists():
                    out[src_p.name] = {"ok": False, "err": "MISSING"}
                    continue
                dst_p = pathlib.Path(td) / src_p.name
                try:
                    with sqlite3.connect(f"file:{src_p.resolve()}?mode=ro", uri=True, timeout=5.0) as src, \
                         sqlite3.connect(str(dst_p), timeout=15) as dst:
                        src.backup(dst)
                        chk = dst.execute("PRAGMA integrity_check;").fetchone()[0]
                        tbls = [
                            r[0] for r in dst.execute(
                                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                            )
                        ]
                        rows = sum(dst.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tbls)
                    out[src_p.name] = {
                        "ok": (chk == "ok" and len(tbls) > 0),
                        "integrity": chk,
                        "tables": len(tbls),
                        "rows": rows,
                        "empty": (rows == 0),
                    }
                except Exception as e:
                    out[src_p.name] = {"ok": False, "err": f"{type(e).__name__}: {str(e)[:120]}"}
    finally:
        try:
            dr_root.rmdir()
        except OSError:
            pass
    return out


def r36_backup_rehearsal(apply=False):
    """261221-LIFE21 + 261222-DR-01: 월 1회(1일 또는 --rehearsal-now) 격리 복원 리허설 + SQLite 5종 DR 드릴."""
    name = "r36_backup_rehearsal"
    if not _l21_flag("REHEARSAL_CHECK"):
        return {"name": name, "field": "서버·NAS", "ok": True, "summary": "OFF", "detail": []}
    force = "--rehearsal-now" in sys.argv
    if not force and date.today().day != 1:
        return {"name": name, "field": "서버·NAS", "ok": True, "summary": "월간 대기(1일 실행)", "detail": []}
    try:
        dbp = os.path.join(QROOT, "queue.db")
        res = run_backup_rehearsal(dbp, QROOT, "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
        issues = list(res.get("issues", []))
        ok_all = res.get("status") != "FAIL"
        ym = date.today().strftime("%Y-%m")
        already_ran = False
        if not force and DR_DRILL_STATE.is_file():
            try:
                already_ran = json.loads(DR_DRILL_STATE.read_text(encoding="utf-8")).get("ym") == ym
            except Exception:
                already_ran = False
        dr_tag = "DR:생략(이번달완료)"
        if force or not already_ran:
            dr = run_dr_restore_drill()
            if dr.get("skipped"):
                dr_tag = "DR:OFF"
            else:
                bad_dr = [f"{k}:{v.get('err') or v.get('integrity')}" for k, v in dr.items() if not v.get("ok")]
                if bad_dr:
                    ok_all = False
                    issues.extend(bad_dr)
                dr_tag = f"DR:{sum(1 for v in dr.values() if v.get('ok'))}/{len(dr)}"
                if apply or force:
                    try:
                        DR_DRILL_STATE.parent.mkdir(parents=True, exist_ok=True)
                        tmp = DR_DRILL_STATE.with_suffix(".tmp")
                        tmp.write_text(json.dumps({"ym": ym, "ts": int(time.time()), "ok": not bad_dr, "results": dr},
                                                  ensure_ascii=False, indent=1), encoding="utf-8")
                        os.replace(tmp, DR_DRILL_STATE)
                    except OSError:
                        pass
        return {"name": name, "field": "서버·NAS", "ok": ok_all,
                "summary": "복원 리허설 %s · %s%s" % (res.get("status"), dr_tag,
                    (" — " + "; ".join(issues[:3])) if issues else ""), "detail": issues}
    except Exception as e:
        return {"name": name, "field": "서버·NAS", "ok": False, "summary": "ERR %s" % str(e)[:100], "detail": []}



def r40_orphan_guard(apply=False):
    # 261221 단순화 담당A(muse_4): 시험/고아 페이지 루트 재유입 + 접속 카운터 상태 검수
    return _run_zero_script("orphan_page_guard.py", "r40_orphan_guard", "앱·단순화", apply)



def r48_bridge_health_probe(apply=False):
    """0토큰: 로컬 대시보드(:8082)·엔비디아 프록시(:18081) 지연시간 프로브 (BRIDGE_PROBE_V1=0 즉시 OFF)."""
    if os.getenv("BRIDGE_PROBE_V1", "1") != "1":
        return {"name": "r48_bridge_health_probe", "field": "인프라", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, time, urllib.request
    targets = {"dashboard_8082": "http://127.0.0.1:8082/", "llm_proxy_18081": "http://127.0.0.1:18081/health"}
    res = {}
    bad = []
    for k, url in targets.items():
        t0 = time.time()
        try:
            with urllib.request.urlopen(url, timeout=2.5) as resp:
                ms = int((time.time() - t0) * 1000)
                res[k] = {"code": resp.status, "ms": ms}
                if ms > 2000:
                    bad.append(f"{k}={ms}ms")
        except Exception as e:
            ms = int((time.time() - t0) * 1000)
            res[k] = {"err": type(e).__name__, "ms": ms}
            # 18081 /health may return 404 HTTPError which still proves alive
            if getattr(e, "code", None) is None:
                bad.append(f"{k}:{type(e).__name__}")
    st_path = os.path.expanduser("~/.hermes/state/bridge_health.json")
    try:
        os.makedirs(os.path.dirname(st_path), exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "targets": res}, f, ensure_ascii=False, indent=1)
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    summary = " · ".join(f"{k}={v.get('ms')}ms" for k, v in res.items())
    return {"name": "r48_bridge_health_probe", "field": "인프라", "ok": len(bad) == 0,
            "summary": summary, "detail": bad}



def r51_root_ro_and_disk_guard(apply=False):
    """0토큰: 루트 NVMe rw 잠김 재발·디스크 85%·스왑 고갈 조기 경보 (ROOT_RO_GUARD=0 즉시 OFF)."""
    if os.getenv("ROOT_RO_GUARD", "1") != "1":
        return {"name": "r51_root_ro_and_disk_guard", "field": "인프라", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, shutil, time
    ro_flag = False
    try:
        for line in open("/proc/mounts", encoding="utf-8", errors="ignore"):
            parts = line.split()
            if len(parts) >= 4 and parts[1] == "/":
                opts = parts[3].split(",")
                if "ro" in opts:
                    ro_flag = True
                break
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    du = shutil.disk_usage("/")
    pct = round(du.used * 100.0 / du.total, 1)
    bad = []
    if ro_flag:
        bad.append("ROOT_RO")
    if pct >= 85.0:
        bad.append(f"DISK={pct}%")
    st_path = os.path.expanduser("~/.hermes/state/root_guard.json")
    try:
        os.makedirs(os.path.dirname(st_path), exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "root_ro": ro_flag, "disk_pct": pct}, f, ensure_ascii=False, indent=1)
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"name": "r51_root_ro_and_disk_guard", "field": "인프라", "ok": len(bad) == 0,
            "summary": f"root={'RO!' if ro_flag else 'rw'} · disk={pct}%", "detail": bad}



def r53_failed_timer_watch(apply=False):
    """0토큰: 실패 유닛 및 활성 타이머 수(목표<=25) 추적 (TIMER_COUNT_WATCH=0 즉시 OFF)."""
    if os.getenv("TIMER_COUNT_WATCH", "1") != "1":
        return {"name": "r53_failed_timer_watch", "field": "인프라", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, subprocess, time
    failed = subprocess.getoutput("systemctl --user --failed --no-legend --plain").strip()
    failed_list = [l.split()[0] for l in failed.splitlines() if l.strip()]
    timers_raw = subprocess.getoutput("systemctl --user list-timers --all --no-legend --plain").strip()
    timer_cnt = len([l for l in timers_raw.splitlines() if l.strip()])
    st_path = os.path.expanduser("~/.hermes/state/timer_count.json")
    try:
        os.makedirs(os.path.dirname(st_path), exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "failed": failed_list, "timer_count": timer_cnt, "target_max": 25}, f, ensure_ascii=False, indent=1)
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    rcpt_ok = rcpt_warn = rcpt_crash = 0
    unit_4_issues = []
    if os.getenv("R53_RECEIPT_V1", "1") != "0":
        import glob, re
        from pathlib import Path
        for rf in glob.glob(os.path.expanduser("~/.hermes/state/receipts/*.json")):
            try:
                rd = json.load(open(rf, encoding="utf-8"))
                st = rd.get("status", "crash")
                if st == "ok": rcpt_ok += 1
                elif st == "warn": rcpt_warn += 1
                else: rcpt_crash += 1
            except Exception:
                rcpt_crash += 1
        udir = Path(os.path.expanduser("~/.config/systemd/user"))
        for svc in sorted(udir.glob("*.service")):
            txt = svc.read_text(encoding="utf-8", errors="ignore")
            drop = udir / f"{svc.name}.d"
            dtxt = "\n".join(x.read_text(encoding="utf-8", errors="ignore") for x in drop.glob("*.conf")) if drop.exists() else ""
            merged = txt + "\n" + dtxt
            if "SuccessExitStatus=2" not in merged:
                unit_4_issues.append(f"{svc.name}:no_exit2")
    return {"name": "r53_failed_timer_watch", "field": "인프라", "ok": len(failed_list) == 0 and rcpt_crash == 0,
            "summary": f"실패={len(failed_list)} · 타이머={timer_cnt}/25 · 영수증(ok={rcpt_ok}/warn={rcpt_warn}/crash={rcpt_crash}) · 4요소미적용={len(unit_4_issues)}",
            "detail": (failed_list[:4] + unit_4_issues[:4])}



def r60_timer_hub_dispatch(apply=False):
    """#20 타이머 27개 흡수 허브 시간대별 자동 배정(새 타이머 0개, TIMER_HUB_27_V1=0 롤백)."""
    name = "r60_timer_hub_dispatch"
    if os.getenv("TIMER_HUB_27_V1", "1") == "0":
        return {"name": name, "field": "인프라", "ok": True, "summary": "OFF(ENV)", "detail": []}
    now = datetime.now()
    hm = now.hour * 100 + now.minute
    wd = now.weekday()  # 0=Mon, 6=Sun
    day = now.strftime("%Y%m%d")
    week = now.strftime("%Y%W")
    rcpt_dir = pathlib.Path.home() / ".hermes/state/receipts"
    rcpt_dir.mkdir(parents=True, exist_ok=True)
    plan = [
        ("daily_backup", 200 <= hm <= 330, day),
        ("index", 330 <= hm <= 500, day),
        ("weekly_backup", wd == 6 and 300 <= hm <= 430, week),
        ("invest_daily", 715 <= hm <= 830, day),
        ("watch", 645 <= hm <= 800, day),
        ("invest_intraday", 830 <= hm <= 1550, f"{day}_{now.hour}"),
        ("qa_score", 2255 <= hm <= 2350, day),
    ]
    due = []
    fired = []
    for grp, win, stamp_key in plan:
        if not win:
            continue
        stamp = rcpt_dir / f"hub_stamp_{grp}.txt"
        prev = stamp.read_text(encoding="utf-8").strip() if stamp.exists() else ""
        if prev == stamp_key:
            continue
        due.append(grp)
        if apply:
            stamp.write_text(stamp_key, encoding="utf-8")
            hub = pathlib.Path.home() / ".hermes/scripts/timer_hub_27.py"
            try:
                err_log = rcpt_dir / "hub_dispatch_err.log"
                with open(err_log, "a", encoding="utf-8") as ef:
                    ef.write(f"[{now.isoformat(timespec="seconds")}] r60 launch {grp}\n")
                unit_name = f"hermes-hub27-{grp.replace("_","-")}-{now.strftime("%H%M")}"
                r_launch = subprocess.run(
                    ["systemd-run", "--user", "--collect", "--quiet", f"--unit={unit_name}",
                     "python3", str(hub), f"--group={grp}"],
                    capture_output=True, text=True, timeout=15,
                )
                if r_launch.returncode != 0:
                    with open(err_log, "a", encoding="utf-8") as ef:
                        ef.write(f"  r60 err rc={r_launch.returncode} {r_launch.stderr.strip()[:200]}\n")
                fired.append(grp)
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {
        "name": name, "field": "인프라", "ok": True,
        "summary": f"시간대 대기 {len(due)}그룹" + (f" · 기동 {fired}" if fired else " (현재 구간 대기 없음)"),
        "detail": due,
    }



def r61_timer_hub_37_dispatch(apply=False):
    """#20 2차 타이머 37개 흡수 허브(62->25) 시간대 자동 실행(TIMER_HUB_37_V1=0 롤백)."""
    name = "r61_timer_hub_37_dispatch"
    if os.getenv("TIMER_HUB_37_V1", "1") == "0":
        return {"name": name, "field": "인프라", "ok": True, "summary": "OFF(ENV)", "detail": []}
    now = datetime.now()
    hm = now.hour * 100 + now.minute
    day = now.strftime("%Y%m%d")
    slot15 = f"{day}_{now.hour}_{now.minute // 15}"
    slot_h = f"{day}_{now.hour}"
    rcpt_dir = pathlib.Path.home() / ".hermes/state/receipts"
    rcpt_dir.mkdir(parents=True, exist_ok=True)
    plan = [
        ("p15m_queue", True, slot15),
        ("p15m_apps", True, slot15),
        ("hourly", True, slot_h),
        ("daily_night", 200 <= hm <= 545, day),
        ("daily_day_week", 855 <= hm <= 1830, day),
    ]
    fired = []
    for grp, win, stamp_key in plan:
        if not win:
            continue
        stamp = rcpt_dir / f"hub37_stamp_{grp}.txt"
        prev = stamp.read_text(encoding="utf-8").strip() if stamp.exists() else ""
        if prev == stamp_key:
            continue
        if apply:
            stamp.write_text(stamp_key, encoding="utf-8")
            hub = pathlib.Path.home() / ".hermes/scripts/timer_hub_37.py"
            try:
                err_log = rcpt_dir / "hub_dispatch_err.log"
                with open(err_log, "a", encoding="utf-8") as ef:
                    ef.write(f"[{now.isoformat(timespec="seconds")}] r61 launch {grp}\n")
                unit_name = f"hermes-hub37-{grp.replace("_","-")}-{now.strftime("%H%M")}"
                r_launch = subprocess.run(
                    ["systemd-run", "--user", "--collect", "--quiet", f"--unit={unit_name}",
                     "python3", str(hub), f"--group={grp}"],
                    capture_output=True, text=True, timeout=15,
                )
                if r_launch.returncode != 0:
                    with open(err_log, "a", encoding="utf-8") as ef:
                        ef.write(f"  r61 err rc={r_launch.returncode} {r_launch.stderr.strip()[:200]}\n")
                fired.append(grp)
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {
        "name": name, "field": "인프라", "ok": True,
        "summary": f"기동 {fired}" if fired else "현재 슬롯 완료 대기",
        "detail": fired,
    }



def r62_compound_wiring_audit(apply=False):
    """복리구조 전 구간·마이그레이션 역참조·크론 자동 자가점검(COMPOUND_AUDIT_V1=0 롤백, 0토큰)."""
    name = "r62_compound_wiring_audit"
    # [PRIV_IMPORT_AUDIT_V1] zr_modules 내 zr_core _헬퍼 미임포트(NameError) 영구 감시
    import ast as _ast
    _md = pathlib.Path.home() / ".hermes/scripts/zr_modules"
    _ct = _ast.parse((_md / "zr_core.py").read_text(encoding="utf-8", errors="ignore"))
    _cp = {n.name for n in _ct.body if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)) and n.name.startswith("_")}
    _miss_map = {}
    for _mn in ("zr_infra.py", "zr_queue.py", "zr_apps.py", "zr_hygiene.py"):
        _t = _ast.parse((_md / _mn).read_text(encoding="utf-8", errors="ignore"))
        _ld = {n.name for n in _ast.walk(_t) if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef))}
        for _n in _ast.walk(_t):
            if isinstance(_n, _ast.ImportFrom):
                _ld |= {a.asname or a.name for a in _n.names}
            elif isinstance(_n, _ast.Name) and isinstance(_n.ctx, _ast.Store):
                _ld.add(_n.id)
        _un = {_n.id for _n in _ast.walk(_t) if isinstance(_n, _ast.Name) and isinstance(_n.ctx, _ast.Load)}
        _mm = sorted((_un & _cp) - _ld)
        if _mm:
            _miss_map[_mn] = _mm[:4]
    if _miss_map:
        return {"name": "r62_compound_wiring_audit", "field": "복리감사", "ok": False, "summary": f"미임포트헬퍼:{_miss_map}", "detail": []}
    # [RXX_DUP_CHECK] zero_routines rXX 번호 충돌 자동 감시
    _zr_p = pathlib.Path.home() / ".hermes/scripts/zero_routines.py"
    _rn = {}
    for _fn in sorted(set(re.findall(r"r\d+_[a-z0-9_]+", _zr_p.read_text(encoding="utf-8", errors="ignore")))):
        _k = _fn.split("_", 1)[0]
        _rn.setdefault(_k, []).append(_fn)
    _dups = {k: v for k, v in _rn.items() if len(v) > 1}
    if _dups:
        return {"name": "r62_compound_wiring_audit", "field": "복리감사", "ok": False, "summary": f"rXX번호충돌:{_dups}", "detail": []}

    if os.getenv("COMPOUND_AUDIT_V1", "1") == "0":
        return {"name": name, "field": "복리연결", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, re as _re, time as _t
    hh = pathlib.Path.home() / ".hermes"
    issues = []
    # 1. Core timer budget check (target 25, warn > 28)
    lt = subprocess.run(["systemctl", "--user", "list-timers", "--all", "--no-pager", "--no-legend"], capture_output=True, text=True, timeout=60)
    t_cnt = sum(1 for l in lt.stdout.splitlines() if ".timer" in l)
    if t_cnt > 28:
        issues.append(f"timers_creep={t_cnt}/25")
    # 2. Open circuit breakers
    cb_dir = hh / "state/hub_cb"
    cb_open = 0
    if cb_dir.exists():
        for p in cb_dir.glob("*.json"):
            try:
                if json.loads(p.read_text(encoding="utf-8")).get("open_until", 0) > _t.time():
                    cb_open += 1
                    issues.append(f"cb_open={p.stem}")
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
    # 3. Verify required wiring artifacts
    # FUTURE_BLINDSPOT_V1 (롤백: FUTURE_BLINDSPOT_V1=0)
    if os.environ.get('FUTURE_BLINDSPOT_V1', '1') != '0':
        import time as _ft
        _dsh = pathlib.Path.home() / '.hermes/services/runtime/dashboard'
        for _fn, _mk, _lb in (('invest.html', 'PLAIN_4PILLAR_CARD_V1', 'ui_lost_invest'), ('study.html', 'STUDY_SVG64_GALLERY_V1', 'ui_lost_study')):
            _fp = _dsh / _fn
            if _fp.exists() and _mk not in _fp.read_text(encoding='utf-8', errors='ignore'):
                issues.append(_lb)
        _brt = pathlib.Path.home() / '.hermes/data/backup_restore_tests.json'
        if not _brt.exists() or (_ft.time() - _brt.stat().st_mtime) > 35 * 86400:
            issues.append('backup_restore_stale>35d')
        _arc = pathlib.Path.home() / '.hermes/archive'
        if _arc.exists():
            _asz = sum(_p.stat().st_size for _p in _arc.rglob('*') if _p.is_file())
            if _asz > 20 * 1024**3:
                issues.append(f'archive_bloat={_asz//(1024**3)}G>20G')
    # SCRIPTS_FREEZE_V1 (롤백: SCRIPTS_FREEZE_V1=0)
    if os.environ.get('SCRIPTS_FREEZE_V1', '1') != '0':
        _sc_cnt = sum(1 for _p in (pathlib.Path.home() / '.hermes/scripts').glob('*.py') if _p.is_file())
        if _sc_cnt > 850:
            issues.append(f'scripts_bloat={_sc_cnt}>850')
    required = [
        hh / "scripts/qb_modules/qb_close.py",
        hh / "scripts/qb_modules/qb_add.py",
        hh / "scripts/qb_modules/qb_claim.py",
        hh / "shared/lib/slim_gates.py",
        hh / "shared/lib/priority_score.py",
        hh / "state/receipts/knowledge_graph_261222.json",
        hh / "shared/구조정본_지식그래프_261222.md",
    ]
    missing = [p.name for p in required if not p.exists()]
    if missing:
        issues.append(f"missing={missing}")
    # 4. Reverse-ref & old queue path guard (live python files)
    archived = set()
    for ad in (hh / "archive/scripts_oneoff_2026-12", hh / "archive/scripts_idle14d_2026-12-22"):
        if ad.exists():
            archived.update(p.name for p in ad.glob("*.py"))
    live_files = (
        list((hh / "scripts").glob("*.py"))
        + list((hh / "shared/lib").glob("*.py"))
        + list((hh / "scripts/zr_modules").glob("*.py"))
        + list((hh / "scripts/qb_modules").glob("*.py"))
    )
    old_q_hits, arch_hits = [], []
    old_q_tok = "shared/" + "백로그_큐"
    for lp in live_files:
        try:
            txt = lp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if old_q_tok in txt:
            old_q_hits.append(lp.name)
        for fn in archived:
            if fn in txt and lp.name != fn and f'exists("{fn}"' not in txt:
                arch_hits.append(f"{lp.name}->{fn}")
    if old_q_hits:
        issues.append(f"old_queue_ref={old_q_hits[:3]}")
    if arch_hits:
        issues.append(f"archived_ref={arch_hits[:3]}")
    # 5. Crontab audit (count + broken paths + archived refs)
    cr_raw = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=60).stdout
    cr_lines = [l.strip() for l in cr_raw.splitlines() if l.strip() and not l.strip().startswith("#")]
    cr_broken, cr_arch = [], []
    for cl in cr_lines:
        for cp in _re.findall(r"(/home/fred9303/[^\s'\";>&|]+(?:\.py|\.sh))", cl):
            if not pathlib.Path(cp).exists():
                cr_broken.append(pathlib.Path(cp).name)
        for tok in _re.findall(r"[A-Za-z0-9_]+\.py\b", cl):
            if tok in archived:
                cr_arch.append(tok)
    if cr_broken:
        issues.append(f"cron_broken={cr_broken[:3]}")
    if cr_arch:
        issues.append(f"cron_arch_ref={cr_arch[:3]}")
    rcpts = len(list((hh / "state/receipts").glob("hub*.json")))
    # AUDIT_SILENT_EXCEPT_V1: AST silent `except: pass` & `import *` telemetry
    _se_n, _si_n = 0, 0
    if os.getenv("AUDIT_SILENT_EXCEPT_V1", "1") != "0":
        import ast as _ast2
        _targets = list((hh / "scripts/zr_modules").glob("*.py")) + list((hh / "scripts/qb_modules").glob("*.py")) + [hh / "libs/core/news_consumer_v2.py"]
        for _fp in _targets:
            if not _fp.exists(): continue
            try:
                _tr = _ast2.parse(_fp.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            for _nd in _ast2.walk(_tr):
                if isinstance(_nd, _ast2.ExceptHandler) and len(_nd.body) == 1 and isinstance(_nd.body[0], _ast2.Pass):
                    _se_n += 1
                elif isinstance(_nd, _ast2.ImportFrom) and any(_a.name == "*" for _a in _nd.names):
                    _si_n += 1
    return {
        "name": name,
        "field": "복리연결",
        "ok": len(issues) == 0,
        "summary": f"전수 정상 (exceptPass {_se_n} · star {_si_n} · 타이머 {t_cnt} · 크론 {len(cr_lines)} · 영수증 {rcpts} · 역참조 0 · 깨진크론 0)" if not issues else f"점검필요: {', '.join(issues)}",
        "detail": issues,
    }


def _load_json_dict(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_json_atomic(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def run_5_contracts(apply=False):
    """5대 합성 계약 프로브(Silent Failure 차단, CONTRACT_PROBE_V1=0 시 즉시 OFF)."""
    if os.getenv("CONTRACT_PROBE_V1", "1") == "0":
        return {"ok": True, "off": True, "fails": [], "checks": {},
                "line": "CONTRACTS_5 OFF(CONTRACT_PROBE_V1=0)"}
    import time as _t
    hh = pathlib.Path("/home/fred9303/.hermes")
    qroot = pathlib.Path(QROOT)
    nas_shared = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    summary_p = nas_shared / "상태요약_1장.json"
    inbox_p = nas_shared / "총괄_함"
    att_p = nas_shared / "출석_결과_최신.json"
    shift_p = pathlib.Path(DASH) / "data/shift_morning.json"
    state_p = hh / "state/contract_probe_5.json"

    st = _load_json_dict(state_p)
    fails, checks = [], {}
    now_ts = _t.time()

    # C1: 상태요약 vs 실제 폴더 드리프트 <= 2건
    if not summary_p.is_file():
        fails.append("C1_SUMMARY_MISSING")
        checks["C1"] = "FAIL(MISSING)"
    else:
        sdata = _load_json_dict(summary_p)
        qc = sdata.get("queue_counts") if isinstance(sdata.get("queue_counts"), dict) else None
        if not qc:
            fails.append("C1_SUMMARY_BAD_JSON")
            checks["C1"] = "FAIL(JSON)"
        else:
            actual = {
                "대기": qdb_query.count_status("대기", qroot) if (qroot / "대기").is_dir() else -1,
                "진행중": len(list((qroot / "진행중").rglob("*.md"))) if (qroot / "진행중").is_dir() else -1,
                "보류": len(list((qroot / "보류").rglob("*.md"))) if (qroot / "보류").is_dir() else -1,
                "제안함": len(list((qroot / "제안함").glob("*.md"))) if (qroot / "제안함").is_dir() else -1,
            }
            drifts = [f"{k}:{qc.get(k, 0)}!={actual[k]}" for k in actual
                      if actual[k] < 0 or abs(int(qc.get(k) or 0) - actual[k]) > 2]
            if drifts:
                if os.getenv("ZERO_FP_GUARD_V1", "1") == "0":
                    fails.append(f"C1_DRIFT({','.join(drifts)})")
                    checks["C1"] = f"FAIL({len(drifts)})"
                else:
                    _sum_age = max(0.0, now_ts - summary_p.stat().st_mtime)
                    _max_diff = max(
                        (abs(int(qc.get(k) or 0) - actual[k]) if actual[k] >= 0 else 999)
                        for k in actual
                    )
                    if _sum_age <= 180 and _max_diff <= 3:
                        checks["C1"] = f"WARN_LAG({int(_sum_age)}s)"
                    else:
                        _c1_st = int(st.get("c1_streak") or 0) + 1
                        st["c1_streak"] = _c1_st
                        if _c1_st >= 2:
                            fails.append(f"C1_DRIFT({','.join(drifts)})")
                            checks["C1"] = f"FAIL({len(drifts)},s={_c1_st})"
                        else:
                            checks["C1"] = f"WARN(1/2,{len(drifts)})"
            else:
                st["c1_streak"] = 0
                checks["C1"] = "OK"

    # C2: 총괄_함/ 루트 문서 <= 20건
    if not inbox_p.is_dir():
        fails.append("C2_INBOX_MISSING")
        checks["C2"] = "FAIL(MISSING)"
    else:
        in_cnt = sum(1 for p in inbox_p.iterdir() if p.is_file() and not p.name.startswith("."))
        if in_cnt > 20:
            fails.append(f"C2_INBOX_PILEUP={in_cnt}>20")
            checks["C2"] = f"FAIL({in_cnt}>20)"
        else:
            checks["C2"] = f"OK({in_cnt})"

    # C3: 출석_결과_최신.json needs_login / Just a moment 감지 시 24h 쿨다운 + 1줄 알림
    if not att_p.is_file():
        fails.append("C3_ATT_MISSING")
        checks["C3"] = "FAIL(MISSING)"
    else:
        adata = _load_json_dict(att_p)
        _ck_p = hh / "secrets/naver_cookies.json"
        _live_naver_ok = _ck_p.is_file() and _ck_p.stat().st_size > 100
        cf_blocked, naver_desync, external_auth_needed = [], [], []
        bad_sites = []
        for item in (adata.get("results") or []):
            if not isinstance(item, dict):
                continue
            s_name = str(item.get("site") or "?")
            _title = str(item.get("title") or "")
            _err = str(item.get("error") or "")
            if "Just a moment" in _title or "Just a moment" in _err or "cloudflare" in _err.lower():
                if s_name not in cf_blocked: cf_blocked.append(s_name)
                if s_name not in bad_sites: bad_sites.append(s_name)
            elif item.get("state") == "needs_login":
                if "네이버" in s_name and _live_naver_ok:
                    if s_name not in naver_desync: naver_desync.append(s_name)
                else:
                    if s_name not in external_auth_needed: external_auth_needed.append(s_name)
                if s_name not in bad_sites: bad_sites.append(s_name)
        for s_name in (adata.get("needs_login") or []):
            sn = str(s_name)
            if sn not in bad_sites:
                bad_sites.append(sn)
                if "네이버" in sn and _live_naver_ok:
                    if sn not in naver_desync: naver_desync.append(sn)
                else:
                    if sn not in external_auth_needed: external_auth_needed.append(sn)
        if not adata:
            atxt = att_p.read_text(encoding="utf-8", errors="ignore")
            if "needs_login" in atxt or "Just a moment" in atxt:
                bad_sites.append("raw")
                external_auth_needed.append("raw")
        if bad_sites:
            _btag = f"cf={len(cf_blocked)},desync={len(naver_desync)},ext={len(external_auth_needed)}"
            if os.getenv("ZERO_FP_GUARD_V1", "1") == "0":
                fails.append(f"C3_ATT_DEAD({len(bad_sites)}:{','.join(bad_sites[:3])})")
            else:
                fails.append(f"C3_ATT({_btag})")
            last_c3 = float(st.get("c3_last_notify_ts") or 0)
            notified = "cool"
            if apply and (now_ts - last_c3 >= 86400):
                cmd = _notify_cmd()
                msg = f"[출석경보] CF차단 {len(cf_blocked)} · 네이버프로필분리 {len(naver_desync)} · 타사이트인증 {len(external_auth_needed)}"
                _run([cmd, "[출석경보]", msg], timeout=10)
                if _is_real_notify(cmd):
                    st["c3_last_notify_ts"] = now_ts
                    notified = "notified"
                else:
                    notified = "dry_notify"
            checks["C3"] = f"FAIL({_btag},{notified})" if os.getenv("ZERO_FP_GUARD_V1", "1") != "0" else f"FAIL({len(bad_sites)},{notified})"
        else:
            checks["C3"] = "OK"

    # C4: shift_morning.json 내 pat_offset: 119 정합 확인
    if not shift_p.is_file():
        fails.append("C4_SHIFT_MISSING")
        checks["C4"] = "FAIL(MISSING)"
    else:
        shdata = _load_json_dict(shift_p)
        if not shdata or "offices" not in shdata:
            fails.append("C4_SHIFT_BAD_JSON")
            checks["C4"] = "FAIL(JSON)"
        elif "pat_offset" in shdata and shdata.get("pat_offset") != 119:
            fails.append(f"C4_SHIFT_PAT_OFFSET={shdata.get('pat_offset')}!=119")
            checks["C4"] = f"FAIL({shdata.get('pat_offset')})"
        else:
            checks["C4"] = "OK"

    # C5: 로컬 브리지 생존 3초 타임아웃 확인 (실패 시 Outbox 경보 연동)
    c5_errs = []
    for label, url in (("8082", "http://127.0.0.1:8082/music.html"),
                       ("18081", "http://127.0.0.1:18081/health")):
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                if resp.status >= 500:
                    c5_errs.append(f"{label}={resp.status}")
        except Exception as e:
            code = getattr(e, "code", None)
            if code is None or code >= 500:
                c5_errs.append(f"{label}:{type(e).__name__}")
    if c5_errs:
        fails.append(f"C5_BRIDGE_ERR({','.join(c5_errs)})")
        checks["C5"] = f"FAIL({','.join(c5_errs)})"
    else:
        checks["C5"] = "OK"

    line = "CONTRACTS_5 " + " | ".join(f"{k}={checks.get(k, '?')}" for k in ("C1", "C2", "C3", "C4", "C5"))
    if apply:
        st["last_probe_ts"] = now_ts
        st["fails"] = fails
        st["checks"] = checks
        st["line"] = line
        _save_json_atomic(state_p, st)
    return {"ok": len(fails) == 0, "off": False, "fails": fails, "checks": checks, "line": line}


def r63_business_contracts_and_outbox(apply=False):
    """5대 비즈니스 계약 프로브 + Outbound Drive Heartbeat 아웃박스 (CONTRACT_PROBE_V1=0 / OUTBOX_PUSH_V1=0)."""
    name = "r63_business_contracts_and_outbox"
    import hashlib, json, time as _t
    hh = pathlib.Path("/home/fred9303/.hermes")
    fails = []
    _su_cnt = 0
    _w4_on = os.getenv("SKILL_WIRE4_V1", "1") != "0"
    # 1. Queue live counts
    q = pathlib.Path(QROOT)
    wait_n = qdb_query.count_status("대기", q) if (q / "대기").exists() else -1
    hold_n = len(list((q / "보류").rglob("*.md"))) if (q / "보류").exists() else -1
    load1 = round(os.getloadavg()[0], 2)

    # 2. 5대 합성 계약 프로브 (apply=True 시 매시간 1회 실행, dry-run 시 즉시 실측)
    _c_line = "CONTRACTS_5 OFF"
    if os.getenv("CONTRACT_PROBE_V1", "1") != "0":
        _cp_st_p = hh / "state/contract_probe_5.json"
        _cp_st = _load_json_dict(_cp_st_p)
        _now_ts = _t.time()
        if apply and (_now_ts - float(_cp_st.get("last_probe_ts") or 0) < 3600) and isinstance(_cp_st.get("fails"), list):
            fails.extend(_cp_st.get("fails") or [])
            _c_line = _cp_st.get("line") or "CONTRACTS_5 cached"
        else:
            _cp = run_5_contracts(apply=apply)
            fails.extend(_cp.get("fails") or [])
            _c_line = _cp.get("line") or "CONTRACTS_5"

    # 3. C6 SKILL_WIRE4_V1: 4종 공용 스킬 SKILL.md 존재·파싱 및 skill_usage_count 집계
    if os.getenv("CONTRACT_PROBE_V1", "1") != "0" and _w4_on:
        _sroot = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬")
        _w4 = ("secret-guard", "zero-dedup-ingest", "domain-firewall", "safe-atomic-write")
        _w4_bad = []
        for _sn in _w4:
            _sp = _sroot / _sn / "SKILL.md"
            try:
                _st = _sp.read_text(encoding="utf-8") if _sp.exists() else ""
                if not (_st.startswith("---") and f"name: {_sn}" in _st):
                    _w4_bad.append(_sn)
            except OSError:
                _w4_bad.append(_sn)
        if _w4_bad:
            fails.append(f"C6_WIRE4_SKILL_ERR={','.join(_w4_bad)}")
        _su_p = hh / "runtime/state/skill_usage.json"
        if _su_p.exists():
            try:
                _su_d = json.loads(_su_p.read_text(encoding="utf-8")).get("skills") or {}
                _su_cnt = sum(int((_su_d.get(_sn) or {}).get("view_count") or 0) for _sn in _w4)
            except Exception:
                pass

    snap = {
        "load1": load1,
        "wait": wait_n,
        "hold": hold_n,
        "contract_fails": fails,
        "skill_usage_count": _su_cnt,
    }
    push_st = "skipped"
    if apply and os.getenv("OUTBOX_PUSH_V1", "1") != "0":
        outbox = hh / "state/outbox_heartbeat.json"
        last_h = hh / "state/.outbox_sha1"
        sig = hashlib.sha1(json.dumps(snap, sort_keys=True).encode()).hexdigest()
        prev = last_h.read_text(encoding="utf-8").strip() if last_h.exists() else ""
        if sig == prev:
            push_st = "unchanged"
        else:
            body = json.dumps({"ts": _t.strftime("%Y-%m-%dT%H:%M:%S+09:00"), **snap}, ensure_ascii=False, indent=1)
            tmp = outbox.with_suffix(".tmp")
            tmp.write_text(body, encoding="utf-8")
            os.replace(tmp, outbox)
            r = subprocess.run(
                ["rclone", "copyto", str(outbox), "jiwoo:제미나이_함/N100_에서_온_자료/N100_HEARTBEAT_LIVE.json", "--timeout", "15s", "--retries", "1"],
                capture_output=True, text=True, timeout=20, check=False,
            )
            push_st = f"pushed_rc={r.returncode}"
            if r.returncode == 0:
                last_h.write_text(sig, encoding="utf-8")

        # DRIVE_BUNDLE_V1: 4 secret-free living docs -> N100_에서_온_자료/ (1-shot per content change)
        if os.getenv("DRIVE_BUNDLE_V1", "1") != "0":
            import re as _rb
            _bdir = hh / "state/drive_bundle"
            _bdir.mkdir(parents=True, exist_ok=True)
            _now_s = _t.strftime("%Y-%m-%d %H:%M KST")
            _tm_out = subprocess.run(["systemctl", "--user", "list-timers", "--all", "--no-pager", "--no-legend"], capture_output=True, text=True, timeout=6).stdout
            _tm_lines = [l.strip() for l in _tm_out.splitlines() if ".timer" in l]
            _cr_out = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=6).stdout
            _cr_lines = [l.strip() for l in _cr_out.splitlines() if l.strip() and not l.strip().startswith("#")]
            _mask = lambda s: _rb.sub(r"(?i)(token|secret|key|pass|auth|bearer|cookie|sk-)[^\s]{4,}", r"\1=***", s)

            # 1) N100_DAILY_BRIEF.md
            _ing_n = qdb_query.count_status("진행중", q) if (q / "진행중").exists() else 0
            _prop_n = len(list((q / "제안함").glob("*.md"))) if (q / "제안함").exists() else 0
            if os.getenv("SSOT_BRIEF_V1", "1") != "0":
                try:
                    import sqlite3 as _sq_ssot
                    from pathlib import Path as _P_ssot
                    _qdb_ssot = _P_ssot.home() / ".hermes/state/queue.db"
                    if _qdb_ssot.exists():
                        _sc = _sq_ssot.connect(f"file:{_qdb_ssot}?mode=ro", uri=True)
                        _sc_map = dict(_sc.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
                        _sc.close()
                        wait_n = int(_sc_map.get("대기", wait_n))
                        _ing_n = int(_sc_map.get("진행중", _ing_n))
                        hold_n = int(_sc_map.get("보류", hold_n))
                        _prop_n = int(_sc_map.get("제안함", _prop_n))
                except Exception as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
            if os.getenv("SSOT_BRIEF_V1", "1") != "0":
                try:
                    import sqlite3 as _sq_ssot
                    _qdb_ssot = h / "state/queue.db"
                    if _qdb_ssot.exists():
                        _sc = _sq_ssot.connect(f"file:{_qdb_ssot}?mode=ro", uri=True)
                        _sc_map = dict(_sc.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
                        _sc.close()
                        wait_n = int(_sc_map.get("대기", wait_n))
                        _ing_n = int(_sc_map.get("진행중", _ing_n))
                        hold_n = int(_sc_map.get("보류", hold_n))
                        _prop_n = int(_sc_map.get("제안함", _prop_n))
                except Exception as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
            if os.getenv("SSOT_BRIEF_V1", "1") != "0":
                try:
                    import sqlite3 as _sq_ssot
                    _qdb_ssot = h / "state/queue.db"
                    if _qdb_ssot.exists():
                        _sc = _sq_ssot.connect(f"file:{_qdb_ssot}?mode=ro", uri=True)
                        _sc_map = dict(_sc.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
                        _sc.close()
                        wait_n = int(_sc_map.get("대기", wait_n))
                        _ing_n = int(_sc_map.get("진행중", _ing_n))
                        hold_n = int(_sc_map.get("보류", hold_n))
                        _prop_n = int(_sc_map.get("제안함", _prop_n))
                except Exception as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
            _brief = (
                f"# N100 최신 총정리판\n- 갱신: {_now_s}\n- 부하(load1): {load1}\n"
                f"- 활성 타이머: {len(_tm_lines)}개 · 크론: {len(_cr_lines)}줄\n"
                f"- 큐: 대기 {wait_n} · 진행중 {_ing_n} · 보류 {hold_n} · 제안함 {_prop_n}\n"
                f"- 계약 실패: {fails or '없음'}\n"
            )
            # 2) N100_APPS_HEALTH.md
            _apps_md = f"# 4대 앱 건강 성적표\n- 갱신: {_now_s}\n"
            try:
                import sys as _sys
                if str(hh / "scripts") not in _sys.path:
                    _sys.path.insert(0, str(hh / "scripts"))
                import meta_loop_app_qa as _mlqa
                _dp = _mlqa.run_deep_probes()
                _apps_md += f"- 전체 OK: {_dp.get('ok')}\n- 결함: {_dp.get('defects') or '없음'}\n"
                for _k, _v in (_dp.get("checks") or {}).items():
                    _apps_md += f"- {_k}: {_v}\n"
            except Exception as _e:
                _apps_md += f"- 점검 오류: {type(_e).__name__}\n"
            # 3) N100_QUEUE_DIGEST.md
            _qd = [f"# 보류·제안 요약 (상위 35건, 비밀값 제외)", f"- 갱신: {_now_s} · 보류 {hold_n}건 · 제안함 {_prop_n}건", "## 보류"]
            for _p in sorted((q / "보류").rglob("*.md"))[:20]:
                _qd.append(f"- {_p.name}")
            _qd.append("## 제안함")
            for _p in sorted((q / "제안함").glob("*.md"))[:15]:
                _qd.append(f"- {_p.name}")
            _digest = _mask("\n".join(_qd) + "\n")
            # 4) N100_CONFIG_SAFE_SNAPSHOT.md (secrets masked!)
            _cfg = [f"# N100 설정 안전 사본 (비밀값 마스킹)", f"- 갱신: {_now_s}", f"## 활성 타이머 ({len(_tm_lines)}개)"]
            for _l in _tm_lines[:40]:
                _cfg.append(f"- {_l.split()[-1] if _l.split() else _l}")
            _cfg.append(f"## 크론 ({len(_cr_lines)}줄)")
            for _l in _cr_lines[:70]:
                _cfg.append(f"- `{_mask(_l)[:140]}`")
            _cfg_txt = "\n".join(_cfg) + "\n"

            _files = {
                "N100_DAILY_BRIEF.md": _brief,
                "N100_APPS_HEALTH.md": _apps_md,
                "N100_QUEUE_DIGEST.md": _digest,
                "N100_CONFIG_SAFE_SNAPSHOT.md": _cfg_txt,
            }
            _b_ok = 0
            _dst = "jiwoo:제미나이_함/N100_에서_온_자료"
            for _fn, _txt in _files.items():
                _fp = _bdir / _fn
                _fp.write_text(_txt, encoding="utf-8")
                _hp = _bdir / f".{_fn}.sha1"
                _s = hashlib.sha1(_txt.encode("utf-8")).hexdigest()
                if _hp.exists() and _hp.read_text(encoding="utf-8").strip() == _s:
                    _b_ok += 1
                    continue
                _rr = subprocess.run(["rclone", "copyto", str(_fp), f"{_dst}/{_fn}", "--timeout", "15s", "--retries", "1"], capture_output=True, text=True, timeout=20, check=False)
                if _rr.returncode == 0:
                    _hp.write_text(_s, encoding="utf-8")
                    _b_ok += 1
            push_st += f"|bundle={_b_ok}/4"

    _w4_tag = f" · skill_usage_count={_su_cnt}" if _w4_on else " · wire4=OFF"
    return {
        "name": name,
        "field": "복리연결",
        "ok": len(fails) == 0,
        "summary": f"{_c_line} · outbox={push_st} · 대기 {wait_n} · load {load1}{_w4_tag}",
        "detail": fails,
    }


def r65_skill_enforcement_audit(apply=False):
    """공용 스킬 5종 실제 준수 여부 0토큰 강제 감시(SKILL_ENFORCE_V1=0 롤백)."""
    name = "r65_skill_enforcement_audit"
    if os.getenv("SKILL_ENFORCE_V1", "1") == "0":
        return {"name": name, "field": "스킬강제", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json
    hh = pathlib.Path.home() / ".hermes"
    issues = []
    # 1. Skill files present
    req = ("core-verify-gate/verify-before-done", "auth-precheck", "app-html-safe-patch", "core-queue-ops/queue-ticket-ops", "archive-with-refcheck", "runtime-verify-no-silent-fail")
    missing = [s for s in req if not (hh / "skills" / s / "SKILL.md").exists()]
    if missing:
        issues.append(f"스킬누락:{missing}")
    # 2. verify-before-done: hub receipts rc in (0, 2)
    bad_rcpts = []
    for p in sorted((hh / "state/receipts").glob("hub*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("rc") not in (0, 2):
                bad_rcpts.append(p.name)
        except Exception:
            bad_rcpts.append(p.name)
    if bad_rcpts:
        issues.append(f"허브비정상:{bad_rcpts}")
    # 3. auth-precheck: telegram session file existence (no reading!)
    tg = hh / "secrets/tg_jiwoo.session"
    tg_ok = tg.exists() and tg.stat().st_size > 0
    if not tg_ok:
        issues.append("tg_session누락")
    # 4. queue-ticket-ops: count malformed frontmatter in 대기/
    bad_fm = 0
    for p in qdb_query.list_paths(hh / "local_queue/백로그_큐", "대기"):
        ls = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        if not ls or ls[0].strip() != "---":
            bad_fm += 1
        elif not any(l.strip() == "---" for l in ls[1:200]):
            bad_fm += 1
    # 5. VENV_SMOKE_V1: stdlib socket Redis PING inside .hermes/venv + llm-usage total_tokens==0 ratio
    _vnote = ""
    if os.getenv("VENV_SMOKE_V1", "1") != "0":
        _vpy = hh / "venv/bin/python"
        if _vpy.exists():
            _pr = subprocess.run(
                [str(_vpy), "-c",
                 "import socket;s=socket.create_connection(('127.0.0.1',6379),1);"
                 "s.sendall(b'*1\\r\\n$4\\r\\nPING\\r\\n');assert b'PONG' in s.recv(16)"],
                capture_output=True, timeout=4,
            )
            if _pr.returncode != 0:
                issues.append("venv_redis_ping실패")
            _vnote += f" · venvRedis={'OK' if _pr.returncode==0 else 'ERR'}"
        _up = hh / "logs/llm-usage.jsonl"
        if _up.exists():
            _zt, _tt = 0, 0
            for _ln in _up.read_text(encoding="utf-8", errors="ignore").splitlines()[-20:]:
                try:
                    _row = json.loads(_ln)
                    _tt += 1
                    if (int(_row.get("total_tokens", 0) or 0) + int(_row.get("in", 0) or 0) + int(_row.get("out", 0) or 0)) == 0:
                        _zt += 1
                except Exception:
                    pass
            if _tt:
                _vnote += f" · tok0={_zt}/{_tt}"
    # TTL_AUDIT_V1: 핵심 데이터 신선도 경보 (NAS 미접촉, TTL_AUDIT_V1=0 롤백)
    _ttl_stale = []
    if os.getenv("TTL_AUDIT_V1", "1") != "0":
        import time as _tttl, sqlite3 as _sqttl
        _now_ttl = _tttl.time()
        for _lbl, _rp, _ma in (
            ("4pillar", "state/invest_4pillar_scores.json", 6 * 3600),
            ("brief", "state/drive_bundle/N100_DAILY_BRIEF.md", 2 * 3600),
        ):
            _fp = hh / _rp
            if not _fp.exists():
                _ttl_stale.append(f"{_lbl}:missing")
            elif (_now_ttl - _fp.stat().st_mtime) > _ma:
                _ttl_stale.append(f"{_lbl}:stale_{int((_now_ttl - _fp.stat().st_mtime)//60)}m")
        _pdb = hh / "data/prices.db"
        if _pdb.exists():
            try:
                _c = _sqttl.connect(f"file:{_pdb}?mode=ro", uri=True, timeout=3)
                _t = [r[0] for r in _c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                _dt_max = None
                for _tn in _t[:4]:
                    _cs = [r[1] for r in _c.execute(f"PRAGMA table_info({_tn})").fetchall()]
                    _dc = next((c for c in _cs if "date" in c.lower()), None)
                    if _dc:
                        _m = _c.execute(f"SELECT MAX({_dc}) FROM {_tn}").fetchone()[0]
                        if _m:
                            _dt_max = str(_m)[:10]
                            break
                _c.close()
                if _dt_max:
                    import datetime as _dtttl
                    _age = (_dtttl.date.today() - _dtttl.date.fromisoformat(_dt_max)).days
                    if _age > 3:
                        _ttl_stale.append(f"prices_stale_{_age}d:{_dt_max}")
            except Exception as _e:
                _ttl_stale.append(f"prices_err={type(_e).__name__}")
    _ttl_tag = (" · ttl=" + ",".join(_ttl_stale)) if _ttl_stale else " · ttl=OK"

    return {
        "name": name, "field": "스킬강제", "ok": len(issues) == 0,
        "summary": f"정상 (스킬 {len(req)-len(missing)}/{len(req)} · tg세션 {'OK' if tg_ok else 'ERR'} · 비표준대기 {bad_fm}건{_vnote}){_ttl_tag}" if not issues else f"위반 {len(issues)}: {', '.join(issues)}{_ttl_tag}",
        "detail": issues,
    }


def r66_gemini_reply_auto_pull(apply=False):
    """제미나이_함 새 REPLY_*.md 0토큰 자동 수거 → shared/gemini_designs/ 적재 (GEMINI_AUTO_PULL_V1=0 롤백)."""
    name = "r66_gemini_reply_auto_pull"
    if os.getenv("GEMINI_AUTO_PULL_V1", "1") == "0":
        return {"name": name, "field": "제미나이수거", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json
    hh = pathlib.Path.home() / ".hermes"
    dst = hh / "shared/gemini_designs"
    dst.mkdir(parents=True, exist_ok=True)
    seen_p = hh / "state/receipts/gemini_seen.json"
    seen = set(json.loads(seen_p.read_text(encoding="utf-8"))) if seen_p.exists() else set()
    remote = os.getenv("GEMINI_RCLONE_REMOTE", "jiwoo:제미나이_함")
    ls = subprocess.run(
        ["rclone", "lsjson", remote, "--files-only", "--include", "REPLY*.md*"],
        capture_output=True, text=True, timeout=25,
    )
    if ls.returncode != 0:
        return {"name": name, "field": "제미나이수거", "ok": True, "summary": f"스킵(rclone rc={ls.returncode})", "detail": []}
    items = json.loads(ls.stdout or "[]")
    new_items = [it for it in items if it.get("Name") and it["Name"] not in seen]
    pulled = []
    if apply and new_items:
        for it in new_items[:10]:
            fn = it["Name"]
            cp = subprocess.run(
                ["rclone", "copyto", f"{remote}/{fn}", str(dst / fn)],
                capture_output=True, text=True, timeout=25,
            )
            if cp.returncode == 0:
                seen.add(fn)
                pulled.append(fn)
        seen_p.write_text(json.dumps(sorted(seen), ensure_ascii=False, indent=1), encoding="utf-8")
        tb = hh / "scripts/team_bus.py"
        if pulled and tb.exists():
            subprocess.run(
                [sys.executable, str(tb), "send", "#총괄", f"[제미나이 자동수거] 새 회신 {len(pulled)}건 적재: {', '.join(pulled[:3])}", "--from", "zero_r66"],
                capture_output=True, text=True, timeout=10,
            )
    return {
        "name": name, "field": "제미나이수거", "ok": True,
        "summary": f"신규 수거 {len(pulled)}건 (누적 {len(seen)})" if pulled else f"신규 없음 (대기 {len(new_items)} · 누적 {len(seen)})",
        "detail": pulled or [x.get("Name") for x in new_items[:5]],
    }


def r68_redis_hot_cache_sync(apply=False):
    """Redis 핫 캐시 4종(status:live·queue:summary·hub:receipts·auth:status) 동기화(REDIS_HOT_CACHE_V1=0 롤백)."""
    name = "r68_redis_hot_cache_sync"
    if os.getenv("REDIS_HOT_CACHE_V1", "1") == "0":
        return {"name": name, "field": "캐시동기화", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, sqlite3, time as _t
    hh = pathlib.Path.home() / ".hermes"
    ts = int(_t.time())
    load = open("/proc/loadavg").read().split()[:3]
    status_live = {"ts": ts, "load1": float(load[0]), "load5": float(load[1]), "load15": float(load[2])}
    counts = {}
    db = hh / "state/queue.db"
    if db.exists():
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.0)
        counts = dict(con.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
        con.close()
    rcpts = {}
    for p in sorted((hh / "state/receipts").glob("hub*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            rcpts[p.stem] = {"rc": d.get("rc"), "ts": d.get("ts"), "ms": d.get("elapsed_ms")}
        except Exception:
            pass
    tg = hh / "secrets/tg_jiwoo.session"
    auth_status = {"ts": ts, "tg_session_ok": tg.exists() and tg.stat().st_size > 0}
    payloads = {
        "status:live": status_live,
        "queue:summary": {"ts": ts, "counts": counts},
        "hub:receipts": {"ts": ts, "items": rcpts},
        "auth:status": auth_status,
    }
    if apply:
        import redis
        r = redis.Redis(host="127.0.0.1", port=6379, db=0, socket_timeout=0.5)
        for k, v in payloads.items():
            r.set(k, json.dumps(v, ensure_ascii=False), ex=1800)
    # HIVE_LIVE_WIRE_V1_GUARD (261223-CORE-034): 하이브마인드 실시간 뷰 매 주기 갱신 + 대시보드 정적 사본
    try:
        _hv = build_hive_live_view()
        if _hv:
            _dst = hh / "services/runtime/dashboard/static/data/hive_live_view.json"
            _dst.parent.mkdir(parents=True, exist_ok=True)
            _tmp = _dst.with_name("hive_live_view.json.tmp")
            _tmp.write_text(json.dumps(_hv, ensure_ascii=False), encoding="utf-8")
            os.replace(_tmp, _dst)
    except Exception:
        pass

    return {
        "name": name, "field": "캐시동기화", "ok": True,
        "summary": f"4키 {'갱신' if apply else '점검'} 완료 (hub {len(rcpts)} · wait {counts.get('대기', '?')})",
        "detail": list(payloads.keys()),
    }


def build_hive_live_view(state_dir=None):
    """#35 단일 실시간 뷰 스냅샷 (HIVE_LIVE_VIEW_V1=0 시 OFF, 원자적 교체)."""
    if os.getenv("HIVE_LIVE_VIEW_V1", "1") == "0":
        return None
    sd = pathlib.Path(state_dir).expanduser() if state_dir else (pathlib.Path.home() / ".hermes/state")
    def _j(name):
        p = sd / name
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except Exception:
            return {"_err": f"parse_fail:{name}"}
    c5 = _j("contract_probe_5.json")
    auth = _j("auth_health.json")
    inv = _j("invest_4pillar_scores.json")
    st_lines = []
    sl_p = sd / "sleep_timeline.jsonl"
    if sl_p.exists():
        try:
            st_lines = [json.loads(x) for x in sl_p.read_text(encoding="utf-8").splitlines()[-10:] if x.strip()]
        except Exception:
            st_lines = []
    ck = pathlib.Path.home() / ".hermes/secrets/naver_cookies.json"
    oa = auth.get("oauth") if isinstance(auth.get("oauth"), dict) else {}
    view = {
        "ts": int(time.time()),
        "ts_kst": time.strftime("%Y-%m-%d %H:%M:%S KST"),
        "auth_ssot": {
            "naver_cookie_ok": ck.is_file() and ck.stat().st_size > 100,
            "naver_status": auth.get("naver_status", "UNKNOWN"),
            "oauth_active_fail": len(oa.get("failed") or []),
            "oauth_stale_archived": len(oa.get("stale_archived") or []),
        },
        "contracts": c5.get("checks") if isinstance(c5.get("checks"), dict) else {},
        "invest_ts": inv.get("ts"),
        "invest_order_enabled": False,
        "sleep_timeline_recent": st_lines,
    }
    sd.mkdir(parents=True, exist_ok=True)
    tmp = sd / "hive_live_view.json.tmp"
    tmp.write_text(json.dumps(view, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, sd / "hive_live_view.json")
    return view
