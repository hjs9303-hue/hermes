"""zero_routines domain module: zr_queue (23 routines, ZR_4SPLIT_V1)."""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
from zr_modules.zr_core import *
from zr_modules.zr_core import _LOOP1_PRIVATE, _LOOP1_SIGNAL, _advisory_push_capped, _boot_headlines, _fm_get, _l21_flag, _pump_notify, _recent_lessons, _run, _run_zero_script, _z5_alive_worker, _z5_enabled, _z5_read_front, _z5_skip  # [AUTO_PRIV_FIX]
from zr_modules import zr_core as _core

# 261223-CORE-036: 자문 전용 — 자동 배정/선점 제외 (gemini_auto·gemini_auto_2 정상 유지)
_ADVISORY_ONLY_AGENTS = frozenset({"gemini_agent", "gemini_web"})
_RETURN_RECLAIM_COOLDOWN_SEC = 900  # 동일 티켓 2회+ 반납 시 15분 재선점 쿨다운
_PING_DEBOUNCE_SEC = 600  # 생존확인 핑 동일 대상 10분 디바운스


def is_auto_assign_excluded(agent):
    """gemini_agent·gemini_web 만 자동 배정/선점 제외 (gemini_auto 계열은 정상 유지)."""
    return str(agent or "").strip().lower() in _ADVISORY_ONLY_AGENTS


def check_verify_cmd_quotes(cmd):
    """verify_cmd 따옴표 문법 사전 검사 — 이스케이프 깨진 명령(\")·미닫힘 따옴표 차단."""
    import shlex as _shlex
    v = str(cmd or "").strip()
    if not v:
        return True, ""
    try:
        toks = _shlex.split(v)
    except ValueError as e:
        return False, f"ERR_VERIFY_QUOTES: 따옴표 문법 오류({e})"
    if '\\"' in v:
        for t in toks:
            if t.startswith('"') or t.endswith('"'):
                return False, f"ERR_VERIFY_QUOTES: 이스케이프 깨진 따옴표(\\\") 감지 — {v[:100]}"
    return True, ""


def r01_stalled_workers(apply=False):
    """진행중 티켓 중 일꾼이 오래 조용한 것(회수 후보)을 센다. 회수 자체는 감독관 몫."""
    events = "/home/fred9303/.hermes/state/events.jsonl"
    last = {}
    try:
        with open(events, encoding="utf-8", errors="ignore") as f:
            for line in f.readlines()[-4000:]:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                who = d.get("who") or d.get("agent") or d.get("claimed_by")
                ts = d.get("ts") or d.get("time") or d.get("at")
                if who and ts:
                    last[who] = ts
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    stale = []
    now = datetime.now()
    prog = os.path.join(QROOT, "진행중")
    try:
        for entry in os.listdir(prog):
            epath = os.path.join(prog, entry)
            if os.path.isfile(epath) and entry.endswith(".md") and ".bak" not in entry and not entry.startswith("."):
                try:
                    mt = datetime.fromtimestamp(os.path.getmtime(epath))
                    age = (now - mt).total_seconds() / 60
                    if age > 15:
                        stale.append("%s(%.0f분)" % (entry[:28], age))
                except OSError:
                    continue
                continue
            if not os.path.isdir(epath):
                continue
            for fn in os.listdir(epath):
                if not fn.endswith(".md") or ".bak" in fn or fn.startswith("."):
                    continue
                try:
                    mt = datetime.fromtimestamp(os.path.getmtime(os.path.join(epath, fn)))
                except OSError:
                    continue
                age = (now - mt).total_seconds() / 60
                if age > 15:
                    stale.append("%s(%.0f분)" % (fn[:28], age))
    except OSError:
        pass
    return {"name": "r01_stalled_workers", "field": "큐·일꾼", "ok": True,
            "summary": "15분 넘게 조용한 진행중 티켓 %d건 — 감독관 회수 대상" % len(stale),
            "detail": stale[:8]}



def r02_hold_unblock(apply=False):
    code, out = _run([PY, SCRIPTS + "/hold_unblock.py"] + (["--apply"] if apply else []), 90)
    tail = " / ".join(out.splitlines()[-2:])
    return {"name": "r02_hold_unblock", "field": "큐·일꾼", "ok": code == 0,
            "summary": "선행 완료 보류 해제(hold_unblock): " + tail[:160], "detail": []}



def r21_wait_ready_normalizer(apply=False):
    return _run_zero_script("wait_ready_normalizer.py", "r21_wait_ready_normalizer", "큐·정합", apply)



def r22_hold_due_reclaimer(apply=False):
    return _run_zero_script("hold_due_reclaimer.py", "r22_hold_due_reclaimer", "큐·정합", apply)



def r23_proposal_dedup_closer(apply=False):
    return _run_zero_script("proposal_dedup_closer.py", "r23_proposal_dedup_closer", "큐·정합", apply)



def r25_idle_p0_pump(apply=False):
    r = pump_idle_p0(apply=apply)
    idle_list = [w for w in (r.get("idle_names") or []) if not is_auto_assign_excluded(w)]
    woken_list = [w for w in (r.get("woken") or []) if not is_auto_assign_excluded(w)]
    w = ",".join(woken_list) or str(r.get("skipped") or "-")
    return {"name": "r25_idle_p0_pump", "field": "큐·일꾼", "ok": bool(r.get("ok")),
            "summary": ("유휴 일꾼 %d · P0 ready %d · 깨움 %s" % (len(idle_list) if r.get("idle_names") else r.get("idle", 0), r.get("p0", 0), w))[:170],
            "detail": idle_list}



def r17_hq_inbox_watch(apply=False):
    """261220-928 (keyring_3): 공유/총괄_함·제미나이_함 새 문서를 0원 감지 → #총괄 wake + 대기 티켓 참조 부착.
    README.md·반영완료/ 내부는 다시 보지 않는다. 감지 알림만 하고 파일 이동은 하지 않는다."""
    name = "r17_hq_inbox_watch"
    shared = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    boxes = [("총괄_함", shared / "총괄_함"), ("제미나이_함", shared / "제미나이_함")]
    seen_p = pathlib.Path("/home/fred9303/.hermes/state/hq_inbox_seen.json")
    try:
        seen = json.loads(seen_p.read_text(encoding="utf-8"))
        if not isinstance(seen, dict):
            seen = {}
    except Exception:
        seen = {}
    # HQ_FIRST_RUN_BASELINE: 상태 파일이 처음이면 기존 문서는 '이미 본 것'으로만 기록하고
    # #총괄 알림을 쏘지 않는다(설치 직후 옛 문서 5~10건이 한꺼번에 팀을 깨우는 일 방지).
    baseline = not seen
    new = []
    for bname, box in boxes:
        if not box.is_dir():
            continue
        for f in sorted(box.iterdir()):
            if f.is_dir() or f.name == "README.md" or f.name.startswith("."):
                continue
            if f.suffix.lower() not in (".json", ".md"):
                continue
            # 261220-1095: 설계팩(*_설계팩.json)은 r73_gemini_pack_ingest 가 적재하므로
            # r17 알림에서 기본 제외한다(같은 사건에 팀이 두 번 깨지 않게). HQ_WATCH_PACKS=1 이면 포함.
            if f.name.endswith("_설계팩.json") and os.environ.get("HQ_WATCH_PACKS") != "1":
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            key = str(f)
            sig = "%d:%d" % (st.st_size, int(st.st_mtime))
            if seen.get(key) == sig:
                continue
            new.append((key, sig, f, bname))
    if not new:
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "새 문서 0 — 변동 없음", "detail": []}
    if not apply:
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "새 문서 %d개 감지(미리보기)" % len(new), "detail": [x[2].name for x in new[:10]]}
    roots = pathlib.Path(QROOT)
    attached, notified = 0, 0
    for key, sig, f, bname in new:
        if not baseline:
            title_txt = "📥 총괄팀 새 문서 도착(%s): %s" % (bname, f.name)
            if _pump_notify(title_txt):
                notified += 1
        m = re.search(r"(26\d{4}-\d{2,5}|AA\d{3}|HQ\d{3}|PROP-[\d-]+)", f.name)
        if m:
            tid = m.group(1)
            try:
                for tp in (roots / "대기").rglob("*.md"):
                    if tp.name.startswith("._") or ".bak" in tp.name:
                        continue
                    try:
                        head = tp.read_text(encoding="utf-8", errors="ignore")[:2500]
                    except OSError:
                        continue
                    if re.search(r'(?m)^id:\s*"?' + re.escape(tid), head):
                        txt = tp.read_text(encoding="utf-8", errors="ignore")
                        line = "- %s 참조 문서 도착: `%s` (%s, %s)" % (
                            time.strftime("%Y-%m-%d %H:%M"), f.name, bname, tid)
                        if f.name not in txt:
                            with tp.open("a", encoding="utf-8") as fh:
                                fh.write("\n" + line + "\n")
                            attached += 1
                        break
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
        seen[key] = sig
    try:
        seen_p.parent.mkdir(parents=True, exist_ok=True)
        tmp = seen_p.with_suffix(".json.kr3tmp")
        tmp.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, seen_p)
    except OSError:
        pass
    if baseline:
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "기준선 기록 %d개(첫 회차 — 알림 없음)" % len(new),
                "detail": [x[2].name for x in new[:10]]}
    return {"name": name, "field": "문서·색인", "ok": True,
            "summary": "새 문서 %d개 감지 · #총괄 알림 %d · 대기 티켓 참조 %d" % (len(new), notified, attached),
            "detail": [x[2].name for x in new[:10]]}



def r30_compound_pattern_and_light_route(apply=False):
    try:
        from compound_pattern_reuse import route_simple_light
        res = route_simple_light(apply=apply)
        return {
            "name": "r30_compound_pattern_and_light_route",
            "field": "큐",
            "ok": True,
            "summary": f"실행팀포화={res['saturated']} · light후보={res['candidates']}건 · 분산={res['routed']}건",
            "detail": res.get("sample", []),
        }
    except Exception as e:
        return {"name": "r30_compound_pattern_and_light_route", "field": "큐", "ok": False, "summary": str(e)[:120], "detail": []}



def r32_boot_lesson_inject(apply=False):
    """261220-1168 조각3-A: 세션 첫 턴에 넣을 'BOOT 1장 + 최근 교훈 5줄' 블록을 0원으로 만든다.

    BOOT.md 정본은 0o444 라 건드리지 않는다. 주입 지점은
      · state/boot_lesson_inject.md (사람·스크립트가 그대로 읽는 1장)
      · zero_routines.py --boot-inject (세션 시작 스크립트가 stdout 으로 받는 통로)
    """
    heads, total = _boot_headlines()
    lessons = _recent_lessons(5)
    if not heads and not lessons:
        return {"name": "r32_boot_lesson_inject", "field": "문서·색인", "ok": False,
                "summary": "BOOT.md·교훈 모두 못 읽음(경로 확인 필요)", "detail": []}
    block = ["[세션 첫 턴 주입 · BOOT 1장 + 최근 교훈 %d줄]" % len(lessons), ""]
    block += heads
    # 갈래A: 공용스킬 통합본 목차(절 목록)를 주입에 포함해 목록 정합을 눈으로 확인 가능하게
    try:
        _skill_doc = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/00_공용스킬_통합.md")
        _secs = []
        for _ln in _skill_doc.read_text(encoding="utf-8", errors="ignore").splitlines():
            if _ln.startswith("# 스킬:"):
                _secs.append(_ln[len("# 스킬:"):].split("(")[0].strip())
            elif _ln.startswith("## 5 Why"):
                _secs.append("5 Why 근본 해결")
        if _secs:
            block.append("")
            block.append("## 공용스킬 통합본 목차 (%d절, 공유/00_공용스킬_통합.md)" % len(_secs))
            block.append("- " + " · ".join(_secs))
            block.append("- 착수 전 해당 절 확인, 완료 기록에 '사용 스킬: <절 이름>' 1줄 + "
                         "python3 ~/.hermes/scripts/skill_usage_recorder.py \"<절 이름>\" 로 사용 기록.")
    except OSError:
        pass
    block.append("- 세션 시작 시 본인 이름으로 BOOT 수신확인: "
                 "python3 ~/.hermes/scripts/boot_ack.py ack <이름> (미확인 명단은 boot_ack.py list)")
    if lessons:
        block.append("")
        block.append("## 최근 교훈 (같은 실수 반복 금지)")
        for i, one in enumerate(lessons, 1):
            block.append("%d. %s" % (i, one))
    text = "\n".join(block) + "\n"
    try:
        os.makedirs(os.path.dirname(BOOT_INJECT_STATE), exist_ok=True)
        payload = {"ts": datetime.now().isoformat(timespec="seconds"),
                   "boot_lines": len(heads), "boot_total_lines": total,
                   "lessons": lessons, "text": text}
        tmp = BOOT_INJECT_STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, BOOT_INJECT_STATE)
        tmp2 = BOOT_INJECT_MD + ".tmp.%d" % os.getpid()
        with open(tmp2, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp2, BOOT_INJECT_MD)
    except OSError as e:
        return {"name": "r32_boot_lesson_inject", "field": "문서·색인", "ok": False,
                "summary": "주입 블록 저장 실패: %s" % str(e)[:80], "detail": []}
    return {"name": "r32_boot_lesson_inject", "field": "문서·색인", "ok": True,
            "summary": "BOOT %d줄(원문 %d줄) + 교훈 %d줄 주입 블록 → state/boot_lesson_inject.md"
                       % (len(heads), total, len(lessons)),
            "detail": heads[:3]}



def r75_repeat_start_quarantine(apply=False):
    """동일 티켓 3회 이상 시작만 하고 미완료면 대기(막힘) 격리 + 사유 기록. (2026-12-22 보류 폐지)"""
    name = "r75_repeat_start_quarantine"; field = "큐·일꾼"
    if not _z5_enabled():
        return _z5_skip(name, field)
    prog = os.path.join(QROOT, "진행중"); hold = os.path.join(QROOT, "대기")  # 2026-12-22 보류 폐지: 격리는 대기+blocked_reason
    now = time.time(); cand = []
    try:
        workers = os.listdir(prog)
    except OSError:
        workers = []
    for wd in workers:
        wpath = os.path.join(prog, wd)
        if not os.path.isdir(wpath):
            continue
        for fn in os.listdir(wpath):
            if not fn.endswith(".md"):
                continue
            p = os.path.join(wpath, fn)
            try:
                txt = open(p, encoding="utf-8", errors="ignore").read()
                age = (now - os.path.getmtime(p)) / 60.0
            except OSError:
                continue
            fm = _z5_read_front(txt)
            try:
                attempts = int(fm.get("attempts") or 0)
            except ValueError:
                attempts = 0
            starts = txt.count("→ 진행중 선점")
            who = fm.get("claimed_by") or ""
            n = max(attempts, starts)
            if n >= 3 and age > 20 and not _z5_alive_worker(who):
                cand.append((p, fn, who, n))
    done = []
    if apply and cand:
        try:
            os.makedirs(hold, exist_ok=True)
        except OSError:
            pass
        for p, fn, who, n in cand:
            dst = os.path.join(hold, fn)
            if os.path.exists(dst):
                done.append("SKIP(이름중복) " + fn[:40]); continue
            try:
                txt = open(p, encoding="utf-8", errors="ignore").read()
                txt = re.sub(r'^status:.*$', 'status: "대기"', txt, count=1, flags=re.M)
                txt = re.sub(r'^ready:.*$', 'ready: "false"', txt, count=1, flags=re.M)
                if 'blocked_reason:' not in txt[:2000]:
                    txt = txt.replace('---\n', '---\nblocked_reason: "무한시작 격리 — 시작 %d회·미완료"\n' % n, 1)
                note = ("\n\n## ZERO5 자동 격리 (무한시작 %d회)\n"
                        "- 사유: 시작 %d회·미완료·20분 이상 무기록·일꾼 미생존 → 대기(막힘) 격리\n"
                        "- 되돌리기: 이 파일을 진행중/<담당>/ 로 되돌리면 원상복구\n" % (n, n))
                tmp = dst + ".z5tmp"
                open(tmp, "w", encoding="utf-8").write(txt + note)
                os.replace(tmp, dst)
                os.remove(p)
                done.append(fn[:40])
            except OSError as e:
                done.append("FAIL %s: %s" % (fn[:30], e))
    return {"name": name, "field": field, "ok": True,
            "summary": "무한시작 격리 후보 %d건" % len(cand) + ((" · 격리 %d" % len(done)) if apply else " (미리보기)"),
            "detail": done[:8] or ["%s(시작%d)" % (c[1][:38], c[3]) for c in cand[:8]]}



def r78_qa_leak_guard(apply=False):
    """5대 앱 화면·JSON/JS 내 내부 테스트 문구(qa-*, 390px 배치 등) 유입 감지·보고."""
    name = "r78_qa_leak_guard"; field = "앱"
    if not _z5_enabled():
        return _z5_skip(name, field)
    pats = ("qa-", "390px 배치", "qa_", "lorem ipsum", "더미 데이터", "dummy-data")
    targets = []
    for f in ("study.html", "music.html", "shift.html", "collab.html", "index.html"):
        targets.append(os.path.join(DASH, f))
    dd = os.path.join(DASH, "data")
    if os.path.isdir(dd):
        try:
            targets += [os.path.join(dd, x) for x in sorted(os.listdir(dd)) if x.endswith(".json")][:250]
        except OSError:
            pass
    hits = []
    for p in targets:
        if not os.path.isfile(p):
            continue
        try:
            low = open(p, encoding="utf-8", errors="ignore").read().lower()
        except OSError:
            continue
        for pat in pats:
            if pat.lower() in low:
                hits.append("%s: %s" % (os.path.basename(p), pat))
                break
    return {"name": name, "field": field, "ok": True,
            "summary": "내부 테스트 문구 유입 %d건 (감지·보고 — 자동 삭제 안 함)" % len(hits),
            "detail": hits[:8]}



def r35_one_min_board(apply=False):
    """261221-LIFE21: 하루 1회 3줄 결재판 생성해 상태 파일로 남긴다(알림 발송 없음)."""
    name = "r35_one_min_board"
    if not _l21_flag("DAILY_BOARD_1MIN"):
        return {"name": name, "field": "문서·색인", "ok": True, "summary": "OFF", "detail": []}
    try:
        board_p = "/home/fred9303/.hermes/state/one_min_board.txt"
        today = date.today().isoformat()
        try:
            if open(board_p, encoding="utf-8").read().startswith("[1분 결재판 | " + today):
                return {"name": name, "field": "문서·색인", "ok": True, "summary": "오늘 결재판 이미 생성", "detail": []}
        except OSError as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        blockers = []
        rc = check_rclone_health()
        if rc is not None and rc <= 30:
            blockers.append("rclone client_id(D-%d)" % rc)
        if check_reboot_required():
            blockers.append("재부팅 필요")
        blockers += check_perm_drift([], [os.path.join(SCRIPTS, "zero_routines.py")])
        approvals = []
        try:
            import glob as _g
            for f in sorted(_g.glob(os.path.join(QROOT, "제안함", "*.md")))[-3:]:
                approvals.append(os.path.basename(f)[:40])
        except Exception:
            pass
        text = render_one_min_board(datetime.now().strftime("%Y-%m-%d %H:%M KST"), approvals, [], blockers)
        if apply:
            os.makedirs(os.path.dirname(board_p), exist_ok=True)
            open(board_p, "w", encoding="utf-8").write(text + "\n")
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "결재판 %d줄%s" % (len(text.splitlines()), "" if apply else " (미리보기)"), "detail": []}
    except Exception as e:
        return {"name": name, "field": "문서·색인", "ok": False, "summary": "ERR %s" % str(e)[:100], "detail": []}



def r41_hq_zero_ask(apply=False):
    """261221-COMM1 (keyring_4): 총괄_함 0바이트 빈 답장 → 반영완료로 넘기지 않고 ASK_ 재요청.
    실제 생성은 hq_zero_ask_guard.py 가 하고(멱등·state 기록), 여기서는 결과만 집계한다."""
    name = "r41_hq_zero_ask"
    script = "/home/fred9303/.hermes/scripts/hq_zero_ask_guard.py"
    if not os.path.isfile(script):
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "hq_zero_ask_guard.py 없음 — 건너뜀", "detail": []}
    try:
        import subprocess as _sp
        args = [sys.executable, script] + ([] if apply else ["--dry-run"])
        r = _sp.run(args, capture_output=True, text=True, timeout=120)
        lines = (r.stdout or "").splitlines()
        head = lines[0] if lines else "rc=%d" % r.returncode
        made = [l.strip()[2:] for l in lines[1:] if l.strip().startswith("+ ")]
        return {"name": name, "field": "문서·색인", "ok": r.returncode == 0,
                "summary": head, "detail": made[:10]}
    except Exception as e:
        return {"name": name, "field": "문서·색인", "ok": False,
                "summary": "ERR %s: %s" % (type(e).__name__, str(e)[:120]), "detail": []}



def r42_proposal_merge_hint(apply=False):
    """261221-ZR-MERGE1: 제안함 마이크로 적응형문이 같은 앱에 3건+ 쌓이면 1장 묶음 병합을 제안한다.
    ZR_MERGE_PROPOSALS=1 일 때만 집계(기본 0 = 건너뜀). 7일+ .stale_*·구버전 메타루프 사본은
    archive/ 후보 목록만 출력하고 아무것도 지우거나 옮기지 않는다(무단 삭제 금지)."""
    name = "r42_proposal_merge_hint"
    if os.environ.get("ZR_MERGE_PROPOSALS", "0") != "1":
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "ZR_MERGE_PROPOSALS=0 — 병합 제안 건너뜀", "detail": []}
    pdir = os.path.join(QROOT, "제안함")
    apps = ["업무메뉴얼", "앱테크", "음악", "투자", "뉴스", "교번", "공부"]
    groups, stale = {}, []
    now = time.time()
    try:
        names = [f for f in os.listdir(pdir) if f.endswith(".md")]
    except OSError:
        names = []
    for f in names:
        for a in apps:
            if a in f:
                groups.setdefault(a, []).append(f)
                break
        if ".stale_" in f or "메타개선루프" in f:
            try:
                days = int((now - os.stat(os.path.join(pdir, f)).st_mtime) // 86400)
            except OSError:
                continue
            if days >= 7:
                stale.append("%d일 %s" % (days, f))
    merges = ["%s %d건 → 1장" % (a, len(v)) for a, v in
              sorted(groups.items(), key=lambda x: -len(x[1])) if len(v) >= 3]
    detail = ["병합 제안: " + m for m in merges]
    detail += ["archive 후보(dry-run, 이동·삭제 없음): " + s for s in sorted(stale)[:10]]
    return {"name": name, "field": "문서·색인", "ok": True,
            "summary": "제안함 %d건 · 병합 제안 %d묶음 · archive 후보 %d건(삭제 없음)"
                       % (len(names), len(merges), len(stale)),
            "detail": detail}



def r44_auto_cap_audit(apply=False):
    """0토큰: 24h auto/qa/proposal 유입 폭주 감사 및 상태 기록 (AUTO_CAP_AUDIT=0 즉시 OFF)."""
    if os.getenv("AUTO_CAP_AUDIT", "1") != "1":
        return {"name": "r44_auto_cap_audit", "field": "큐·부하", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, time
    now = time.time()
    q_wait = os.path.expanduser("~/.hermes/local_queue/백로그_큐/대기")
    counts = {"auto": 0, "qa": 0, "proposal": 0}
    if os.path.isdir(q_wait):
        for fn in os.listdir(q_wait):
            if not fn.endswith(".md"):
                continue
            fp = os.path.join(q_wait, fn)
            try:
                if now - os.path.getmtime(fp) > 86400:
                    continue
            except OSError:
                continue
            low = fn.lower()
            if low.startswith("auto_") or "_auto_" in low:
                counts["auto"] += 1
            elif "qa-" in low or "_qa_" in low:
                counts["qa"] += 1
            elif "prop-" in low or "proposal" in low:
                counts["proposal"] += 1
    caps = {"auto": 10, "qa": 10, "proposal": 5}
    over = {k: v for k, v in counts.items() if v > caps[k]}
    st_path = os.path.expanduser("~/.hermes/state/auto_cap_audit.json")
    try:
        os.makedirs(os.path.dirname(st_path), exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "counts_24h": counts, "caps": caps, "over": over}, f, ensure_ascii=False, indent=1)
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    msg = f"24h auto={counts['auto']}/10 qa={counts['qa']}/10 prop={counts['proposal']}/5"
    return {"name": "r44_auto_cap_audit", "field": "큐·부하", "ok": not bool(over),
            "summary": ("초과 " + msg) if over else msg, "detail": [f"{k}={v}>{caps[k]}" for k, v in over.items()]}



def r45_parent_auto_close(apply=False):
    """0토큰: 자식 전원 완료인데 미마감된 부모 티켓 탐지 (PARENT_CHECK_V1=0 즉시 OFF)."""
    if os.getenv("PARENT_CHECK_V1", "1") != "1":
        return {"name": "r45_parent_auto_close", "field": "큐·부하", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, re, time
    q_root = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
    done_ids = set()
    done_dir = os.path.join(q_root, "완료")
    if os.path.isdir(done_dir):
        for r, _, fs in os.walk(done_dir):
            for fn in fs:
                if fn.endswith(".md"):
                    done_ids.add(fn[:-3])
    stale = []
    wait_dir = os.path.join(q_root, "대기")
    if os.path.isdir(wait_dir):
        for fn in os.listdir(wait_dir):
            if not fn.endswith(".md"):
                continue
            try:
                head = open(os.path.join(wait_dir, fn), encoding="utf-8", errors="ignore").read(1500)
            except OSError:
                continue
            m = re.search(r"^children:\s*\[([^\]]+)\]", head, re.M)
            if not m:
                continue
            kids = [x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip()]
            if kids and all(any(d.startswith(k) for d in done_ids) for k in kids):
                stale.append(fn)
    st_path = os.path.expanduser("~/.hermes/state/stale_parents.json")
    try:
        os.makedirs(os.path.dirname(st_path), exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "stale_parents": stale}, f, ensure_ascii=False, indent=1)
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"name": "r45_parent_auto_close", "field": "큐·부하", "ok": len(stale) == 0,
            "summary": f"미마감 부모 {len(stale)}건", "detail": stale[:10]}



def r52_queue_ready_ratio(apply=False):
    """0토큰: 대기/ 내 ready=true 비율 및 메타 누락 집계 (QUEUE_READY_STATS=0 즉시 OFF)."""
    if os.getenv("QUEUE_READY_STATS", "1") != "1":
        return {"name": "r52_queue_ready_ratio", "field": "큐·부하", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, re, time
    wdir = os.path.expanduser("~/.hermes/local_queue/백로그_큐/대기")
    total = ready_t = ready_f = no_owner = 0
    if os.path.isdir(wdir):
        for fn in os.listdir(wdir):
            if not fn.endswith(".md"):
                continue
            total += 1
            try:
                head = open(os.path.join(wdir, fn), encoding="utf-8", errors="ignore").read(900)
            except OSError:
                continue
            if re.search(r'^ready:\s*"?true"?', head, re.M | re.I):
                ready_t += 1
            else:
                ready_f += 1
            if not re.search(r'^owner:\s*\S+', head, re.M):
                no_owner += 1
    st_path = os.path.expanduser("~/.hermes/state/queue_ready_stats.json")
    try:
        os.makedirs(os.path.dirname(st_path), exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": total, "ready_true": ready_t, "ready_false": ready_f, "no_owner": no_owner}, f, ensure_ascii=False, indent=1)
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"name": "r52_queue_ready_ratio", "field": "큐·부하", "ok": True,
            "summary": f"대기={total} (ready={ready_t}, hold/dep={ready_f}, owner없음={no_owner})", "detail": []}



def r54_loop1_zero_promote(apply=False, qroot=None, advisory_path=None, state_path=None):
    """261220-LOOP1: zero_candidate 자동태그 + 일3건 상한 자문회송 + 일꾼 오늘 집계."""
    name = "r54_loop1_zero_promote"
    if os.environ.get("ZERO_PROMOTE_HOOK") == "0" or \
            os.environ.get("CLOSED_LOOP_AUTOPUSH") == "0":
        return {"name": name, "field": "큐", "ok": True,
                "summary": "ZERO_PROMOTE_HOOK=0 — 태그·회송 꺼짐(롤백)", "detail": []}
    root = pathlib.Path(qroot or QROOT)
    wait_dir = root / "대기"
    candidates, tagged = [], 0
    if wait_dir.is_dir():
        for p in sorted(wait_dir.glob("*.md")):
            if p.name.startswith("._") or ".bak" in p.name:
                continue
            try:
                st = p.stat()
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            title = _fm_get(text, "title") or p.stem
            if not zero_candidate_for(title):
                continue
            tid = _fm_get(text, "id") or p.stem
            try:
                prio = int(float(_fm_get(text, "priority") or _fm_get(text, "prio") or 9))
            except ValueError:
                prio = 9
            candidates.append({"id": tid, "title": title, "prio": prio,
                               "path": p, "text": text, "mtime": st.st_mtime,
                               "return_count": _fm_get(text, "return_count")})
    if apply:
        for c in candidates:
            if tagged >= 30 or "zero_candidate:" in c["text"][:4000]:
                continue
            # 선점 등으로 파일이 바뀌었으면 건드리지 않는다
            try:
                if not c["path"].exists() or c["path"].stat().st_mtime != c["mtime"]:
                    continue
                if re.search(r"(?m)^id:", c["text"]):
                    new = re.sub(r"(?m)^(id:.*)$", r'\1\nzero_candidate: "true"',
                                 c["text"], count=1)
                elif c["text"].startswith("---"):
                    new = c["text"].replace("---", '---\nzero_candidate: "true"', 1)
                else:
                    continue
                c["path"].write_text(new, encoding="utf-8")
                tagged += 1
            except OSError:
                continue
    # 자문 회송은 신호 있는 후보만 (반복·실패·반납2회+) — 일반 후보로 대기함 폭주 방지
    signals = []
    for c in sorted(candidates, key=lambda x: x["prio"]):
        low = c["title"].lower()
        if any(k in low for k in _LOOP1_PRIVATE):
            continue
        try:
            rc = int(float(c["return_count"] or 0))
        except ValueError:
            rc = 0
        if rc >= 2 or any(k in low for k in _LOOP1_SIGNAL):
            signals.append({"sig": "loop1:%s" % c["id"],
                            "title": "[원형폐루프] %s (%s)" % (c["title"][:100], c["id"]),
                            "body": "zero_candidate 신호 티켓 — 0토큰 승격/구조 자문 요청. "
                                    "반납 %d회." % rc})
    pushed = _advisory_push_capped(signals, advisory_path, state_path) if apply else 0
    stats = worker_stats_today(qroot)
    top = ", ".join("%s %d" % kv for kv in list(stats["by_worker"].items())[:5])
    return {"name": name, "field": "큐", "ok": True,
            "summary": "zero_candidate %d건(태그 %d) · 자문회송 %d/일3건 · "
                       "오늘 완료 %d건%s" % (len(candidates), tagged, pushed,
                                             stats["total"],
                                             (" (" + top + ")") if top else ""),
            "detail": [c["id"] for c in candidates[:10]]}



def r55_rework_loop_breaker(apply=False):
    """반송 3회+ 또는 명시적 auth_required+401 티켓을 자동 감지(--apply 시 보류/ 격리)."""
    name = "r55_rework_loop_breaker"
    if os.getenv("R55_REWORK_BREAKER", "1") == "0":
        return {"name": name, "field": "폐루프", "ok": True, "summary": "OFF(ENV)", "detail": []}
    q = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
    w, h = q / "대기", q / "보류"
    hits = []
    moved = 0
    for f in sorted(w.glob("*.md")):
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        head = txt[:2500]
        m_rc = re.search(r"^(?:rework_count|return_count):\s*(\d+)", head, re.M)
        rc = int(m_rc.group(1)) if m_rc else 0
        auth_req = bool(re.search(r"^auth_required:\s*(?:true|1|yes)", head, re.M | re.I))
        ext_401 = bool(re.search(r"^external_401:\s*(?:true|1|yes)", head, re.M | re.I))
        is_401 = ext_401 or (auth_req and bool(re.search(r"401|errorCode 0004|재로그인", head)))
        if rc >= 3 or is_401:
            reason = f"반송 {rc}회" if rc >= 3 else "외부인증 401 대기"
            hits.append(f"{f.name} ({reason})")
            if apply:
                h.mkdir(parents=True, exist_ok=True)
                try:
                    if "보류 격리]" not in txt:
                        f.write_text(txt + f"\n\n- [r55 자동 보류 격리] {reason}\n", encoding="utf-8")
                    os.replace(f, h / f.name)
                    moved += 1
                except OSError:
                    pass
    return {
        "name": name, "field": "폐루프", "ok": len(hits) == 0 or (apply and moved == len(hits)),
        "summary": f"헛도는 티켓 {len(hits)}건" + (f" (격리 {moved}건)" if apply else " (드라이런)"),
        "detail": hits[:10],
    }



def r56_lesson_quality_gate(apply=False):
    """최근 24시간 완료 티켓의 교훈·검증 충실도 점검(빈 껍데기 완료 조기 감지)."""
    name = "r56_lesson_quality_gate"
    if os.getenv("R56_LESSON_GATE", "1") == "0":
        return {"name": name, "field": "폐루프", "ok": True, "summary": "OFF(ENV)", "detail": []}
    done_root = pathlib.Path.home() / ".hermes/local_queue/백로그_큐/완료"
    cutoff = time.time() - 86400
    total = 0
    weak = []
    if done_root.exists():
        files = []
        for p in done_root.rglob("*.md"):
            try:
                mt = p.stat().st_mtime
                if mt >= cutoff:
                    files.append((mt, p))
            except OSError:
                continue
        files.sort(reverse=True)
        for _, p in files[:150]:
            total += 1
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            has_lesson = bool(re.search(r"교훈|재발방지|원인|근본", txt))
            has_verify = bool(re.search(r"검증|PASS|HTTP\s*200|실측|확인|완료 기록", txt))
            if not (has_lesson or has_verify) or len(txt.strip()) < 160:
                weak.append(p.name)
    ratio = (len(weak) / total * 100.0) if total else 0.0
    return {
        "name": name, "field": "폐루프", "ok": total == 0 or ratio < 40.0,
        "summary": f"최근24h 완료 {total}건 중 검증·교훈 빈약 {len(weak)}건 ({ratio:.0f}%)",
        "detail": weak[:10],
    }



def r57_recurrence_7d_probe(apply=False):
    """7일 내 해결/보류된 동일 이슈·시그니처가 대기/로 재유입됐는지 탐지."""
    name = "r57_recurrence_7d_probe"
    if os.getenv("R57_RECURRENCE_7D", "1") == "0":
        return {"name": name, "field": "폐루프", "ok": True, "summary": "OFF(ENV)", "detail": []}
    q = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
    w, h = q / "대기", q / "보류"
    hold_names = {f.stem.lower() for f in h.glob("*.md")} if h.exists() else set()
    state_dir = pathlib.Path.home() / ".hermes/state"
    five_why_sigs = set()
    cutoff = time.time() - 7 * 86400
    if state_dir.exists():
        for p in state_dir.glob("five_why*.json"):
            try:
                if p.stat().st_mtime >= cutoff:
                    d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
                    for k in (d.get("ticket_id"), d.get("signature")):
                        if k:
                            five_why_sigs.add(str(k).lower())
            except Exception:
                continue
    dups = []
    if w.exists():
        for f in w.glob("*.md"):
            stem = f.stem.lower()
            if stem in hold_names:
                dups.append(f"보류중복:{f.name}")
            elif any(s and s in stem for s in five_why_sigs):
                dups.append(f"7일재발:{f.name}")
    return {
        "name": name, "field": "폐루프", "ok": len(dups) == 0,
        "summary": f"7일 재발/보류중복 {len(dups)}건 (5-Why 기준 {len(five_why_sigs)}개)",
        "detail": dups[:10],
    }



def r58_dynamic_cap_sync(apply=False):
    """대기량·24h처리량·부하로 동적 일일 상한을 계산해 영수증(dynamic_cap.json)에 갱신."""
    name = "r58_dynamic_cap_sync"
    if os.getenv("R58_DYN_CAP", "1") == "0":
        return {"name": name, "field": "폐루프", "ok": True, "summary": "OFF(ENV)", "detail": []}
    lib_dir = str(pathlib.Path.home() / ".hermes/shared/lib")
    if lib_dir not in sys.path:
        sys.path.insert(0, lib_dir)
    q = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
    wait_cnt = qdb_query.count_status("대기", q) if (q / "대기").exists() else 0
    done_root = q / "완료"
    cutoff = time.time() - 86400
    done_24h = 0
    if done_root.exists():
        for p in done_root.rglob("*.md"):
            try:
                if p.stat().st_mtime >= cutoff:
                    done_24h += 1
            except OSError:
                continue
    load1 = round(os.getloadavg()[0], 2)
    try:
        import slim_gates as _sg
        caps = _sg.dynamic_daily_caps(wait_cnt, done_24h, load1=load1)
    except Exception as e:
        return {"name": name, "field": "폐루프", "ok": False, "summary": f"slim_gates 오류: {e}", "detail": []}
    sup_p = pathlib.Path.home() / ".hermes/state/auto_suppressed.jsonl"
    sup_24h = 0
    if sup_p.exists():
        for line in sup_p.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]:
            if line.strip():
                sup_24h += 1
    _reg = _core.n100_load_regulator(load1=load1, base_workers=caps.get("auto", 10))
    payload = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "wait_cnt": wait_cnt, "done_24h": done_24h, "load1": load1,
        "caps": caps, "suppressed_recent": sup_24h,
        "n100_regulator": _reg,
    }
    rcpt = pathlib.Path.home() / ".hermes/state/receipts/dynamic_cap.json"
    if apply:
        try:
            rcpt.parent.mkdir(parents=True, exist_ok=True)
            rcpt.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    return {
        "name": name, "field": "폐루프", "ok": True,
        "summary": f"대기 {wait_cnt} · 24h완료 {done_24h} · 부하 {load1} -> 상한 {caps} · 차단누적 {sup_24h}",
        "detail": [],
    }



def _live_naver_ssot_ok():
    """실시간 네이버 인증 SSOT 상태 확인 (auth_health.json 우선, naver_cookies.json 보조)."""
    hh = pathlib.Path.home() / ".hermes"
    ah_p = hh / "state/auth_health.json"
    if ah_p.is_file():
        try:
            ah = json.loads(ah_p.read_text(encoding="utf-8"))
            st = str(ah.get("naver_status") or "")
            if st == "EXPIRED_401":
                return False
            if st == "OK_NO_RECENT_401":
                return True
        except Exception:
            pass
    ck_p = hh / "secrets/naver_cookies.json"
    return ck_p.is_file() and ck_p.stat().st_size > 100


def _classify_hold_reason(blocked_reason, live_naver_ok=None):
    """ZERO_FP_GUARD_V1: blocked_reason 구조화 분류 (ZERO_FP_GUARD_V1=0 시 기존 키워드 복귀)."""
    br = str(blocked_reason or "").strip().strip('"').strip("'")
    if os.getenv("ZERO_FP_GUARD_V1", "1") == "0":
        if any(k in br for k in ("승인", "401", "로그인", "결재", "재인증")):
            return "legacy_auth"
        return "legacy_other"
    if not br:
        return "hold_no_reason"
    br_low = br.lower()
    if "반납" in br or "회수" in br or "return_count" in br_low:
        return "hold_pingpong"
    if "승인" in br or "결재" in br or "approval" in br_low:
        return "real_approval_needed"
    if any(k in br_low for k in ("401", "재로그인", "로그인", "재인증", "errorcode 0004", "needs_login")):
        if live_naver_ok is None:
            live_naver_ok = _live_naver_ssot_ok()
        if live_naver_ok and ("naver" in br_low or "네이버" in br):
            return "auth_recovered"
        return "real_auth_needed"
    return "hold_other"


def r59_hold_recovery_watch(apply=False):
    """보류/에 48시간 이상 방치된 건·해제 조건 확인(보류 썩음 방지)."""
    name = "r59_hold_recovery_watch"
    if os.getenv("R59_HOLD_WATCH", "1") == "0":
        return {"name": name, "field": "폐루프", "ok": True, "summary": "OFF(ENV)", "detail": []}
    h = pathlib.Path.home() / ".hermes/local_queue/백로그_큐/보류"
    now = time.time()
    total = 0
    stale = []
    auth_wait = 0
    live_naver_ok = _live_naver_ssot_ok()
    if h.exists():
        for f in sorted(h.glob("*.md")):
            total += 1
            try:
                mt = f.stat().st_mtime
                txt = f.read_text(encoding="utf-8", errors="ignore")[:2500]
            except OSError:
                continue
            _fm = txt.split("---", 2)[1] if txt.startswith("---") and txt.count("---") >= 2 else ""
            _br = ""
            for _fl in _fm.splitlines():
                if _fl.startswith("blocked_reason:"):
                    _br = _fl.split(":", 1)[1].strip()
                    break
            _cls = _classify_hold_reason(_br, live_naver_ok=live_naver_ok)
            if os.getenv("ZERO_FP_GUARD_V1", "1") == "0":
                if any(k in _br for k in ("401", "재로그인", "로그인", "재인증")):
                    auth_wait += 1
            elif _cls == "real_auth_needed":
                auth_wait += 1
            if (now - mt) >= 48 * 3600:
                stale.append(f"{f.name} ({int((now - mt)//3600)}h)")
    return {
        "name": name, "field": "폐루프", "ok": len(stale) == 0,
        "summary": f"보류 {total}건 (48h+ 방치 {len(stale)}건 · 재로그인대기 {auth_wait}건)",
        "detail": stale[:10],
    }



def r64_cron_queue_hub(apply=False):
    """crontab에서 흡수한 큐·가드 9종 통합 직렬 실행(CRON_QUEUE_HUB_V1=0 롤백, 0토큰)."""
    name = "r64_cron_queue_hub"
    if os.getenv("CRON_QUEUE_HUB_V1", "1") == "0":
        return {"name": name, "field": "큐통합", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, time as _t
    hh = pathlib.Path.home() / ".hermes"
    sc = hh / "scripts"
    rcpt_dir = hh / "state/receipts"
    rcpt_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    hm = now.hour * 100 + now.minute
    day = now.strftime("%Y%m%d")
    slot15 = f"{day}_{now.hour}_{now.minute // 15}"
    slot30 = f"{day}_{now.hour}_{now.minute // 30}"

    jobs_15 = [("dep_unlock", [sys.executable, str(sc / "dep_unlock.py")]),
               ("queue_leak_check", [sys.executable, str(sc / "queue_leak_check.py")])]
    jobs_30 = [("backpressure_guard", [sys.executable, str(sc / "backpressure_guard.py")]),
               ("auto_coord", [sys.executable, str(sc / "auto_coord.py")])]
    jobs_day = [("wait_audit", [sys.executable, str(sc / "wait_audit.py"), "--no-alert"]),
                ("dup_merge_exec", [sys.executable, str(sc / "dup_merge_exec.py"), "--apply"]),
                ("stale_ticket_report", [sys.executable, str(sc / "stale_ticket_report.py"), "--no-send"]),
                ("header_status_normalize", [sys.executable, str(sc / "header_status_normalize.py"), "--apply"]),
                ("lane_typo_check", [sys.executable, str(sc / "lane_typo_check.py"), "--apply"])]

    plan = [
        ("c15", True, slot15, jobs_15),
        ("c30", True, slot30, jobs_30),
        ("cday", 900 <= hm <= 945, day, jobs_day),
    ]
    ran = []
    if apply:
        sys.path.insert(0, str(hh / "shared/lib"))
        from slim_gates import run_hub_job
        for grp, win, key, jlist in plan:
            if not win:
                continue
            sp = rcpt_dir / f"r64_stamp_{grp}.txt"
            if sp.exists() and sp.read_text(encoding="utf-8").strip() == key:
                continue
            sp.write_text(key, encoding="utf-8")
            results = []
            for jn, argv in jlist:
                rc, tail = run_hub_job(jn, argv, timeout_s=60, cwd=str(hh))
                results.append({"name": jn, "rc": rc, "tail": tail})
            (rcpt_dir / f"hub_r64_{grp}.json").write_text(
                json.dumps({"ts": now.isoformat(timespec="seconds"), "group": grp, "rc": 0 if all(r["rc"] in (0, 2) for r in results) else 2, "results": results}, ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
            ran.append(grp)
    return {
        "name": name, "field": "큐통합", "ok": True,
        "summary": f"기동 {ran}" if ran else "현재 슬롯 완료 대기 (흡수 9종)",
        "detail": ran,
    }


def r67_push_hold_prop_digest(apply=False):
    """보류·제안함 파일명·방치일만 요약해 제미나이_함 자동 Push(R67_DIGEST_PUSH_V1=0 롤백, 0토큰)."""
    name = "r67_push_hold_prop_digest"
    if os.getenv("R67_DIGEST_PUSH_V1", "1") == "0":
        return {"name": name, "field": "자동자문", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import hashlib, re as _re, time as _t
    hh = pathlib.Path.home() / ".hermes"
    qroot = hh / "local_queue/백로그_큐"
    secret_re = _re.compile(r"(token|secret|password|cookie|급여|명세)", _re.I)
    lines = [f"# HOLD_PROP_DIGEST ({_t.strftime('%Y-%m-%d %H:%M KST')})"]
    for sub in ("보류", "제안함"):
        d = qroot / sub
        files = sorted(d.glob("*.md")) if d.exists() else []
        lines.append(f"\n## {sub} ({len(files)}건)")
        for f in files[:60]:
            age_d = int((_t.time() - f.stat().st_mtime) / 86400)
            fn = "[MASKED]" if secret_re.search(f.name) else f.name
            lines.append(f"- {fn} ({age_d}d)")
    body = "\n".join(lines)[:8000]
    sig = hashlib.sha1("\n".join(lines[1:]).encode("utf-8")).hexdigest()[:16]
    sig_f = hh / "state/.r67_digest_sha1"
    if sig_f.exists() and sig_f.read_text(encoding="utf-8").strip() == sig:
        return {"name": name, "field": "자동자문", "ok": True, "summary": f"변동없음 (sha={sig[:8]})", "detail": []}
    if not apply:
        return {"name": name, "field": "자동자문", "ok": True, "summary": f"변경감지(dry-run, sha={sig[:8]})", "detail": []}
    out = hh / "state/HOLD_PROP_DIGEST.md"
    out.write_text(body, encoding="utf-8")
    remote = os.getenv("R67_REMOTE", "jiwoo:제미나이_함/HOLD_PROP_DIGEST.md")
    cp = subprocess.run(["rclone", "copyto", str(out), remote, "--timeout", "15s"], capture_output=True, text=True, timeout=25)
    if cp.returncode == 0:
        sig_f.write_text(sig, encoding="utf-8")
    return {
        "name": name, "field": "자동자문", "ok": cp.returncode == 0,
        "summary": f"Push 완료(rc={cp.returncode}, {len(body)}B, sha={sig[:8]})",
        "detail": [] if cp.returncode == 0 else [cp.stderr.strip()[:100]],
    }


def r69_sweep_open_asks(apply=False):
    if os.getenv("HIVE_REPLY_V1", "1") != "1":
        return {"ok": True, "skipped": "HIVE_REPLY_V1=0"}
    import glob, re, subprocess
    base = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
    done_ids = set()
    for p in glob.glob(f"{base}/완료/*.md"):
        m = re.search(r"([A-Z]{2,8}-\d{2,4}[A-Z0-9-]*|\d{6}-[A-Z0-9-]+)", os.path.basename(p))
        if m:
            done_ids.add(m.group(1))
    tb = os.path.expanduser("~/.hermes/scripts/team_bus.py")
    out = subprocess.check_output(["python3", tb, "asks"], text=True, timeout=5, errors="ignore")
    closed = 0
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            it = json.loads(line)
        except Exception:
            continue
        if it.get("status") == "open" and str(it.get("ticket") or "") in done_ids:
            if apply:
                subprocess.run(["python3", tb, "reply", it["id"], f"[자동마감] 티켓({it['ticket']}) 완료", "--from", "zr_queue"], capture_output=True, timeout=60)
            closed += 1
    return {"ok": True, "closed_done": closed, "apply": apply}


def r70_hourly_attendance_check(apply=False):
    try:
        import datetime as _dt, json as _js
        _pe_j = os.path.expanduser("~/.hermes/data/public_events/latest.json")
        _td = _dt.date.today().isoformat()
        if not (os.path.exists(_pe_j) and _js.load(open(_pe_j, encoding="utf-8")).get("date") == _td):
            subprocess.run(["python3", os.path.expanduser("~/.hermes/scripts/public_event_watch.py")], capture_output=True, text=True, timeout=20)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    if os.getenv("HOURLY_ATTENDANCE_V1", "1") != "1":
        return {"ok": True, "skipped": "HOURLY_ATTENDANCE_V1=0"}
    import json, subprocess, time, urllib.request
    req = urllib.request.Request(
        "http://127.0.0.1:8088/ask",
        data=json.dumps({"q": "출석"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    res = json.loads(urllib.request.urlopen(req, timeout=3).read().decode())
    facts = res.get("facts") or []
    quota_cnt = sum(1 for f in facts if f.get("quota_dead"))
    alive_cnt = sum(1 for f in facts if f.get("pid_alive"))
    fake_names = [f.get("agent") for f in facts if not f.get("pid_alive") and f.get("status") == "working"]
    auto_cleaned = []
    if apply and fake_names:
        now = time.time()
        for nm in fake_names:
            wp = os.path.expanduser(f"~/.hermes/worker_status/{nm}.json")
            if os.path.isfile(wp) and (now - os.path.getmtime(wp)) >= 600:
                try:
                    d = json.loads(open(wp, encoding="utf-8").read())
                    d["status"] = "idle"
                    d["note"] = "r70_auto_idle_10m_dead"
                    open(wp, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=2))
                    auto_cleaned.append(nm)
                except Exception as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
    quota_names = sorted(str(f.get("agent")) for f in facts if f.get("quota_dead"))
    fake_left = sorted(n for n in fake_names if n not in auto_cleaned)
    issues = [f"{n}:한도초과" for n in quota_names] + [f"{n}:가짜working" for n in fake_left]
    if not res.get("ok"):
        issues.append("출석조회실패")
    sig = ",".join(sorted(issues))
    st_p = os.path.expanduser("~/.hermes/state/hourly_attendance.json")
    prev = {}
    if os.path.isfile(st_p):
        try:
            prev = json.loads(open(st_p, encoding="utf-8").read())
        except Exception:
            prev = {}
    prev_sig = prev.get("sig", "")
    prev_alert = bool(prev.get("alert_needed"))
    last_alert_ts = int(prev.get("last_alert_ts") or 0)
    now_ts = int(time.time())
    alert = bool(issues)
    if sig != prev_sig and (alert or prev_alert):
        changed_alert, alert_kind = True, ("상태변화" if alert else "복구")
    elif alert and sig == prev_sig and last_alert_ts and (now_ts - last_alert_ts) >= 21600:
        changed_alert, alert_kind = True, "6시간지속"
    else:
        changed_alert, alert_kind = False, "같은상태억제"
    if changed_alert:
        last_alert_ts = now_ts
    out = {
        "ok": True,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "quota_dead_cnt": quota_cnt,
        "alive_cnt": alive_cnt,
        "fake_working_cnt": len(fake_names),
        "auto_cleaned": auto_cleaned,
        "alert_needed": alert,
        "changed_alert": changed_alert,
        "alert_kind": alert_kind,
        "last_alert_ts": last_alert_ts,
        "sig": sig,
        "summary": res.get("reply", ""),
    }
    if apply:
        open(st_p, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
        if changed_alert:
            subprocess.run(
                ["python3", os.path.expanduser("~/.hermes/scripts/team_bus.py"), "send", "#긴급비상",
                 f"[매시간 출석 {alert_kind}] {out['summary']} (자동정리={auto_cleaned})", "--from", "zr_queue", "--kind", "info"],
                capture_output=True, timeout=4
            )
    return out


def r71_collect_complaints(apply=False):
    """공유/불만함 0토큰 수거: sha1 중복 병합, 요약은 일 최대 3건만 (COMPLAINTS_COLLECT_V1=0 롤백)."""
    if os.getenv("COMPLAINTS_COLLECT_V1", "1") != "1" or os.getenv("COMPLAINT_TRIAGE_V1", "1") != "1":
        return {"ok": True, "skipped": "COMPLAINTS_COLLECT_V1=0"}
    import glob, hashlib, time
    cdir = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/불만함"
    if not os.path.isdir(cdir):
        return {"ok": True, "count": 0, "unique_count": 0, "merged_count": 0}
    groups = {}
    total = 0
    for p in sorted(glob.glob(os.path.join(cdir, "*.md"))):
        bn = os.path.basename(p)
        if bn in ("README_작성규칙.md", "수집요약.md"):
            continue
        txt = open(p, encoding="utf-8", errors="ignore").read().strip()
        total += 1
        h = hashlib.sha1(re.sub(r"\s+|\d+", "", txt[:200]).encode("utf-8")).hexdigest()[:12]
        g = groups.setdefault(h, {"count": 0, "file": bn, "snip": txt[:220].replace("\n", " ")})
        g["count"] += 1
    top3 = sorted(groups.values(), key=lambda g: -g["count"])[:3]
    auto_p0_created = []
    if apply and groups:
        out_p = os.path.join(cdir, "수집요약.md")
        lines = [f"# 불만함 0토큰 수집 요약 ({time.strftime('%Y-%m-%d %H:%M')}) · 전체 {total}건 · 중복병합 뒤 {len(groups)}건 · 일 최대 3건\n"]
        for g in top3:
            lines.append(f"- **{g['file']}** (같은 내용 {g['count']}건): {g['snip']}")
        open(out_p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        if os.getenv("ARCH_5Y_34_V1", "1") != "0":
            issued_p = os.path.expanduser("~/.hermes/state/complaint_p0_issued.json")
            try:
                issued = json.loads(open(issued_p, encoding="utf-8").read()) if os.path.exists(issued_p) else {}
            except Exception:
                issued = {}
            qb_py = os.path.expanduser("~/.hermes/scripts/queue_board.py")
            changed_issued = False
            for h_key, g in groups.items():
                if g["count"] >= 2 and h_key not in issued:
                    p0_title = f"[불만함 2회 누적] {g['file'][:45]} 자동 P0"
                    p0_body = f"불만함 동일 사안 {g['count']}회 누적(sha1={h_key}).\n요약: {g['snip']}"
                    try:
                        r = subprocess.run(
                            [sys.executable, qb_py, "add", "--title", p0_title,
                             "--priority", "1", "--owner", "any", "--content", p0_body,
                             "--source", "r71_collect_complaints"],
                            capture_output=True, text=True, timeout=20,
                        )
                        if r.returncode == 0:
                            issued[h_key] = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "file": g["file"], "count": g["count"]}
                            auto_p0_created.append(g["file"])
                            changed_issued = True
                    except Exception:
                        pass
            if changed_issued:
                try:
                    os.makedirs(os.path.dirname(issued_p), exist_ok=True)
                    tmp_ip = issued_p + ".tmp"
                    open(tmp_ip, "w", encoding="utf-8").write(json.dumps(issued, ensure_ascii=False, indent=2))
                    os.replace(tmp_ip, issued_p)
                except OSError as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"ok": True, "count": total, "unique_count": len(groups),
            "merged_count": total - len(groups), "top3": [g["file"] for g in top3],
            "auto_p0_created": auto_p0_created}


def r72_hourly_work_chat_settlement(apply=False):
    if os.getenv("HOURLY_SETTLEMENT_V1", "1") != "1":
        return {"ok": True, "skipped": "HOURLY_SETTLEMENT_V1=0"}
    import glob, json, time
    now = time.time()
    done_dir = os.path.expanduser("~/.hermes/local_queue/백로그_큐/완료")
    recent_done = [
        os.path.basename(p) for p in glob.glob(os.path.join(done_dir, "*.md"))
        if (now - os.path.getmtime(p)) <= 3600
    ]
    tb_log = os.path.expanduser("~/.hermes/local_queue/team_bus.jsonl")
    bus_cnt = 0
    last_topics = []
    if os.path.isfile(tb_log):
        for ln in open(tb_log, encoding="utf-8", errors="ignore").read().splitlines()[-80:]:
            bus_cnt += 1
            try:
                d = json.loads(ln)
                s = (d.get("summary") or d.get("text") or "")[:70]
                if s:
                    last_topics.append(f"{d.get('from', '?')}: {s}")
            except Exception:
                pass
    sdir = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/시간별_정산"
    if apply:
        os.makedirs(sdir, exist_ok=True)
        day_p = os.path.join(sdir, time.strftime("%Y-%m-%d") + ".md")
        block = (
            f"\n## {time.strftime('%H:%M')} 정산 (0토큰)\n"
            f"- 최근 1시간 완료 티켓({len(recent_done)}건): {', '.join(recent_done[:8]) or '없음'}\n"
            f"- 최근 버스 교신: {bus_cnt}줄\n"
            + "".join(f"  - {t}\n" for t in last_topics[-4:])
        )
        open(day_p, "a", encoding="utf-8").write(block)
    return {"ok": True, "recent_done": len(recent_done), "bus_checked": bus_cnt}


import re as _re  # 261223-CORE-026
# ===== 261223-CORE-026: 보류 0토큰 TTL 해소(HOLD_SWEEP_V1) · 유령락 TTL · 입구 오탐 방지 =====
_HOLD_SWEEP_KEEP = ("승인", "401", "로그인", "결재", "재인증", "지우님", "반납", "회수", "선행", "재개시각")


def _fm_add_key(txt, key, val):
    """frontmatter 에 key: val 한 줄을 없으면 더한다."""
    if not txt.startswith("---"):
        return txt
    parts = txt.split("---", 2)
    if len(parts) < 3:
        return txt
    head = parts[1]
    if _re.search(r"^%s:" % _re.escape(key), head, _re.M):
        return txt
    head = head.rstrip("\n") + "\n%s: %s\n" % (key, val)
    return "---" + head + "---" + parts[2]


def _fm_set_key(txt, key, val):
    if not txt.startswith("---"):
        return txt
    parts = txt.split("---", 2)
    if len(parts) < 3:
        return txt
    head = parts[1]
    if _re.search(r"^%s:" % _re.escape(key), head, _re.M):
        head = _re.sub(r"^%s:.*$" % _re.escape(key), "%s: %s" % (key, val), head, count=1, flags=_re.M)
    else:
        head = head.rstrip("\n") + "\n%s: %s\n" % (key, val)
    return "---" + head + "---" + parts[2]


def _hold_dep_ids(txt):
    fm = txt.split("---", 2)[1] if txt.startswith("---") and txt.count("---") >= 2 else txt[:2000]
    keys = ("depends_on", "blocked_by") if os.getenv("ETA_DEP_V1", "1") != "0" else ("depends_on",)
    ids = []
    for k in keys:
        m = _re.search(rf"^{k}:\s*(.+)$", fm, _re.M)
        if m:
            for x in _re.findall(r"\d{6}-[A-Za-z0-9-]+", m.group(1)):
                lx = x.lower()
                if lx not in ids:
                    ids.append(lx)
    return ids


def _hold_sweep_v1(q, hd, wd, done_ids, now_t, apply=False, bak_dir=None, ttl_hours=72):
    """HOLD_SWEEP_V1: 보류 자동 분류 — 선행완료 즉시 대기 승격, 72시간+ 방치 무삭제 침전(delete=0)."""
    if os.getenv("HOLD_SWEEP_V1", "1") == "0":
        return {"enabled": False, "promoted": 0, "archived": 0, "kept": 0}
    stats = {"enabled": True, "promoted": 0, "archived": 0, "kept": 0}
    cutoff = ttl_hours * 3600
    bak = bak_dir or (pathlib.Path.home() / ".hermes/archive/bak_2026-12/auto_hygiene")
    exp_dir = hd / "archive" / "expired"
    dep_dir = hd / "선행대기"
    intake_dir = hd / "입구우회"

    def _backup(p):
        if apply and bak is not None:
            bak.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(p, bak / p.name)
            except Exception:
                pass

    def _move_to_wait(p, txt):
        _backup(p)
        _new = _fm_set_key(txt, "status", '"대기"')
        _new = _fm_set_key(_new, "ready", "true")
        _new = _fm_set_key(_new, "blocked_reason", '""')
        if os.getenv("ETA_DEP_V1", "1") != "0" and _re.search(r"^blocked_by:", _new[:2500], _re.M):
            _new = _fm_set_key(_new, "blocked_by", '""')
        if apply:
            wd.mkdir(parents=True, exist_ok=True)
            (wd / p.name).write_text(_new, encoding="utf-8")
            p.unlink()

    def _archive(p):
        _backup(p)
        if apply:
            exp_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(exp_dir / p.name))

    done_ids_lower = {str(x).lower() for x in done_ids}

    # 1) 보류/선행대기: 선행 전부 완료 -> 대기 승격
    if dep_dir.exists():
        for p in sorted(dep_dir.glob("*.md")):
            if ".bak" in p.name:
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            deps = _hold_dep_ids(txt)
            rc_m = _re.search(r"^return_count:\s*(\d+)", txt[:2000], _re.M)
            rc = int(rc_m.group(1)) if rc_m else 0
            om = _re.search(r"^owner:\s*\"?([^\"\n]*)", txt[:2000], _re.M)
            own = (om.group(1).strip().lower() if om else "")
            if deps and all(d in done_ids_lower for d in deps) and not (rc >= 2 and own in ("", "any")):
                _move_to_wait(p, txt)
                stats["promoted"] += 1
            elif (now_t - p.stat().st_mtime) > cutoff and not any(k in txt for k in _HOLD_SWEEP_KEEP):
                _archive(p)
                stats["archived"] += 1
            else:
                stats["kept"] += 1

    # 2) 보류 뿌리: 선행완료 승격 / 72h+ 승인·로그인 외 침전
    for p in sorted(hd.glob("*.md")):
        if ".bak" in p.name or p.name.startswith("."):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        deps = _hold_dep_ids(txt)
        if deps and all(d in done_ids_lower for d in deps) and "반납" not in txt[:2000]:
            _move_to_wait(p, txt)
            stats["promoted"] += 1
            continue
        age = now_t - p.stat().st_mtime
        if age > cutoff and not any(k in txt for k in _HOLD_SWEEP_KEEP):
            _archive(p)
            stats["archived"] += 1
        else:
            stats["kept"] += 1

    # 3) 보류/입구우회: 필수 4키(id,title,project,prio) 있는 정상 티켓은 auto_rescued_v1 서명으로 대기 복귀
    if intake_dir.exists():
        for p in sorted(intake_dir.glob("*.md")):
            if ".bak" in p.name or p.name == "index.md":
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            fm = txt.split("---", 2)[1] if txt.startswith("---") and txt.count("---") >= 2 else ""
            keys_ok = all(_re.search(r"^%s:" % k, fm, _re.M) for k in ("id", "title", "project", "prio"))
            idm = _re.search(r"^id:\s*\"?([^\"\n]+)", fm, _re.M)
            tid = (idm.group(1).strip().lower() if idm else "")
            _rcm = _re.search(r"^return_count:\s*(\d+)", fm, _re.M)  # RL_GUARD_026
            _rcv = int(_rcm.group(1)) if _rcm else 0
            _owm = _re.search(r"^owner:\s*\"?([^\"\n]*)", fm, _re.M)
            _owy = (_owm.group(1).strip().lower() if _owm else "")
            if _rcv >= 2 and _owy in ("", "any"):
                keys_ok = False  # 반납 2회+ any 는 RETURN_LOOP_LOCK — 승격하지 않는다
            if keys_ok and tid and tid not in done_ids and tid not in {x.lower() for x in done_ids}:
                _backup(p)
                _new = _fm_set_key(txt, "status", '"대기"')
                _new = _fm_set_key(_new, "ready", "true")
                _new = _fm_set_key(_new, "blocked_reason", '""')
                _new = _fm_add_key(_new, "source", "auto_rescued_v1")
                if not _re.search(r"^owner:", _new.split("---", 2)[1], _re.M):
                    _new = _fm_add_key(_new, "owner", '"any"')
                _new = _fm_add_key(_new, "intake_warn", '"rescued_from_intake"')
                if apply:
                    wd.mkdir(parents=True, exist_ok=True)
                    (wd / p.name).write_text(_new, encoding="utf-8")
                    p.unlink()
                stats["promoted"] += 1
            elif (now_t - p.stat().st_mtime) > cutoff and not any(k in txt for k in _HOLD_SWEEP_KEEP):
                _archive(p)
                stats["archived"] += 1
            else:
                stats["kept"] += 1
    return stats


def _limit_lock_ttl_sweep(apply=False, now_t=None):
    """LIMIT_LOCK_TTL_V1: limit_locks.json 에서 만료(until_ts/unlock_at 지남) 유령 락 자동 해제."""
    if os.getenv("LIMIT_LOCK_TTL_V1", "1") == "0":
        return 0
    import time as _tll
    lp = pathlib.Path.home() / ".hermes/state/limit_locks.json"
    try:
        if not lp.is_file():
            return 0
        d = json.loads(lp.read_text(encoding="utf-8"))
    except Exception:
        return 0
    if not isinstance(d, dict):
        return 0
    nt = now_t if now_t is not None else _tll.time()
    expired = []
    for who, rec in list(d.items()):
        if not isinstance(rec, dict):
            continue
        until = rec.get("until_ts")
        if until is None:
            until = rec.get("unlock_at")
        try:
            until = float(until or 0)
        except Exception:
            until = 0.0
        if until and until <= nt:
            expired.append(who)
    if expired and apply:
        for who in expired:
            d.pop(who, None)
        try:
            tmp = lp.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, lp)
        except Exception:
            pass
    return len(expired)



def r80_auto_queue_hygiene(apply=False):
    """자동조율 범위: 재개 지난 보류 복귀 + 비표준 앞머리 정규화 + P1 인플레 감지 (AUTO_HYGIENE_V1=0 롤백)."""
    try: _run_complaint_digest_0tok()
    except Exception: pass
    try: _run_unified_pulse_0tok()
    except Exception: pass
    try: _run_kpi_pulse_0tok()
    except Exception: pass
    try: _refresh_shm_cache_0tok()
    except Exception: pass
    try: _refresh_fts5_index_0tok()
    except Exception: pass
    try: _run_auto_discovery_3day_0tok()
    except Exception: pass
    try: _run_advisor_pipe_v2_0tok()
    except Exception: pass
    name = "r80_auto_queue_hygiene"
    if os.getenv("AUTO_HYGIENE_V1", "1") == "0":
        return {"name": name, "field": "자동조율", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import re as _re, shutil
    hh = pathlib.Path.home() / ".hermes"
    q = hh / "local_queue/백로그_큐"
    wd, hd = q / "대기", q / "보류"
    bak = hh / "archive/bak_2026-12/auto_hygiene"
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    rescued = fixed_fm = fixed_owner = bypassed_intake = blocked_dep = 0
    intake_warned = 0
    # done_ids 집합 구축 (선행 미완료 판정용)
    done_ids = set()
    _done_dir = q / "완료"
    if _done_dir.exists():
        for _dp in _done_dir.rglob("*.md"):
            if ".bak" in _dp.name:
                continue
            _dm = _re.search(r"(\d{6}-[A-Za-z0-9-]+)", _dp.stem)
            if _dm:
                done_ids.add(_dm.group(1))
    _intake_epoch = float(os.getenv("INTAKE_GUARD_EPOCH", "1797954600"))
    _intake_dir = hd / "입구우회"
    _dep_dir = hd / "선행대기"
    for p in sorted(hd.glob("*.md")):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        m = _re.search(r'재개시각\s*대기:\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})', txt[:2000])
        if m and m.group(1) <= now_s and "반납" not in txt[:2000]:
            if apply:
                bak.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, bak / p.name)
                for k, v in [("status", '"대기"'), ("ready", "true"), ("owner", '"any"'), ("blocked_reason", '""'), ("hold_reason", '""')]:
                    if _re.search(rf"^{k}:", txt[:2500], _re.M):
                        txt = _re.sub(rf"^{k}:\s*.*$", f"{k}: {v}", txt, count=1, flags=_re.M)
                (wd / p.name).write_text(txt, encoding="utf-8")
                p.unlink()
            rescued += 1
    for p in sorted(wd.glob("*.md")):
        if p.name.startswith(".") or ".bak" in p.name:
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        ls = txt.splitlines(keepends=True)
        # INTAKE_GUARD_V1: queue_board add 서명 없는 신규 파일 -> 보류/입구우회/ 무삭제 이동
        if os.getenv("INTAKE_GUARD_V1", "1") != "0":
            _head_ig = txt[:3000]
            _has_sig = (
                "intake_sig:" in _head_ig
                or "queue_board: 티켓 생성" in txt
                or bool(_re.search(r'^source:\s*"?[^"\n]+', _head_ig, _re.M))
            )
            try:
                _is_new = p.stat().st_mtime >= _intake_epoch
            except OSError:
                _is_new = False
            if (not _has_sig) and _is_new:
                _v2_ok = False
                if os.getenv("INTAKE_GUARD_V2", "1") != "0" and txt.startswith("---") and txt.count("---") >= 2:
                    _fm_ig = txt.split("---", 2)[1]
                    if all(_re.search(r"^%s:" % _k, _fm_ig, _re.M) for _k in ("id", "title", "project", "prio")):
                        _v2_ok = True
                if _v2_ok:
                    if apply and "intake_warn:" not in txt[:3000]:
                        bak.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(p, bak / p.name)
                        _wtxt = _fm_add_key(txt, "intake_warn", '"direct_file"')
                        p.write_text(_wtxt, encoding="utf-8")
                        txt = _wtxt
                        ls = txt.splitlines(keepends=True)
                    intake_warned += 1
                else:
                    if apply:
                        bak.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(p, bak / p.name)
                        _intake_dir.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(p), str(_intake_dir / p.name))
                    bypassed_intake += 1
                    continue
        if not ls or ls[0].strip() != "---":
            if apply:
                bak.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, bak / p.name)
                hdr = f'---\nid: "{p.stem[:28]}"\ntitle: "{p.stem[:60]}"\nstatus: "대기"\nowner: "any"\nprio: 2\nready: true\nfm_fixed: "auto_r80"\n---\n\n'
                p.write_text(hdr + txt, encoding="utf-8")
            fixed_fm += 1
        elif not any(l.strip() == "---" for l in ls[1:200]):
            if apply:
                bak.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, bak / p.name)
                ins = next((i for i in range(1, len(ls)) if not ls[i].strip() or ls[i].lstrip().startswith("#")), len(ls))
                ls.insert(ins, "---\n")
                p.write_text("".join(ls), encoding="utf-8")
            fixed_fm += 1
        else:
            # owner 누락/빈값 -> any 자동 보정
            _fm_end = next((i for i in range(1, min(len(ls), 200)) if ls[i].strip() == "---"), -1)
            if _fm_end > 0:
                _fm_txt = "".join(ls[1:_fm_end])
                _om = _re.search(r'^owner:\s*(.*)$', _fm_txt, _re.M)
                _oval = (_om.group(1).strip().strip('"\'') if _om else "")
                if (not _om) or (_oval.lower() in ("", "none", "null")):
                    if apply:
                        bak.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(p, bak / p.name)
                        if _om:
                            _new_fm = _re.sub(r'^owner:\s*.*$', 'owner: "any"', _fm_txt, count=1, flags=_re.M)
                        else:
                            _new_fm = 'owner: "any"\n' + _fm_txt
                        txt = "---\n" + _new_fm + "".join(ls[_fm_end:])
                        p.write_text(txt, encoding="utf-8")
                        ls = txt.splitlines(keepends=True)
                        _fm_txt = _new_fm
                    fixed_owner += 1
                # 선행 미완료 건 -> 보류/선행대기/ 무삭제 분리
                _dep_keys = ("depends_on", "blocked_by") if os.getenv("ETA_DEP_V1", "1") != "0" else ("depends_on",)
                _dids = []
                for _dk in _dep_keys:
                    _dm = _re.search(rf'^{_dk}:\s*(.+)$', _fm_txt, _re.M)
                    if _dm:
                        _dids.extend(_re.findall(r'\d{6}-[A-Za-z0-9-]+', _dm.group(1)))
                if _dids:
                    _done_l = {x.lower() for x in done_ids}
                    _unmet = [d for d in _dids if d.lower() not in _done_l]
                    if _unmet:
                        if apply:
                            bak.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(p, bak / p.name)
                            _dep_dir.mkdir(parents=True, exist_ok=True)
                            _moved_txt = _re.sub(r'^status:\s*.*$', 'status: "보류"', txt, count=1, flags=_re.M)
                            p.write_text(_moved_txt, encoding="utf-8")
                            shutil.move(str(p), str(_dep_dir / p.name))
                        blocked_dep += 1
                        continue
    # P1_CAP_V1: P1 정원제(최대 15건) 자동 강등 + 보류 7일 3분류 (delete=0)
    import time as _tp1
    p1_rows = []
    for p in sorted(wd.glob("*.md")):
        _t = p.read_text(encoding="utf-8", errors="ignore")[:2000]
        if _re.search(r'^prio:\s*"?(0|1|P0)"?$', _t, _re.M):
            _has_blk = bool(_re.search(r'^blocked_reason:\s*"?[^"\s]', _t, _re.M))
            p1_rows.append((0 if _has_blk else 1, p.stat().st_mtime, p))
    demoted_p1 = 0
    if os.getenv("P1_CAP_V1", "1") != "0" and apply and len(p1_rows) > 15:
        p1_rows.sort(key=lambda r: (r[0], r[1]))
        bak.mkdir(parents=True, exist_ok=True)
        for _pri, _mt, p in p1_rows[: len(p1_rows) - 15]:
            shutil.copyfile(p, bak / p.name)
            _full = p.read_text(encoding="utf-8", errors="ignore")
            _new = _re.sub(r'^(prio:\s*"?(?:0|1|P0)"?)$', 'prio: 2\nwas_prio: 1', _full, count=1, flags=_re.M)
            if _new != _full:
                p.write_text(_new, encoding="utf-8")
                demoted_p1 += 1
    p1_n = len(p1_rows) - demoted_p1
    _now_t = _tp1.time()
    _hh_n = _hs_n = _hd_n = 0
    _live_nv = _live_naver_ssot_ok()
    for _hp in hd.glob("*.md"):
        _ht = _hp.read_text(encoding="utf-8", errors="ignore")[:2000]
        _hfm = _ht.split("---", 2)[1] if _ht.startswith("---") and _ht.count("---") >= 2 else ""
        _bm = _re.search(r'^blocked_reason:\s*(.+)$', _hfm, _re.M)
        _br = _bm.group(1) if _bm else ""
        _hcls = _classify_hold_reason(_br, live_naver_ok=_live_nv)
        if _hcls in ("legacy_auth", "real_approval_needed", "real_auth_needed"):
            _hh_n += 1
        elif (_now_t - _hp.stat().st_mtime) >= 7 * 86400:
            _hs_n += 1
        else:
            _hd_n += 1
    # PROPOSAL_TTL_V1: 제안함 7일 무변경 자동 아카이브(delete=0, 지우/P0/장애/긴급 제외)
    _prop_exp = 0
    if os.getenv("PROPOSAL_TTL_V1", "1") != "0":
        _pd = q / "제안함"
        _arc = hh / f"archive/expired_{datetime.now().strftime('%Y%m')}"
        if _pd.exists():
            for _pf in sorted(_pd.glob("*.md")):
                if any(k in _pf.name for k in ("지우", "P0", "장애", "긴급")):
                    continue
                if (_now_t - _pf.stat().st_mtime) > 7 * 86400:
                    if apply:
                        _arc.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(_pf), str(_arc / _pf.name))
                    _prop_exp += 1
    # 261223-CORE-026: HOLD_SWEEP_V1 · LIMIT_LOCK_TTL_V1
    try:
        _sw = _hold_sweep_v1(q, hd, wd, done_ids, _now_t, apply=apply, bak_dir=bak)
        _ll_n = _limit_lock_ttl_sweep(apply=apply, now_t=_now_t)
    except Exception as _swe:
        _sw = {"enabled": True, "promoted": 0, "archived": 0, "kept": 0, "err": str(_swe)[:80]}
        _ll_n = 0
    _sw_txt = "보류스윕(승격%d·침전%d·유지%d)" % (_sw.get("promoted", 0), _sw.get("archived", 0), _sw.get("kept", 0))
    tag = f"정상(강등{demoted_p1}·보류승인{_hh_n}/만료{_hs_n}/대기{_hd_n}·제안만료{_prop_exp})" if p1_n <= 15 else f"주의(P1과다·보류승인{_hh_n}/만료{_hs_n}/대기{_hd_n}·제안만료{_prop_exp})"
    try: _run_scan_meta_loop_0tok()
    except Exception: pass
    _stale_n = 0
    try:
        from ops.stale_module_guard import check_default_workers as _check_stale_workers
        _sw_guard = _check_stale_workers(hh)
        _stale_n = len(_sw_guard.get("alerts") or [])
    except Exception:
        pass
    _stale_txt = f" · 구버전워커 {_stale_n}" if _stale_n else ""
    return {
        "name": name, "field": "자동조율", "ok": True,
        "summary": f"{tag} · {_sw_txt} · 락TTL해제 {_ll_n} · 입구경고 {intake_warned} · 재개복귀 {rescued} · 앞머리수리 {fixed_fm} · owner보정 {fixed_owner} · 입구우회 {bypassed_intake} · 선행대기 {blocked_dep} · P1={p1_n}{_stale_txt}",
        "detail": [],
    }


# ---------------------------------------------------------------------------
# 261223-CORE-044: 티켓 내 팀 릴레이 코멘트 규격(## 팀 릴레이 메모) 및 조립 인수인계
# RELAY_MEMO_V1=0 으로 즉시 롤백 · delete=0 · 기존 CORE-040 handoff_note 호환
# ---------------------------------------------------------------------------
RELAY_MEMO_TEAMS = ("지원팀", "실행팀", "검수·조립팀", "총괄팀")
RELAY_MEMO_HEADER = "## 팀 릴레이 메모"
_RELAY_TEAM_CACHE = {"ts": 0.0, "who_to_team": {}}


def relay_memo_enabled():
    """261223-CORE-044: RELAY_MEMO_V1=0 으로 즉시 롤백."""
    return os.getenv("RELAY_MEMO_V1", "1") != "0"


def brief_v2_enabled():
    """261223-CORE-046: BRIEF_V2_046=0 으로 즉시 롤백."""
    return os.getenv("BRIEF_V2_046", "1") != "0"


def build_before_after_line(meta=None, body="", summary="", verify_result="", action="done"):
    """261223-CORE-046: 티켓 done 시 Before→After 체감 1줄(수치/화면/검수결과)을 0토큰으로 생성."""
    if not brief_v2_enabled() or action != "done":
        return ""
    import re as _re
    m = meta or {}
    s = _re.sub(r"\s+", " ", str(summary or "")).strip()
    vr = _re.sub(r"\s+", " ", str(verify_result or "")).strip()
    if s and ("→" in s or "->" in s):
        core = s.replace("->", "→")
        if vr and vr not in core and "검수" not in core:
            core = f"{core} (검수:{vr})"
        return core[:140]
    before = _re.sub(r"\s+", " ", str(m.get("before") or "")).strip()
    if not before:
        br = _re.sub(r"\s+", " ", str(m.get("blocked_reason") or "")).strip()
        before = f"보류({br[:22]})" if br else "대기/진행중"
    after = _re.sub(r"\s+", " ", str(m.get("after") or "")).strip() or s or str(m.get("title") or "완료").strip()
    v_part = f" · 검수:{vr}" if vr else ""
    return f"{before[:35]} → {after[:80]}{v_part}"[:140]


def _load_who_to_team_map():
    """~/.hermes/registry/teams.json 에서 구성원->팀 매핑을 읽는다(60초 캐시)."""
    import time as _tm
    now = _tm.time()
    if _RELAY_TEAM_CACHE["who_to_team"] and (now - _RELAY_TEAM_CACHE["ts"]) < 60:
        return _RELAY_TEAM_CACHE["who_to_team"]
    mapping = {
        "gemini_auto": "실행팀",
        "gemini_auto_2": "실행팀",
        "supervisor": "총괄팀",
        "admin": "총괄팀",
    }
    try:
        tpath = os.path.expanduser("~/.hermes/registry/teams.json")
        if os.path.exists(tpath):
            with open(tpath, encoding="utf-8") as f:
                data = json.load(f)
            for tname, members in (data.get("teams") or {}).items():
                tn = str(tname).strip()
                if tn not in RELAY_MEMO_TEAMS:
                    continue
                for m in (members or []):
                    mapping[str(m).strip().lower()] = tn
            for alias, canon in (data.get("legacy_aliases") or {}).items():
                c_low = str(canon).strip().lower()
                a_low = str(alias).strip().lower()
                if canon in RELAY_MEMO_TEAMS:
                    mapping[a_low] = canon
                elif c_low in mapping:
                    mapping[a_low] = mapping[c_low]
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    _RELAY_TEAM_CACHE["ts"] = now
    _RELAY_TEAM_CACHE["who_to_team"] = mapping
    return mapping


def resolve_relay_team(who="", team="", stage=""):
    """일꾼/단계 정보를 4대 팀(지원팀·실행팀·검수·조립팀·총괄팀)으로 정규화한다."""
    t = str(team or "").strip()
    if t:
        if "지원" in t:
            return "지원팀"
        if "검수" in t or "조립" in t:
            return "검수·조립팀"
        if "총괄" in t:
            return "총괄팀"
        if "실행" in t:
            return "실행팀"
    st = str(stage or "").strip()
    if "검수" in st or "조립" in st:
        return "검수·조립팀"
    w = str(who or "").strip().lower()
    if not w:
        return "실행팀"
    if w in ("지원팀", "실행팀", "검수·조립팀", "총괄팀"):
        return w
    if any(k in w for k in ("검수", "조립")) or w in ("qa", "qa_team"):
        return "검수·조립팀"
    if "지원" in w:
        return "지원팀"
    if "총괄" in w:
        return "총괄팀"
    if "실행" in w:
        return "실행팀"
    return _load_who_to_team_map().get(w, "실행팀")


def format_relay_memo_lines(raw_note="", summary="", files="", next_point="", action="release"):
    """무엇을 끝냈고 / 파일 위치 / 다음 팀이 이어서 조립할 포인트 3줄을 생성한다."""
    if isinstance(files, (list, tuple)):
        f_str = ", ".join(str(x).strip() for x in files if str(x).strip())
    else:
        f_str = str(files or "").strip()
    f_str = f_str or "없음"
    s_str = str(summary or "").strip() or ("작업 완료·마감" if action == "done" else "중간 작업 후 반납")
    n_default = "최종 조립·검수 확인" if action == "done" else "다음 팀 검증·조립 이어받기"
    n_str = str(next_point or "").strip() or n_default

    raw = str(raw_note or os.getenv("QB_HANDOFF_NOTE", "") or "").strip()
    if raw:
        parts = [ln.strip() for ln in raw.replace(" | ", "\n").replace(" / ", "\n").splitlines() if ln.strip()]
        if len(parts) == 1:
            return [
                f"1) 끝낸 일: {parts[0][:100]}",
                f"2) 파일 위치: {f_str[:120]}",
                f"3) 이어서 조립할 포인트: {n_str[:100]}",
            ]
        if len(parts) == 2:
            parts.append(f"3) 이어서 조립할 포인트: {n_str[:100]}")
        return parts[:3]

    return [
        f"1) 끝낸 일: {s_str[:100]}",
        f"2) 파일 위치: {f_str[:120]}",
        f"3) 이어서 조립할 포인트: {n_str[:100]}",
    ]


def append_relay_memo_section(
    ticket_text,
    who="",
    team="",
    stage="",
    action="release",
    raw_note="",
    summary="",
    files="",
    next_point="",
    timestamp=None,
    before_after="",
):
    """티켓 본문에 `## 팀 릴레이 메모` 섹션을 추가/이어적기한다 (delete=0).

    반환: (새 본문, CORE-040 호환 한줄 handoff_note 문자열).
    RELAY_MEMO_V1=0 이면 원문을 그대로 돌려준다.
    """
    text = str(ticket_text or "")
    if not relay_memo_enabled():
        return text, ""
    team_name = resolve_relay_team(who=who, team=team, stage=stage)
    lines = format_relay_memo_lines(
        raw_note=raw_note,
        summary=summary,
        files=files,
        next_point=next_point,
        action=action,
    )
    ts = str(timestamp or datetime.now().strftime("%Y-%m-%d %H:%M"))
    who_label = str(who or team_name).strip() or team_name
    ba = str(before_after or "").strip()
    body_lines = ([f"0) Before→After: {ba[:140]}"] + lines) if (ba and brief_v2_enabled()) else lines
    entry = f"### [{ts}] {team_name} ({who_label} · {action})\n" + "\n".join(body_lines)
    handoff_line = " | ".join(lines)

    import re as _re
    hdr_m = _re.search(r"(?m)^##\s+팀\s*릴레이\s*메모\s*$", text)
    if hdr_m:
        after_hdr = text[hdr_m.end():]
        next_sec = _re.search(r"(?m)^##\s+", after_hdr)
        if next_sec:
            ins_pos = hdr_m.end() + next_sec.start()
            before = text[:ins_pos].rstrip()
            after = text[ins_pos:].lstrip("\n")
            new_text = before + "\n\n" + entry + "\n\n" + after
        else:
            new_text = text.rstrip() + "\n\n" + entry + "\n"
    else:
        base = text.rstrip()
        sep = "\n\n" if base else ""
        new_text = f"{base}{sep}{RELAY_MEMO_HEADER}\n{entry}\n"
    return new_text, handoff_line


def extract_latest_relay_memo(ticket_text, meta=None, max_lines=3):
    """최신 `## 팀 릴레이 메모` 마지막 2~3줄(없으면 CORE-040 handoff_note)을 뽑는다."""
    if not relay_memo_enabled():
        return {"source": "", "header": "", "lines": []}
    import re as _re
    text = str(ticket_text or "")
    hdr_m = _re.search(r"(?m)^##\s+팀\s*릴레이\s*메모\s*$", text)
    if hdr_m:
        after_hdr = text[hdr_m.end():]
        next_sec = _re.search(r"(?m)^##\s+", after_hdr)
        sec_body = after_hdr[:next_sec.start()] if next_sec else after_hdr
        blocks = list(_re.finditer(r"(?m)^###\s+(.+)$", sec_body))
        if blocks:
            last_b = blocks[-1]
            header = last_b.group(1).strip()
            block_txt = sec_body[last_b.end():]
            lines = [ln.strip() for ln in block_txt.splitlines() if ln.strip()]
            if lines:
                return {"source": "relay_memo", "header": header, "lines": lines[-max_lines:]}
        raw_lines = [ln.strip() for ln in sec_body.splitlines() if ln.strip() and not ln.strip().startswith("###")]
        if raw_lines:
            return {"source": "relay_memo", "header": "팀 릴레이 메모", "lines": raw_lines[-max_lines:]}

    hn = str((meta or {}).get("handoff_note") or "").strip()
    if hn:
        hn_lines = [ln.strip() for ln in hn.replace(" | ", "\n").splitlines() if ln.strip()]
        if hn_lines:
            return {"source": "handoff_note", "header": "이어달리기 체크포인트", "lines": hn_lines[:max_lines]}
    return {"source": "", "header": "", "lines": []}


# ---------------------------------------------------------------------------
# 261223-CORE-048 [코어·40탄]: 단일 진행중/ 워커 풀 · 단일 max_concurrent · 일꾼-키 분리
# ---------------------------------------------------------------------------

def worker_pool_40_enabled():
    """WORKER_POOL_40_V1=0 이면 즉시 구형 진행중/<worker>/ 방식으로 롤백."""
    return str(os.environ.get("WORKER_POOL_40_V1", "1")).strip() != "0"


def ticket_holder(meta, path=None):
    """티켓의 실제 점유자(leased_by -> claimed_by -> 레거시 상위폴더 순)."""
    m = meta or {}
    who = str(m.get("leased_by") or m.get("claimed_by") or "").strip()
    if who:
        return who
    if path is not None:
        p = pathlib.Path(path)
        if p.parent.name and p.parent.name != "진행중":
            return p.parent.name.strip()
    return ""


def iter_active_tickets(qroot=None):
    """단일 진행중/*.md 와 레거시 진행중/<worker>/*.md 를 모두 순회해 (Path, holder) 반환."""
    root = pathlib.Path(qroot or QROOT)
    base = root / "진행중"
    if not base.is_dir():
        return []
    out = []
    for entry in sorted(base.iterdir()):
        if entry.is_file() and entry.suffix == ".md" and ".bak" not in entry.name and not entry.name.startswith("."):
            try:
                fm = _z5_read_front(entry.read_text(encoding="utf-8", errors="ignore")) if "_z5_read_front" in globals() else {}
            except Exception:
                fm = {}
            out.append((entry, ticket_holder(fm, entry)))
        elif entry.is_dir() and not entry.name.startswith("."):
            for p in sorted(entry.glob("*.md")):
                if p.is_file() and ".bak" not in p.name and not p.name.startswith("."):
                    try:
                        fm = _z5_read_front(p.read_text(encoding="utf-8", errors="ignore")) if "_z5_read_front" in globals() else {}
                    except Exception:
                        fm = {}
                    out.append((p, ticket_holder(fm, p)))
    return out


def pool_config_path():
    p = os.environ.get("POOL_CONFIG_FILE") or "/home/fred9303/.hermes/state/pool_config.json"
    return pathlib.Path(os.path.expanduser(p))


def _default_pool_config():
    return {
        "max_concurrent": 6,
        "normal_concurrent": 6,
        "boost_concurrent": 12,
        "throttled_concurrent": 2,
        "load_high": 4.5,
        "load_low": 2.0,
        "mode": "auto",
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
    }


def get_pool_config():
    """단일 max_concurrent 숫자 제어 설정을 읽는다(없으면 기본값)."""
    cfg = _default_pool_config()
    p = pool_config_path()
    if p.is_file():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                cfg.update(d)
        except Exception:
            pass
    try:
        cfg["max_concurrent"] = max(1, int(cfg.get("max_concurrent") or 6))
    except Exception:
        cfg["max_concurrent"] = 6
    try:
        cfg["throttled_concurrent"] = max(1, int(cfg.get("throttled_concurrent") or 2))
    except Exception:
        cfg["throttled_concurrent"] = 2
    try:
        cfg["load_high"] = float(cfg.get("load_high") or 4.5)
    except Exception:
        cfg["load_high"] = 4.5
    try:
        cfg["load_low"] = float(cfg.get("load_low") or 2.0)
    except Exception:
        cfg["load_low"] = 2.0
    return cfg


def set_pool_config(max_concurrent=None, mode=None, load_high=None, load_low=None):
    """pool_config.json 의 단일 동시성 설정을 원자적으로 저장한다."""
    cfg = get_pool_config()
    if max_concurrent is not None:
        cfg["max_concurrent"] = max(1, int(max_concurrent))
    if mode is not None:
        cfg["mode"] = str(mode).strip().lower() or "auto"
    if load_high is not None:
        cfg["load_high"] = float(load_high)
    if load_low is not None:
        cfg["load_low"] = float(load_low)
    cfg["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    p = pool_config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".json.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return cfg


def effective_max_concurrent(load1=None):
    """pool_config.json 의 max_concurrent 와 loadavg 를 결합한 유효 동시성 상한."""
    cfg = get_pool_config()
    base = max(1, int(cfg.get("max_concurrent") or 6))
    if load1 is None:
        try:
            load1 = float(os.getloadavg()[0])
        except Exception:
            load1 = 0.0
    else:
        load1 = float(load1)
    if load1 >= 6.0:
        return 1
    if load1 >= float(cfg.get("load_high") or 4.5):
        return max(1, min(base, int(cfg.get("throttled_concurrent") or 2)))
    return base


def active_pool_count(qroot=None):
    """현재 진행중/ 풀에서 실제로 돌아가는 티켓 수(막힘·사람대기 제외)."""
    cnt = 0
    for p, _ in iter_active_tickets(qroot):
        try:
            fm = _z5_read_front(p.read_text(encoding="utf-8", errors="ignore")) if "_z5_read_front" in globals() else {}
        except Exception:
            fm = {}
        if str(fm.get("blocked_reason") or "").strip():
            continue
        if str(fm.get("wait_human") or "").strip().lower() in ("1", "true", "yes"):
            continue
        cnt += 1
    return cnt


def can_acquire_pool_slot(qroot=None, load1=None):
    """(슬롯 여유 여부, 현재 진행중 수, 유효 상한) 반환."""
    limit_n = effective_max_concurrent(load1=load1)
    active_n = active_pool_count(qroot=qroot)
    return active_n < limit_n, active_n, limit_n


def key_pool_path():
    p = os.environ.get("KEY_POOL_FILE") or "/home/fred9303/.hermes/state/key_pool.json"
    return pathlib.Path(os.path.expanduser(p))


def _default_key_pool():
    return {
        "keys": {
            f"key_{i:02d}": {
                "status": "ready",
                "cooldown_until_ts": 0.0,
                "strikes": 0,
                "reason": "",
                "leased_by_slot": "",
                "last_used_at": 0.0,
            }
            for i in range(1, 6)
        },
        "slots": {},
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
    }


def load_key_pool():
    p = key_pool_path()
    data = _default_key_pool()
    if p.is_file():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("keys"), dict):
                data = d
                data.setdefault("slots", {})
        except Exception:
            pass
    return data


def save_key_pool(data):
    p = key_pool_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    tmp = p.with_suffix(f".json.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return data


def prune_expired_key_cooldowns(now_ts=None):
    """쿨다운 시각이 지난 키만 자동 복구한다(일꾼 이름은 잠그지 않음)."""
    ts = float(now_ts if now_ts is not None else time.time())
    data = load_key_pool()
    changed = False
    released = []
    for kid, info in (data.get("keys") or {}).items():
        if not isinstance(info, dict):
            continue
        until = float(info.get("cooldown_until_ts") or 0.0)
        if info.get("status") == "cooldown" and until <= ts:
            info["status"] = "ready"
            info["cooldown_until_ts"] = 0.0
            info["reason"] = ""
            info["strikes"] = 0
            released.append(kid)
            changed = True
    if changed:
        save_key_pool(data)
    return released


def mark_key_cooldown(key_id, reason="rate_limit", cooldown_sec=1800, now_ts=None):
    """한도 걸린 키만 쿨다운 처리하고, 무명 슬롯·티켓은 계속 흐르게 분리한다."""
    ts = float(now_ts if now_ts is not None else time.time())
    kid = str(key_id or "").strip()
    if not kid:
        return None
    data = load_key_pool()
    keys = data.setdefault("keys", {})
    info = keys.setdefault(kid, {"status": "ready", "cooldown_until_ts": 0.0, "strikes": 0, "reason": ""})
    info["status"] = "cooldown"
    info["cooldown_until_ts"] = ts + max(60, int(cooldown_sec))
    info["strikes"] = int(info.get("strikes") or 0) + 1
    info["reason"] = str(reason or "rate_limit")[:120]
    info["leased_by_slot"] = ""
    save_key_pool(data)
    return info


def acquire_available_key(slot_id="slot_01", candidates=None, now_ts=None):
    """쿨다운이 아닌 유효 키를 무명 슬롯에 대여한다."""
    ts = float(now_ts if now_ts is not None else time.time())
    prune_expired_key_cooldowns(now_ts=ts)
    data = load_key_pool()
    keys = data.get("keys") or {}
    pool_order = list(candidates) if candidates else sorted(keys.keys())
    ready_keys = []
    earliest = None
    for kid in pool_order:
        info = keys.get(kid)
        if not isinstance(info, dict):
            continue
        until = float(info.get("cooldown_until_ts") or 0.0)
        if info.get("status") == "cooldown" and until > ts:
            if earliest is None or until < earliest:
                earliest = until
            continue
        ready_keys.append((float(info.get("last_used_at") or 0.0), kid))
    if not ready_keys:
        return {"ok": False, "key_id": "", "slot_id": slot_id, "available_count": 0, "next_unlock_ts": earliest or 0.0}
    ready_keys.sort(key=lambda x: (x[0], x[1]))
    chosen = ready_keys[0][1]
    keys[chosen]["status"] = "ready"
    keys[chosen]["leased_by_slot"] = str(slot_id or "slot_01")
    keys[chosen]["last_used_at"] = ts
    data.setdefault("slots", {})[str(slot_id or "slot_01")] = {"key_id": chosen, "at": ts}
    save_key_pool(data)
    return {"ok": True, "key_id": chosen, "slot_id": str(slot_id or "slot_01"), "available_count": len(ready_keys)}


def assign_anonymous_slot(worker_hint="", active_slots=None):
    """일꾼 이름과 분리된 무명 슬롯 ID(slot_01..N)를 배정한다."""
    used = set(active_slots or [])
    for i in range(1, 100):
        s = f"slot_{i:02d}"
        if s not in used:
            return s
    return f"slot_{os.getpid()}"


def migrate_active_pool(qroot=None, apply=False):
    """레거시 진행중/<worker>/*.md 를 단일 진행중/*.md 로 무중단 이관하고 빈 폴더를 정리."""
    root = pathlib.Path(qroot or QROOT)
    base = root / "진행중"
    if not base.is_dir():
        return {"ok": True, "moved": [], "removed_dirs": [], "conflicts": []}
    moved = []
    removed_dirs = []
    conflicts = []
    for sub in sorted(base.iterdir()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        worker = sub.name
        for p in sorted(sub.glob("*.md")):
            if not p.is_file() or ".bak" in p.name or p.name.startswith("."):
                continue
            dst = base / p.name
            if dst.exists():
                conflicts.append(str(p))
                continue
            if apply:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if txt.startswith("---\n"):
                    end = txt.find("\n---", 4)
                    if end != -1:
                        fm_txt = txt[4:end]
                        rest = txt[end:]
                        if "leased_by:" not in fm_txt:
                            fm_txt += f"\nleased_by: {worker}"
                        if "claimed_by:" not in fm_txt:
                            fm_txt += f"\nclaimed_by: {worker}"
                        if "lease_until:" not in fm_txt:
                            lu = time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime(time.time() + 1800))
                            fm_txt += f"\nlease_until: {lu}"
                        txt = "---\n" + fm_txt.lstrip("\n") + rest
                p.write_text(txt, encoding="utf-8")
                os.replace(p, dst)
            moved.append((str(p), str(dst)))
        if apply:
            try:
                if not any(sub.iterdir()):
                    sub.rmdir()
                    removed_dirs.append(str(sub))
            except OSError:
                pass
    return {"ok": True, "moved": moved, "removed_dirs": removed_dirs, "conflicts": conflicts}


def r90_weekly_bottleneck(apply=False):
    """261220-924 (6): 주간 소통 병목 1건 자동 리포트 (주 1회, 0원).
    대화록(사내연락망_YYYY-MM-DD.md) 최근 7일에서 ask 가 가장 많은 티켓 1건과
    답 없는 ask 1건을 뽑아 #총괄 에 info 1통. 같은 주에는 한 번만.
    """
    if os.getenv("WEEKLY_BOTTLENECK_V1", "1") != "1":
        return {"ok": True, "skipped": "WEEKLY_BOTTLENECK_V1=0"}
    import glob, json as _j, re as _re, time as _t
    cdir = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/대화록"
    if not os.path.isdir(cdir):
        return {"ok": True, "skipped": "no conv dir"}
    wk = _t.strftime("%G-W%V")
    st_p = os.path.expanduser("~/.hermes/state/weekly_bottleneck.json")
    try:
        st = _j.loads(open(st_p, encoding="utf-8").read()) if os.path.exists(st_p) else {}
    except Exception:
        st = {}
    if st.get("week") == wk and not apply:
        return {"ok": True, "skipped": "already " + wk}
    if st.get("week") == wk:
        return {"ok": True, "skipped": "already " + wk, "last": st}
    files = sorted(glob.glob(os.path.join(cdir, "사내연락망_*.md")))[-7:]
    asks = {}
    replies = set()
    for fp in files:
        try:
            for ln in open(fp, encoding="utf-8", errors="ignore"):
                m = _re.search(r"\[([^\]]+)\] .*?\(id=(q_[0-9_]+)\)", ln)
                if not m:
                    continue
                tk, qid = m.group(1), m.group(2)
                if " ask " in ln:
                    asks.setdefault(tk, []).append(qid)
                elif " reply " in ln:
                    replies.add(qid)
        except Exception:
            continue
    asks.pop("-", None)
    asks.pop("", None)
    if not asks:
        return {"ok": True, "count": 0, "week": wk}
    top_tk, top_qs = max(asks.items(), key=lambda kv: len(kv[1]))
    # 열린 ask 는 team_bus.asks 로 센다(대화록 reply 줄은 id 형식이 달라 파싱 불가)
    unanswered = []
    try:
        import subprocess as _sp2
        _ao = _sp2.run(["python3", os.path.expanduser("~/.hermes/scripts/team_bus.py"), "asks"],
                       capture_output=True, text=True, timeout=8)
        for _ln in (_ao.stdout or "").splitlines():
            try:
                _it = _j.loads(_ln)
            except Exception:
                continue
            if _it.get("status") == "open":
                unanswered.append(_it.get("id") or "?")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    msg = ("[주간 소통 병목] %s · 최다 왕복 티켓 %s(%d회) · 답 없는 ask %d건%s" % (
        wk, top_tk, len(top_qs), len(unanswered),
        (" · 예: " + unanswered[0]) if unanswered else ""))
    if apply:
        try:
            import subprocess as _sp
            _sp.run(["python3", os.path.expanduser("~/.hermes/scripts/team_bus.py"),
                     "send", "#총괄", msg, "--from", "zero_routines", "--kind", "info"],
                    capture_output=True, timeout=15)
        except Exception:
            pass
        try:
            os.makedirs(os.path.dirname(st_p), exist_ok=True)
            open(st_p, "w", encoding="utf-8").write(_j.dumps({"week": wk, "ts": _t.strftime("%F %T"), "msg": msg}, ensure_ascii=False))
        except OSError as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"ok": True, "week": wk, "top_ticket": top_tk, "top_asks": len(top_qs),
            "unanswered": len(unanswered), "msg": msg}

# === COMPLAINT_DIGEST_V1 (롤백: COMPLAINT_DIGEST_V1=0) ===
def _run_complaint_digest_0tok():
    import collections, hashlib, json, os, pathlib, sqlite3, time
    if os.environ.get("COMPLAINT_DIGEST_V1", "1") == "0":
        return {"skipped": True}
    bm = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/불만함")
    out_p = pathlib.Path.home() / ".hermes/state/complaint_digest.json"
    kg_p = pathlib.Path.home() / ".hermes/data/kg.db"
    if not bm.exists():
        return {"ok": False, "reason": "nas_missing"}
    files = sorted([p.name for p in bm.glob("*.md") if not p.name.startswith(("README", "수집요약"))])
    kws = collections.Counter()
    for fn in files:
        for k in ("차단", "반려", "오탐", "타임아웃", "유실", "따옴표", "502", "화이트리스트", "세션", "게이트"):
            if k in fn:
                kws[k] += 1
    top = kws.most_common(5)
    digest = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "total": len(files),
        "top_keywords": top,
        "latest": files[-3:],
    }
    out_p.write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")
    promoted = 0
    if kg_p.exists() and top:
        con = sqlite3.connect(str(kg_p), timeout=15)
        now_s = digest["updated_at"]
        for kw, cnt in top:
            if cnt < 2:
                continue
            fp = "cmp_" + hashlib.sha1(kw.encode("utf-8")).hexdigest()[:10]
            sym = f"고충처리함 반복 1순위 키워드 '{kw}' ({cnt}건)"
            cur = con.execute("SELECT id FROM hive_lessons WHERE fingerprint=?", (fp,)).fetchone()
            if cur:
                con.execute("UPDATE hive_lessons SET hits=?, symptom=?, updated_ts=? WHERE id=?", (cnt, sym, now_s, cur[0]))
            else:
                con.execute(
                    "INSERT INTO hive_lessons (fingerprint, scope, symptom, fix, target_files, hits, archived, updated_ts) "
                    "VALUES (?, 'complaint_repeat', ?, '[후보] 공유/불만함/ 원인 확인 후 해결', '공유/불만함/', ?, 0, ?)",
                    (fp, sym, cnt, now_s),
                )
                promoted += 1
        con.commit()
        con.close()
    digest["promoted"] = promoted
    return digest

# === UNIFIED_PULSE_0TOK_V1 (롤백: UNIFIED_PULSE_0TOK_V1=0) ===
def _run_unified_pulse_0tok():
    import collections, json, os, pathlib, re, sqlite3, time
    if os.environ.get("UNIFIED_PULSE_0TOK_V1", "1") == "0":
        return {"skipped": True}
    hh = pathlib.Path.home() / ".hermes"
    nc = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업")
    out = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}

    # 1) wake_fail.log
    wf = hh / "state/wake_fail.log"
    if wf.exists():
        lns = wf.read_text(encoding="utf-8", errors="ignore").splitlines()
        c = collections.Counter(re.sub(r"\d+", "N", re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^\s]*", "", x)).strip()[:80] for x in lns[-300:] if len(x.strip()) > 12)
        out["wake_fail"] = {"lines": len(lns), "top_sig": c.most_common(1)[0] if c else None}
    else:
        out["wake_fail"] = {"lines": 0}

    # 2) invest_shadow_log.jsonl
    isl = hh / "state/invest_shadow_log.jsonl"
    if isl.exists():
        ilns = [x for x in isl.read_text(encoding="utf-8", errors="ignore").splitlines() if x.strip()]
        out["invest_shadow_log"] = {"lines": len(ilns), "mtime": time.strftime("%m-%d %H:%M", time.localtime(isl.stat().st_mtime))}
    else:
        out["invest_shadow_log"] = {"lines": 0}

    # 3) study_review.db (read-only count)
    sdb = hh / "data/study_review.db"
    if sdb.exists():
        try:
            con = sqlite3.connect(f"file:{sdb}?mode=ro", uri=True, timeout=15)
            tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            wc = con.execute("SELECT COUNT(*) FROM wrong").fetchone()[0] if "wrong" in tabs else 0
            con.close()
            out["study_review_db"] = {"wrong_count": wc, "tables": len(tabs)}
        except Exception:
            out["study_review_db"] = {"error": True}
    else:
        out["study_review_db"] = {"missing": True}

    # 4~6) NAS collab dirs
    if nc.exists():
        for key, nm in (
            ("reports_03", "03_보고서_리서치"),
            ("study_02", "02_산출물_공부자료"),
            ("patch_04", "04_패치_스크립트"),
            ("proposals", "제안함"),
        ):
            dp = nc / nm
            if dp.exists():
                entries = sorted(dp.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
                out[key] = {"count": len(entries), "latest": [p.name[:60] for p in entries[:2]]}
            else:
                out[key] = {"count": 0}

    (hh / "state/unified_pulse_digest.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out

# === KPI_PULSE_V1 (롤백: UNIFIED_PULSE_0TOK_V1=0) ===
def _run_kpi_pulse_0tok():
    import collections, json, os, pathlib, sqlite3, time
    if os.environ.get("UNIFIED_PULSE_0TOK_V1", "1") == "0":
        return {"skipped": True}
    hh = pathlib.Path.home() / ".hermes"
    up = hh / "state/unified_pulse_digest.json"
    _raw_up = read_fast_file("unified_pulse_digest.json", up)
    out = json.loads(_raw_up) if _raw_up.strip() else {}
    kpi = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}

    # 1) llm-usage.jsonl — REAL keys: in, out, cached, provider, model (no error field logged!)
    lu = hh / "logs/llm-usage.jsonl"
    if lu.exists():
        rows = lu.read_text(encoding="utf-8", errors="ignore").splitlines()[-1000:]
        calls = tok_in = tok_out = tok_cached = 0
        provs = collections.Counter()
        for r in rows:
            if not r.strip(): continue
            try:
                d = json.loads(r)
                calls += 1
                tok_in += int(d.get("in") or 0)
                tok_out += int(d.get("out") or 0)
                tok_cached += int(d.get("cached") or 0)
                provs[str(d.get("provider") or "?")] += 1
            except Exception:
                pass
        kpi["llm_last1k"] = {
            "calls": calls, "in_tokens": tok_in, "out_tokens": tok_out, "cached_tokens": tok_cached,
            "total_tokens": tok_in + tok_out, "top_providers": provs.most_common(3),
            "error_rate_status": "not_logged_in_file",
        }

    # 2) ticket_wake.log — REAL JSON events (ping_sent, load_gate_block, pool_full)
    tw = hh / "state/ticket_wake.log"
    if tw.exists():
        tl = tw.read_text(encoding="utf-8", errors="ignore").splitlines()[-1000:]
        ev = collections.Counter()
        for x in tl:
            try:
                ev[str(json.loads(x).get("event") or "other")] += 1
            except Exception:
                ev["raw_text"] += 1
        kpi["wake_tail1k_events"] = dict(ev.most_common(6))

    # 3) free_prework_metrics.jsonl — REAL keys: skipped_load, attach_ratio_total, late_missed_total, avg_review_start_min
    fp = hh / "state/free_prework_metrics.jsonl"
    if fp.exists():
        fls = fp.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]
        skip_cnt = 0
        last_d = {}
        for x in fls:
            try:
                d = json.loads(x)
                last_d = d
                if "skipped_load" in d and d.get("skipped_load") is not None:
                    skip_cnt += 1
            except Exception:
                pass
        kpi["free_prework_real"] = {
            "sample": len(fls),
            "skipped_load_pct": round(100 * skip_cnt / max(1, len(fls)), 1),
            "attach_ratio_pct": round(100 * float(last_d.get("attach_ratio_total") or 0), 1),
            "late_missed_total": int(last_d.get("late_missed_total") or 0),
            "avg_review_start_min": round(float(last_d.get("avg_review_start_min") or 0), 1),
        }

    # 4) kg.db hive_lessons
    kg = hh / "data/kg.db"
    if kg.exists():
        try:
            con = sqlite3.connect(f"file:{kg}?mode=ro", uri=True, timeout=15)
            kpi["hive_lessons"] = {
                "total": con.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0],
                "active": con.execute("SELECT COUNT(*) FROM hive_lessons WHERE archived=0").fetchone()[0],
            }
            con.close()
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

    _hc_p = pathlib.Path("/dev/shm/hermes_fast/.hit_count")
    kpi["shm_read_hits"] = int(_hc_p.read_text().strip()) if _hc_p.exists() else 0
    # WEEKLY_3LINES_V1 (0토큰 월요일 3줄 경영 보고)
    try:
        _brt_p = hh / "data/backup_restore_tests.json"
        _brt_d = f"{(time.time()-_brt_p.stat().st_mtime)/86400:.1f}일 전" if _brt_p.exists() else "미측정"
        _cd_p = hh / "state/complaint_digest.json"
        _cd = json.loads(_cd_p.read_text(encoding="utf-8")) if _cd_p.exists() else {}
        _top3 = ", ".join(f"{k}({v})" for k, v in (_cd.get("top_keywords") or [])[:3]) or "없음"
        _qdb = hh / "state/queue.db"
        _done_cnt = -1
        if _qdb.exists():
            _qc = sqlite3.connect(f"file:{_qdb}?mode=ro", uri=True, timeout=15)
            _done_cnt = _qc.execute("SELECT COUNT(*) FROM tickets WHERE status='done' OR folder LIKE '%완료%'").fetchone()[0]
            _qc.close()
        out["weekly_3lines"] = [
            f"1) 누적 완료 티켓: {_done_cnt}건" if _done_cnt >= 0 else "1) 누적 완료 티켓: 미측정",
            f"2) 고충처리함 Top 3: {_top3} (총 {_cd.get('total', 0)}건)",
            f"3) 백업 복원 테스트: 마지막 실행 {_brt_d}",
        ]
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    # AUTO_TOP3_V1 (지우님이 묻지 않아도 병목 자동 발굴)
    try:
        _at = []
        for _jp in sorted((hh / "state").glob("*.json"), key=lambda x: x.stat().st_size, reverse=True)[:3]:
            if _jp.stat().st_size > 50_000_000:
                _at.append(f"대형 단일 JSON: {_jp.name} ({_jp.stat().st_size/1e6:.1f}MB)")
        _fp_r = kpi.get("free_prework_real") or {}
        if float(_fp_r.get("skipped_load_pct") or 0) >= 30:
            _at.append(f"선작업 부하 스킵 {_fp_r['skipped_load_pct']}% (평균 지연 {_fp_r.get('avg_review_start_min')}분)")
        _cd_p = hh / "state/complaint_digest.json"
        if _cd_p.exists():
            _tk = (json.loads(_cd_p.read_text(encoding="utf-8")).get("top_keywords") or [])
            if _tk and _tk[0][1] >= 2:
                _at.append(f"고충 1위 반복: {_tk[0][0]} ({_tk[0][1]}건)")
        out["auto_top3"] = _at[:3]
    except Exception:
        pass
    out["kpi"] = kpi
    up.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return kpi

# === SHM_CACHE_V1 (롤백: SHM_CACHE_V1=0) ===
def _refresh_shm_cache_0tok():
    import os, pathlib, shutil
    if os.environ.get("SHM_CACHE_V1", "1") == "0":
        return {"skipped": True}
    hh = pathlib.Path.home() / ".hermes"
    shm = pathlib.Path("/dev/shm/hermes_fast")
    shm.mkdir(parents=True, exist_ok=True)
    copied = []
    pairs = [
        (hh / "CORE.md", "CORE.md"),
        (hh / "cache_nvme/핵심규칙_한장.md", "핵심규칙_한장.md"),
        (hh / "cache_nvme/티켓_부품표준.md", "티켓_부품표준.md"),
        (hh / "state/complaint_digest.json", "complaint_digest.json"),
        (hh / "state/unified_pulse_digest.json", "unified_pulse_digest.json"),
    ]
    for src, nm in pairs:
        if src.exists() and src.is_file():
            dst = shm / nm
            shutil.copyfile(src, dst)
            copied.append(nm)
    return {"copied": len(copied), "files": copied}

# === SHM_FAST_CONSUMER_V1 (롤백: SHM_CACHE_V1=0) ===
def read_fast_file(name, fallback_path):
    import os, pathlib
    if os.environ.get('SHM_CACHE_V1', '1') != '0':
        sp = pathlib.Path('/dev/shm/hermes_fast') / name
        if sp.exists() and sp.is_file():
            try:
                hc = pathlib.Path('/dev/shm/hermes_fast/.hit_count')
                n = int(hc.read_text().strip()) + 1 if hc.exists() else 1
                hc.write_text(str(n))
                return sp.read_text(encoding='utf-8', errors='ignore')
            except Exception:
                pass
    fp = pathlib.Path(fallback_path)
    return fp.read_text(encoding='utf-8', errors='ignore') if fp.exists() else ''

# === NVME_FTS5_CONSUMER_V1 ===
def fast_fts_search(query, limit=5):
    import pathlib, sqlite3
    db = pathlib.Path.home() / '.hermes/data/nvme_fts_index.db'
    if not db.exists(): return []
    c = sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=15)
    rows = c.execute('SELECT title, path FROM docs_fts WHERE docs_fts MATCH ? LIMIT ?', (query, limit)).fetchall()
    c.close()
    return rows

# === NVME_FTS5_AUTO_V1 (롤백: NVME_FTS5_V1=0) ===
def _nas_fts_meta_sources(limit=1600, budget_sec=45):
    """NAS 자산 파일 메타(경로·크기·수정시각)를 FTS 색인용 (path,title,body)로 모은다.
    261223-NAS-FTS1: 0토큰 메타 우선, 소형 .md/.txt 만 본문 요약. 인우·flag 경로 절대 제외."""
    import os, time
    roots = [
        ("/mnt/nas_10tb/hermes/01_부산교통공사_운전직", 400),
        ("/mnt/nas_10tb/hermes/컴퓨터자료 올림", 300),
        ("/mnt/nas_4tb/공부", 400),
        ("/mnt/nas_10tb/hermes/02_투자_자산", 500),
    ]
    out = []
    t0 = time.time()
    for root, quota in roots:
        if len(out) >= limit or time.time() - t0 > budget_sec:
            break
        if not os.path.isdir(root):
            continue
        got = 0
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted(d for d in dns if "인우" not in d and d.strip().lower() != "flag")
            for fn in sorted(fns):
                p = os.path.join(dp, fn)
                if "인우" in p or "/flag" in p:
                    continue
                try:
                    st = os.stat(p)
                except Exception:
                    continue
                ext = os.path.splitext(fn)[1].lower()
                body = "NAS자산 %s | %dB | %s | %s" % (
                    root, st.st_size,
                    time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)), ext)
                if ext in (".md", ".txt") and st.st_size <= 60000:
                    try:
                        with open(p, encoding="utf-8", errors="ignore") as f:
                            body += "\n" + f.read()[:2000]
                    except Exception:
                        pass
                out.append((p, fn, body))
                got += 1
                if got >= quota or len(out) >= limit:
                    break
            if got >= quota or len(out) >= limit or time.time() - t0 > budget_sec:
                break
    return out


def _refresh_fts5_index_0tok():
    import json, os, pathlib, sqlite3, time
    if os.environ.get("NVME_FTS5_V1", "1") == "0":
        return {"skipped": True}
    hh = pathlib.Path.home() / ".hermes"
    ns = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    db = hh / "data/nvme_fts_index.db"
    sig_p = hh / "state/nvme_fts_sig.json"
    sources = [hh / "CORE.md"]
    for nm in ("핵심규칙_한장.md", "티켓_부품표준.md"):
        p = ns / nm
        if p.exists(): sources.append(p)
    for d in (ns / "불만함", ns / "조사지도"):
        if d.exists(): sources.extend(sorted(d.glob("*.md"))[:100])
    nas_rows = _nas_fts_meta_sources()
    sig = "%d:%d:nasv1:%d" % (len(sources), int(max((p.stat().st_mtime for p in sources if p.exists()), default=0)), len(nas_rows))
    if db.exists() and sig_p.exists():
        try:
            if json.loads(sig_p.read_text()).get("sig") == sig:
                return {"skipped": "unchanged"}
        except Exception:
            pass
    con = sqlite3.connect(str(db), timeout=15)
    con.execute("DROP TABLE IF EXISTS docs_fts")
    con.execute("CREATE VIRTUAL TABLE docs_fts USING fts5(path, title, body)")
    n = 0
    for p in sources:
        if not p.exists() or not p.is_file(): continue
        try:
            con.execute("INSERT INTO docs_fts (path, title, body) VALUES (?, ?, ?)", (str(p), p.name, p.read_text(encoding="utf-8", errors="ignore")[:30000]))
            n += 1
        except Exception:
            pass
    for row in nas_rows:
        if "인우" in row[0]:
            continue
        try:
            con.execute("INSERT INTO docs_fts (path, title, body) VALUES (?, ?, ?)", row)
            n += 1
        except Exception:
            pass
    con.commit(); con.close()
    sig_p.write_text(json.dumps({"sig": sig, "indexed": n, "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}), encoding="utf-8")
    return {"rebuilt": True, "indexed": n}


# === AUTO_DISCOVERY_V1 (롤백: AUTO_DISCOVERY_V1=0) ===
def _run_auto_discovery_3day_0tok():
    import hashlib, json, os, pathlib, time
    if os.environ.get("AUTO_DISCOVERY_V1", "1") == "0":
        return {"skipped": True}
    hh = pathlib.Path.home() / ".hermes"
    up = hh / "state/unified_pulse_digest.json"
    st_p = hh / "state/auto_top3_streak.json"
    if not up.exists():
        return {"skipped": "no_digest"}
    items = json.loads(up.read_text(encoding="utf-8")).get("auto_top3") or []
    today = time.strftime("%Y-%m-%d")
    st = json.loads(st_p.read_text(encoding="utf-8")) if st_p.exists() else {"streaks": {}, "issued": {}}
    issued_now = []
    for txt in items:
        key = hashlib.sha1(txt.split("(")[0].strip().encode("utf-8")).hexdigest()[:10]
        rec = st["streaks"].get(key) or {"label": txt[:80], "days": []}
        rec["label"] = txt[:80]
        if today not in rec["days"]:
            rec["days"] = (rec["days"] + [today])[-7:]
        st["streaks"][key] = rec
        if len(rec["days"]) >= 3 and key not in st["issued"]:
            qdir = pathlib.Path.home() / ".hermes/local_queue/백로그_큐/대기"
            if qdir.exists():
                tf = qdir / f"auto_disc_{key}.md"
                if not tf.exists():
                    tf.write_text(
                        f"---\nid: auto_disc_{key}\npriority: P2\nowner: shared\ncreated: {today}\n---\n"
                        f"# [자동발굴·3일연속] {rec['label']}\n\n"
                        f"1. **대상 파일 (1~2개)**: `(해당 항목 실측 확인 후 지정)`\n"
                        f"2. **할 일 (1문장)**: 3일 연속 auto_top3에 남은 병목 근본 해소\n"
                        f"3. **완료 확인 (`rc=0` 1줄)**: `python3 ~/.hermes/scripts/zero_routines.py --only=r80`\n"
                        f"4. **되돌리기 (1줄)**: `AUTO_DISCOVERY_V1=0` 또는 작업 전 백업 복원\n",
                        encoding="utf-8",
                    )
                    st["issued"][key] = {"date": today, "file": tf.name}
                    issued_now.append(tf.name)
    st["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    st_p.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"tracked": len(items), "issued_now": issued_now}

# === ADVISOR_PIPE_V2 (롤백: ADVISOR_PIPE_V2=0) ===
def _run_advisor_pipe_v2_0tok():
    import hashlib, json, os, pathlib, re, tempfile, time
    if os.environ.get("ADVISOR_PIPE_V2", "1").lower() in ("0", "false", "off", "no"):
        return {"skipped": "flag_off"}
    hh = pathlib.Path.home() / ".hermes"
    out_p = hh / "state/pending_ask.json"
    hash_p = hh / "state/advisor_pipe_hash.json"
    # Collect any local cached mailbox / ASK markdown (never blocks on network!)
    cands = []
    for base in (hh / "state", pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")):
        if not base.exists(): continue
        cands.extend(sorted(base.glob("*자문대기함*.md"))[:3])
        cands.extend(sorted(base.glob("ASK_*.md"))[:10])
    digest_src = "|".join(f"{p}:{int(p.stat().st_mtime)}:{p.stat().st_size}" for p in cands if p.exists())
    cur_hash = hashlib.sha256(digest_src.encode("utf-8")).hexdigest()[:16]
    if out_p.exists() and hash_p.exists():
        try:
            if json.loads(hash_p.read_text(encoding="utf-8")).get("hash") == cur_hash:
                return {"skipped": "unchanged", "hash": cur_hash}
        except Exception:
            pass
    # Compat extractor: finds #N even when [대기] tag is missing!
    items = []
    seen_ids = set()
    for p in cands:
        if not p.exists(): continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in re.finditer(r"^#{2,3}\s+(?:\[([^\]]+)\]\s+)?\[?#(\d+)\]?\s*(?:\[([^\]]+)\])?\s*(.+)$", txt, re.M):
            aid = f"#{m.group(2)}"
            if aid in seen_ids: continue
            seen_ids.add(aid)
            tag = (m.group(1) or m.group(3) or "미태그").strip()
            items.append({
                "id": aid,
                "status": tag,
                "hash": hashlib.sha256(m.group(0).encode("utf-8")).hexdigest()[:12],
                "reply_url": "",
            })
    payload = {"schema": "pending_ask_v2", "hash": cur_hash, "count": len(items), "items": items, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}
    # Atomic write (tempfile + os.replace)
    def _aw(dst, obj):
        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(dst.parent), prefix=".tmp_adv_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, str(dst))
    _aw(out_p, payload)
    _aw(hash_p, {"hash": cur_hash, "count": len(items), "ts": payload["updated_at"]})
    return {"rebuilt": True, "hash": cur_hash, "count": len(items)}


def _run_scan_meta_loop_0tok():
    """SCAN_META_LOOP_V1: read state/scan_registry.json and run any due 0-token scanner (no new timers!)."""
    import json as _jm, os as _om, pathlib as _pm, subprocess as _sm, time as _tm
    if _om.getenv("SCAN_META_LOOP_V1", "1") == "0":
        return {"skipped": "env_off"}
    _h = _pm.Path.home() / ".hermes"
    _reg_p = _h / "state/scan_registry.json"
    _rep_p = _h / "state/scan_meta_report.json"
    if not _reg_p.exists():
        return {"skipped": "no_registry"}
    _reg = _jm.loads(_reg_p.read_text(encoding="utf-8"))
    _rep = _jm.loads(_rep_p.read_text(encoding="utf-8")) if _rep_p.exists() else {"results": {}}
    _now = _tm.time()
    _ran = []
    for _sc in _reg.get("scanners", []):
        if not _sc.get("enabled"):
            continue
        _sid = _sc["id"]
        _prev = _rep.get("results", {}).get(_sid, {})
        if (_now - float(_prev.get("ts") or 0)) < float(_sc.get("interval_sec") or 3600):
            continue
        try:
            _rr = _sm.run(_sc["cmd"], capture_output=True, text=True, timeout=int(_sc.get("timeout_sec") or 25))
            _rep.setdefault("results", {})[_sid] = {
                "ts": _now, "rc": _rr.returncode, "summary": (_rr.stdout or "")[:8000]
            }
            _ran.append(_sid)
        except Exception as _ex:
            _rep.setdefault("results", {})[_sid] = {"ts": _now, "rc": -1, "err": str(_ex)[:120]}
    _rep["updated_ts"] = _now
    _rep_p.write_text(_jm.dumps(_rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _alerts = []
    for _aid, _av in _rep.get("results", {}).items():
        if _av.get("rc", 0) != 0:
            _alerts.append({"scanner": _aid, "kind": "rc_fail", "detail": _av.get("err") or f"rc={_av.get('rc')}"})
            continue
        _sum = _av.get("summary", "")
        try:
            _js = _jm.loads(_sum)
            if isinstance(_js, dict):
                for _k in ("empty_db", "active_non_wal", "big_json_30mb"):
                    if _js.get(_k):
                        _alerts.append({"scanner": _aid, "kind": _k, "detail": _js[_k]})
                _cnt = _js.get("counts", {})
                if isinstance(_cnt, dict):
                    for _k in ("syntax_error", "libs_no_syspath", "dead_board_path", "bare_except_pass", "duplicate_top_def", "requests_no_timeout", "plain_secret_literal", "load_max_below_15"):
                        if _cnt.get(_k, 0) > 0:
                            _alerts.append({"scanner": _aid, "kind": _k, "count": _cnt[_k]})
        except Exception:
            pass
    # INVEST_PILLARS_AUTO_V1: mtime-gated 0-token refresh from prices.db (INVEST_PILLARS_AUTO_V1=0 to disable)
    try:
        import subprocess as _sp_ip
        _sp_ip.run(["python3", str(_h / "scripts/investment/update_invest_pillars.py")], timeout=8, check=False)
    except Exception:
        pass
    # COMPLEXITY_CAP_V1: 4 physical anti-bloat caps (COMPLEXITY_CAP_V1=0 to disable)
    import os as _os_cap
    if _os_cap.environ.get("COMPLEXITY_CAP_V1", "1") != "0":
        try:
            _cb = (_h / "CORE.md").stat().st_size if (_h / "CORE.md").exists() else 0
            if _cb > 15360: _alerts.append({"scanner": "complexity_cap", "kind": "core_md_over_15kb", "count": _cb})
            _rd = sum(1 for _x in _h.iterdir() if _x.is_dir())
            if _rd > 200: _alerts.append({"scanner": "complexity_cap", "kind": "root_dirs_over_200", "count": _rd})
            _sp = sum(1 for _x in (_h / "scripts").glob("*.py") if _x.is_file())
            if _sp > 850: _alerts.append({"scanner": "complexity_cap", "kind": "scripts_py_over_850", "count": _sp})
            import sqlite3 as _sq_cap
            _qc = _sq_cap.connect(f"file:{_h/'state/queue.db'}?mode=ro", uri=True, timeout=3)
            _hr = _qc.execute("SELECT COUNT(*) FROM tickets WHERE status='보류'").fetchone()
            _qc.close()
            _hc = _hr[0] if _hr else 0
            if _hc > 120: _alerts.append({"scanner": "complexity_cap", "kind": "hold_tickets_over_120", "count": _hc})
        except Exception as _ce:
            _alerts.append({"scanner": "complexity_cap", "kind": f"cap_err_{type(_ce).__name__}", "count": 1})
    # STALE_DAEMON_V1: alert if queue_mirror_watch.py started BEFORE queue_db.py mtime
    if _os_cap.environ.get("STALE_DAEMON_V1", "1") != "0":
        try:
            import subprocess as _sp_sd
            _qdb_mt = (_h / "scripts/queue_db.py").stat().st_mtime
            _pids = _sp_sd.run(["pgrep", "-f", "queue_mirror_watch.py"], capture_output=True, text=True, timeout=3).stdout.split()
            for _pid in _pids:
                _proc_st = pathlib.Path(f"/proc/{_pid}").stat().st_mtime
                if _qdb_mt > _proc_st + 2.0:
                    _alerts.append({"scanner": "stale_daemon", "kind": f"qmw_pid_{_pid}_older_than_queue_db", "count": 1})
        except Exception:
            pass
    # RATCHET_V1: auto-lower complexity baseline when smaller; alert only when increased
    if _os_cap.environ.get("RATCHET_V1", "1") != "0":
        try:
            import re as _re_rt
            _rp = _h / "state/complexity_ratchet.json"
            _prev = json.loads(_rp.read_text(encoding="utf-8")) if _rp.exists() else {}
            _cur = {
                "scripts_py": sum(1 for _x in (_h / "scripts").glob("*.py")),
                "root_entries": sum(1 for _x in _h.iterdir()),
            }
            _rep_p = _h / "state/scan_meta_report.json"
            if _rep_p.exists():
                _ast_s = json.loads(_rep_p.read_text(encoding="utf-8")).get("results", {}).get("ast-bug-scan", {}).get("summary", "")
                _m = _re_rt.search(r'"hold_shallow_glob":\s*(\d+)', _ast_s)
                if _m:
                    _cur["hold_shallow_glob"] = int(_m.group(1))
                _m2 = _re_rt.search(r'"silent_except_io":\s*(\d+)', _ast_s)
                if _m2:
                    _cur["silent_except_io"] = int(_m2.group(1))
            _new = dict(_prev)
            for _k, _v in _cur.items():
                if _k not in _prev or _v < _prev[_k]:
                    _new[_k] = _v
                elif _v > _prev[_k]:
                    _alerts.append({"scanner": "ratchet", "kind": f"{_k}_increased_{_prev[_k]}_to_{_v}", "count": _v - _prev[_k]})
            if _new != _prev:
                _rp.write_text(json.dumps(_new, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    (_h / "state/scan_meta_alerts.json").write_text(_jm.dumps({"ts": _now, "count": len(_alerts), "alerts": _alerts}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # ALERT_BUS_V1: send deduped 1-line notice to #경고 ONLY when alerts exist (silent when 0)
    if _os_cap.environ.get("ALERT_BUS_V1", "1") != "0" and _alerts:
        try:
            import hashlib as _hl_ab, subprocess as _sp_ab
            _sig_s = json.dumps(_alerts, sort_keys=True, ensure_ascii=False)
            _sig = _hl_ab.sha256(_sig_s.encode()).hexdigest()[:12]
            _sig_p = _h / "state/last_alert_bus_sig.txt"
            _old_sig = _sig_p.read_text(encoding="utf-8").strip() if _sig_p.exists() else ""
            if _sig != _old_sig:
                _kinds = ", ".join(f"{a.get('scanner')}:{a.get('kind')}" for a in _alerts[:4])
                _msg = f"[0토큰 경보 {len(_alerts)}건] {_kinds}"
                _r = _sp_ab.run(["python3", str(_h / "scripts/team_bus.py"), "send", "#경고", _msg], capture_output=True, text=True, timeout=10)
                if _r.returncode == 0:
                    _sig_p.write_text(_sig, encoding="utf-8")
        except Exception:
            pass
    # ALERT_KG_V1: upsert deduped r80 alerts into data/kg.db hive_lessons (real schema, silent when 0)
    if _os_cap.environ.get("ALERT_KG_V1", "1") != "0" and _alerts:
        try:
            import hashlib as _hl_kg, sqlite3 as _sq_kg, time as _tm_kg
            _kdb = _h / "data/kg.db"
            if _kdb.exists():
                _kc = _sq_kg.connect(str(_kdb), timeout=5)
                _now_kg = int(_tm_kg.time())
                for _a in _alerts[:5]:
                    _sym = f"r80:{_a.get('scanner')}:{_a.get('kind')}"
                    _fp_kg = _hl_kg.sha256(_sym.encode()).hexdigest()[:16]
                    _row = _kc.execute("SELECT id FROM hive_lessons WHERE fingerprint=? LIMIT 1", (_fp_kg,)).fetchone()
                    if _row:
                        _kc.execute("UPDATE hive_lessons SET hits=hits+1, updated_ts=? WHERE id=?", (_now_kg, _row[0]))
                    else:
                        _kc.execute("INSERT INTO hive_lessons (fingerprint, scope, symptom, fix, target_files, hits, archived, updated_ts) VALUES (?,?,?,?,?,?,0,?)",
                                    (_fp_kg, "r80_meta", _sym, "scan_meta_alerts 자동 감지 — 원인 수정 후 rc=0 재검증", "", 1, _now_kg))
                _kc.commit()
                _kc.close()
        except Exception:
            pass
    # SCAN_AUTO_TICKET_V1: 2 consecutive runs with same alert -> 1 deduplicated 4-slot ticket
    import os as _os
    if _os.environ.get("SCAN_AUTO_TICKET_V1", "1") != "0":
        _stk_p = _h / "state/scan_alert_streak.json"
        _stk = _jm.loads(_stk_p.read_text(encoding="utf-8")) if _stk_p.exists() else {}
        _seen_keys = set()
        _wait_dir = _h / "local_queue/백로그_큐/대기"
        for _a in _alerts:
            _key = f"{_a.get('scanner')}__{_a.get('kind')}"
            _seen_keys.add(_key)
            _cur = int(_stk.get(_key, {}).get("streak", 0)) + 1
            _issued = bool(_stk.get(_key, {}).get("issued", False))
            if _cur >= 2 and not _issued and _wait_dir.exists():
                _tid = f"AUTO-SCAN-{_key.upper().replace('-', '_').replace('__', '-')[:28]}"
                _tp = _wait_dir / f"{_tid}.md"
                if not _tp.exists():
                    _tp.write_text(
                        f"---\nid: {_tid}\npriority: 2\nstatus: 대기\nready: true\ntarget_file: state/scan_meta_alerts.json\nverify_cmd: python3 ~/.hermes/scripts/ast_bug_scan.py\n---\n"
                        f"# [자동발굴] {_key} ({_cur}회 연속)\n\n"
                        f"## 의도\n- `scan_meta_alerts.json`에서 `{_key}` 경보가 {_cur}회 연속 감지됨.\n\n"
                        f"## 대상파일\n- `state/scan_meta_alerts.json`\n\n"
                        f"## 완료조건\n- 원인 수리 후 해당 검사기 재실행 시 경보 0건.\n",
                        encoding="utf-8",
                    )
                    _issued = True
            _stk[_key] = {"streak": _cur, "issued": _issued, "last_ts": _now}
        for _ok in list(_stk.keys()):
            if _ok not in _seen_keys:
                _stk.pop(_ok, None)
        _stk_p.write_text(_jm.dumps(_stk, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


    return {"ran": _ran, "total_registered": len(_reg.get("scanners", []))}


# ============================================================================
# ENTRY4_FINALIZE_V1: 입구 4칸 검증 + finalizing 600초 보호락 (fcntl.flock)
# 롤백 스위치: ENTRY4_FINALIZE_V1=0
# ============================================================================
REQ4 = ("target_files", "goal_one_line", "verify_cmd", "rollback_flag")
FINALIZING_LEASE_PATH = Path.home() / ".hermes/state/finalizing_leases.json"


def entry4_guard(
    text: str,
    tid: str = "",
    lease_p: Path | None = None,
    owner: str = "",
    set_fin: bool = False,
    now: float | None = None,
) -> tuple[bool, str]:
    import fcntl as _fcntl
    import tempfile as _tempfile
    if os.getenv("ENTRY4_FINALIZE_V1", "1") == "0":
        return True, "disabled_by_env"
    t, s, fm = (now if now is not None else time.time()), (text or "").lstrip("\ufeff").replace("\r\n", "\n"), {}
    if s.startswith("---\n") and (e := s.find("\n---", 4)) != -1:
        for ln in s[4:e].splitlines():
            if ":" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split(":", 1)
                fm[k.strip()] = v.strip().strip('"').strip("'")
    miss = [k for k in REQ4 if not fm.get(k)]
    if miss:
        return False, f"hold_missing_4:{','.join(miss)}"
    if lease_p and tid:
        grace = int(os.getenv("FINALIZING_GRACE_SEC", "600"))
        lock_p = lease_p.with_suffix(".lock"); lock_p.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_p, "a+", encoding="utf-8") as lf:
            _fcntl.flock(lf.fileno(), _fcntl.LOCK_EX)
            try: db = json.loads(lease_p.read_text(encoding="utf-8"))
            except Exception: db = {}
            if set_fin:
                db[tid] = {"owner": owner, "until": t + grace}
                fd, tmp = _tempfile.mkstemp(dir=str(lease_p.parent), prefix=f".{lease_p.name}.", suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as tf: json.dump(db, tf, ensure_ascii=False); tf.flush(); os.fsync(tf.fileno())
                os.replace(tmp, lease_p); return True, f"finalizing_locked:{int(t + grace)}"
            if (ent := db.get(tid) or {}).get("until", 0) > t and ent.get("owner") != owner:
                return False, f"hold_finalizing_until:{int(ent['until'])}"
    return True, "ok"


def set_finalizing_lease(tid: str, owner: str = "", lease_p: Path | None = None, now: float | None = None) -> tuple[bool, str]:
    """기존 티켓(4칸 미기재 구형 포함) done 진입 시에도 600초 마감 보호락을 안전하게 건다."""
    import fcntl as _fcntl
    import tempfile as _tempfile
    if os.getenv("ENTRY4_FINALIZE_V1", "1") == "0" or not tid:
        return True, "disabled_by_env"
    lp = lease_p or FINALIZING_LEASE_PATH
    t = now if now is not None else time.time()
    grace = int(os.getenv("FINALIZING_GRACE_SEC", "600"))
    lock_p = lp.with_suffix(".lock"); lock_p.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_p, "a+", encoding="utf-8") as lf:
        _fcntl.flock(lf.fileno(), _fcntl.LOCK_EX)
        try: db = json.loads(lp.read_text(encoding="utf-8"))
        except Exception: db = {}
        db[tid] = {"owner": owner, "until": t + grace}
        fd, tmp = _tempfile.mkstemp(dir=str(lp.parent), prefix=f".{lp.name}.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as tf: json.dump(db, tf, ensure_ascii=False); tf.flush(); os.fsync(tf.fileno())
        os.replace(tmp, lp)
    return True, f"finalizing_locked:{int(t + grace)}"


def is_finalizing_protected(tid: str, owner: str = "", lease_p: Path | None = None, now: float | None = None) -> tuple[bool, str]:
    if os.getenv("ENTRY4_FINALIZE_V1", "1") == "0" or not tid:
        return False, "disabled"
    lp = lease_p or FINALIZING_LEASE_PATH
    if not lp.exists():
        return False, "no_lease"
    t = now if now is not None else time.time()
    try:
        db = json.loads(lp.read_text(encoding="utf-8"))
        ent = db.get(tid) or {}
        if float(ent.get("until", 0)) > t and (not owner or ent.get("owner") != owner):
            return True, f"hold_finalizing_until:{int(ent['until'])}"
    except Exception:
        pass
    return False, "ok"
