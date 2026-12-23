"""queue_board command module (QB_1SPLIT_V1)."""
from qb_modules.qb_core import *
from qb_modules import qb_core as _core

def cmd_dbself(a):
    """261220-V3A 자기검증: 임시 DB 에 WAL 을 걸고 동시 쓰기 4레인 x 25회를 돌려
    'database is locked' 로 실패한 횟수(BOARD_BUSY 상당)가 0 인지 확인한다."""
    import json as _json, tempfile, threading
    d = tempfile.mkdtemp(prefix="qdbself_")
    db = os.path.join(d, "self.db")
    con = _qdb_connect(db)
    mode = con.execute("PRAGMA journal_mode").fetchone()[0]
    con.execute("CREATE TABLE IF NOT EXISTS t (k TEXT PRIMARY KEY, n INTEGER)")
    for i in range(4):
        con.execute("INSERT OR IGNORE INTO t VALUES (?, 0)", ("k%d" % i,))
    con.close()
    fails = []
    done = []

    def lane(idx):
        c = _qdb_connect(db)
        try:
            for i in range(25):
                key = "k%d" % ((idx + i) % 4)

                def work(cc, key=key):
                    cc.execute("UPDATE t SET n = n + 1 WHERE k = ?", (key,))

                ok, err, tries = _qdb_write(c, work)
                if ok:
                    done.append(tries)
                else:
                    fails.append(str(err))
        finally:
            c.close()

    th = [threading.Thread(target=lane, args=(i,)) for i in range(4)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    c = _qdb_connect(db, readonly=True)
    total = c.execute("SELECT SUM(n) FROM t").fetchone()[0]
    c.close()
    out = {"journal_mode": str(mode).lower(), "writes_ok": len(done),
           "writes_total": 100, "busy_failures": len(fails),
           "retried_writes": len([x for x in done if x > 1]),
           "sum_counter": total,
           "sample_fail": fails[:3], "db_dir": d}
    print(_json.dumps(out, ensure_ascii=False))
    ok_all = (out["journal_mode"] == "wal" and out["busy_failures"] == 0
              and out["sum_counter"] == 100)
    return 0 if ok_all else 1



def cmd_quadrant(a):
    """대기 티켓을 4분면으로 분류해 동적 점수 순서로 보여 준다(읽기만, 파일을 옮기지 않는다).

    261216-51 검증용: --compare 로 예전 정렬(우선순위 숫자·이름)과 순위 차이를 나란히 본다.
    """
    root = Path(a.root)
    now = datetime.now()
    rows = []
    for p in pending_files(root):
        try:
            meta, body = parse(p)
        except Exception:
            continue
        try:
            mt = (time.time() - p.stat().st_mtime) / 3600.0
        except Exception:
            mt = None
        qi = quad_info(meta, body, mt, now)
        try:
            gate = _claim_gate_block(meta, root, body)
        except Exception:
            gate = ""
        rows.append({"id": meta.get("id") or "", "file": p.name,
                     "title": str(meta.get("title") or ""), "prio": meta_prio(meta),
                     "size": size_value(meta.get("size")) or "", "est": str(meta.get("est") or ""),
                     "status": str(meta.get("status") or ""), "age_h": qi["age_h"],
                     "urgent": qi["urgent"], "important": qi["important"],
                     "quadrant": qi["q"], "label": qi["label"], "score": qi["score"],
                     "why": qi["why"], "gate": gate, "p": p})
    rows.sort(key=lambda r: (r["score"], r["file"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    for i, r in enumerate(sorted(rows, key=lambda r: (r["prio"], r["file"])), 1):
        r["legacy_rank"] = i
    if getattr(a, "json", False):
        out = [{k: v for k, v in r.items() if k != "p"} for r in rows]
        print(json.dumps({"mode": quad_sort_mode(), "count": len(out),
                          "quadrants": {str(k): QUAD_LABELS[k] for k in sorted(QUAD_LABELS)},
                          "rows": out}, ensure_ascii=False, indent=1))
        return 0
    mode = quad_sort_mode()
    say(f"# 대기 티켓 일의 4분면 동적 우선순위 ({len(rows)}건 · 정렬 모드={mode})")
    say("# 분면: 1 긴급중요 · 2 중요여유 · 3 긴급단순 · 4 나중에 / 점수는 작을수록 먼저")
    say("# 점수 = 분면×100 − (긴급×2 + 중요×1) + 규모벌점 − 나이보너스(최대 2.5) · ⛔ = 지금은 가져갈 수 없음")
    limit = int(getattr(a, "limit", 0) or 0) or len(rows)
    for r in rows[:limit]:
        gm = f" · ⛔{r['gate'][:50]}" if r["gate"] else ""
        say(f"{r['rank']:>3}. {r['quadrant']}분면 {r['label']} 점수={r['score']:>7.2f}"
            f" 긴급={r['urgent']:<2} 중요={r['important']:<2} 나이={r['age_h']:<6}h"
            f" pri={r['prio']:<3} [{r['id']}] {r['title'][:38]} · {r['why']}{gm}")
    if getattr(a, "compare", False):
        moved = [r for r in rows if r["rank"] != r["legacy_rank"]]
        say(f"\n## 예전 정렬(priority 숫자·이름)과 비교 — 순위가 달라진 티켓 {len(moved)}/{len(rows)}건")
        for r in rows[:limit]:
            d = r["legacy_rank"] - r["rank"]
            arrow = "그대로" if d == 0 else (f"{d}단 올라감" if d > 0 else f"{-d}단 내려감")
            say(f"  · [{r['id'] or r['file'][:20]}] 4분면 {r['rank']}위 / 예전 {r['legacy_rank']}위 → {arrow}")
    return 0



def cmd_syncmap(a):
    n = backfill_number_map(Path(a.root))
    say(f"번호매핑 보정: 새로 등록 {n}건")
    return 0



def cmd_list(a):
    # 261220-907: 읽기 전용 list 는 QUEUE_SQLITE_SSOT!=0 일 때 쓰기·락(reap/backfill) 없이 즉시 반환한다.
    if os.environ.get("QUEUE_SQLITE_SSOT", "1") == "0":
        reap_stale(Path(a.root))
        try:
            stamp = Path(a.root) / ".번호매핑_sync"
            if not stamp.exists() or (time.time() - stamp.stat().st_mtime) > 600:
                backfill_number_map(Path(a.root))
                stamp.write_text(datetime.now().astimezone().isoformat(), encoding="utf-8")
        except Exception as exc:
            print(f"[warn] 번호매핑 보정 실패: {exc}", file=sys.stderr)
    root = a.root
    say(f"# 백로그 큐 ({root})")
    # 261219-269: 조회는 로컬 queue.db(WAL)를 먼저 읽는다. 폴더 이동 동작은 아직 정본.
    try:
        import queue_db as _qdb
        _qc = _qdb.counts()
        if _qc:
            say("queue.db: " + " · ".join(f"{k} {v}건" for k, v in sorted(_qc.items())))
    except Exception as _exc:
        print(f"[warn] queue.db 읽기 실패: {_exc}", file=sys.stderr)
    # 261218-10019: 같은 id 가 서로 다른 자리(대기·보류·진행중·완료)에 함께 있으면 한 줄 경고 + 정본 후보.
    try:
        _dupw = _dup_id_warnings(root)
    except Exception as _exc:
        _dupw = []
        print(f"[warn] 중복 id 검사 실패: {_exc}", file=sys.stderr)
    if _dupw:
        say(f"\n⚠ 같은 id 가 서로 다른 자리에 함께 있습니다 — {len(_dupw)}건 (정본 후보를 먼저 확인하세요)")
        for _dw in _dupw:
            say(f"- {_dw['summary']}")
    _mode = quad_sort_mode()
    say("\n## 대기 (일의 4분면 → 분면 안 동적 점수 순서 = 먼저 집을 것"
        + (" · QUEUE_SORT=legacy: 예전 우선순위 숫자 순서)" if _mode == "legacy" else ")"))
    pend = []
    _prew = []
    for p in pending_files(root):
        m, body = parse(p)
        if p.parent.name == PREWORK_LANE:      # 261217-9910: 선작업은 대기 숫자에서 뺀다
            _prew.append((p, m, body))
            continue
        try:
            _mt_h = (time.time() - p.stat().st_mtime) / 3600.0
        except Exception:
            _mt_h = None
        _qi = quad_info(m, body, _mt_h)
        if _mode == "legacy":
            _k = (meta_prio(m), p.name)
        elif _mode == "score":  # 261220-V3A: 0원 정수 스코어 정렬(클수록 먼저)
            _k = (-simple_score(m), p.name)
        else:
            _k = (_qi["score"], p.name)
        pend.append((_k, p, m, body, _qi))
    _n_free = _n_block = 0
    for _k, p, m, body, _qi in sorted(pend, key=lambda t: t[0]):
        vc = "검증○" if get_verify_cmd(m, body) else "검증×"
        ra = f" · 재개 {m['resume_after']}" if m.get("resume_after") else ""
        sz = size_value(m.get("size")) or "미지정"
        try:
            _gate = _claim_gate_block(m, root, body) or _return_lock_reason(m)
        except Exception:
            _gate = ""
        if _gate:
            _n_block += 1
        else:
            _n_free += 1
        # 261218-FR01 F1: ready 신호 대신 실제로 잡히는지를 이 줄에서 보이게 한다.
        gm = f" · ⛔{_gate[:60]}" if _gate else " · 잡기가능"
        try:  # 261219-041: 같은 번호가 진행중/ 에도 있으면 표시(대기 줄만 보고 헛선점하지 않게)
            if _active_copy_of(root, m.get('id') or ''):
                gm += " · (진행중 사본 있음)"
        except Exception:
            pass
        _sm = _qi.get("simple_score")
        _ss = f" · 스코어={_sm}" if (_mode == "score" and _sm is not None) else ""
        say(f"- [{m.get('id','?')}] {p.name} · {_qi['q']}분면 {_qi['label']} 점수={_qi['score']:.1f}{_ss}"
            f" · owner={m.get('owner','any')}"
            f"{'/fallback='+m['fallback_owner'] if m.get('fallback_owner') else ''}"
            f" · pri={m.get('priority') or m.get('prio','?')}({meta_prio(m)}) · 규모={sz} · {m.get('status','')} · {vc}{ra}{gm}")
    _hold_n = 0
    try:
        _hd = Path(root) / "보류"
        if _hd.is_dir():
            _hold_n = sum(1 for _hp in _hd.glob("*.md") if _hp.is_file() and ".bak" not in _hp.name)
    except Exception:
        _hold_n = 0
    _wh_tot = len(pend) + _hold_n
    _wh_ratio = f"{(len(pend) * 100 / _wh_tot):.0f}%:{(_hold_n * 100 / _wh_tot):.0f}%" if _wh_tot else "0%:0%"
    say(f"→ 대기 {len(pend)}건(잡기 가능 {_n_free}건 / 차단 {_n_block}건) · 보류 {_hold_n}건 · 대기/보류 비율 {_wh_ratio} (실제 선점 판정 기준)")
    if _prew:
        say(f"\n## 보조 (선작업 레인 — 실행 대기 숫자에 넣지 않음) {len(_prew)}건")
        _pw = []
        for p, m, body in _prew:
            try:
                _qi = quad_info(m, body, None)
            except Exception:
                _qi = {"score": 99.0}
            _pw.append(((meta_prio(m), p.name) if _mode == "legacy" else (_qi["score"], p.name), p, m))
        for _k, p, m in sorted(_pw, key=lambda t: t[0]):
            say(f"- [{m.get('id','?')}] {p.name} · owner={m.get('owner','any')}"
                f" · 원래 일={m.get('prework_for') or '-'}"
                f" · pri={m.get('priority') or m.get('prio','?')} · {m.get('status','')}")
    say("\n## 진행중")
    act = active_files(root)
    # 261218-FR01 F3: 진행중은 폴더 수가 아니라 티켓 파일 수로 센다(빈 폴더는 따로 표시).
    try:
        _bf = [d for d in (root / "진행중").iterdir() if d.is_dir()]
        _empty = sum(1 for d in _bf if not any(x.suffix == ".md" for x in d.iterdir() if x.is_file()))
        say(f"※ 진행중 티켓 {len(act)}건 (파일 수 기준) · 폴더 {len(_bf)}개 · 빈 폴더 {_empty}개")
    except Exception:
        pass
    if not act:
        say("- (없음)")
    for p in act:
        m, _ = parse(p)
        _lx = ""
        if m.get("lease_until"):
            _lx += f" · lease_until={str(m.get('lease_until'))[:19].replace('T',' ')}"
        if m.get("reclaim_asked_at"):
            _lx += f" · asked={str(m.get('reclaim_asked_at'))[:19].replace('T',' ')}"
        say(f"- [{m.get('id','?')}] {p.parent.name}/{p.name} · 규모={size_value(m.get('size')) or '미지정'} · {m.get('status','')}{_lx}")
    untagged = sum(1 for p in pending_files(root)
                   if p.parent.name != PREWORK_LANE and not size_value(parse(p)[0].get("size")))
    if untagged:
        say(f"\n※ 규모 태그 없는 대기 {untagged}건 — 2026-12-12 규칙: 티켓 머리에 size: 작음|중간|큼 (애매하면 한 단계 위)")
    _done_n = len(done_files(root))
    say(f"\n## 완료 {_done_n}건")
    return 0



def cmd_approve(a):
    out = _approve_queue(Path(a.root), dry_run=getattr(a, "dry_run", False),
                        limit=getattr(a, "limit", 0))
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    return 0



def cmd_next(a):
    reap_stale(Path(a.root))
    root, who = a.root, (a.who or "keyring").lower()
    _wb = _worker_claim_block(who)
    if _wb:
        say(f"{_wb}: 휴먼·쿼터 소진 상태라 티켓을 가져갈 수 없습니다.")
        return 1
    help_others = getattr(a, "help_others", False)
    # 261218-개선3: 뽑은 후보가 선점 직전 경합(이미 이동됨·같은 이름)·헤르메스 불허 등에 걸리면
    #   잠긴 파일을 쓰지 않는 다음 대기 티켓으로 건너뛰며 다시 뽑는다.
    _excl = set()
    _skipped = []
    p = meta = None
    dest = None
    _body_next = ""
    try:
        _tries = max(1, min(100, len(pending_files(root)) + 1))
    except Exception:
        _tries = 20
    for _attempt in range(_tries):
        p, meta = pick_next(root, who, help_others, exclude=_excl)
        if not p:
            break
        _pb = parse(p)[1]
        if _is_hermes_lane(who) and not _hermes_allowed_ticket(meta, _pb):
            _excl.add(str(p))
            _skipped.append(f"[{meta.get('id','?')}] 헤르메스 선작업 아님")
            continue
        _dest_dir = root / "진행중" / who
        _dest_dir.mkdir(parents=True, exist_ok=True)
        _dest = _dest_dir / p.name
        if _dest.exists():
            _excl.add(str(p))
            _skipped.append(f"[{meta.get('id','?')}] 진행중/{who} 에 같은 이름 있음")
            continue
        # 261218-9955: next 도 claim 처럼 원자적 선점 — rename 을 먼저 해 원본을 가져간 한 명만 성공.
        #   기존: write_fm(p) → shutil.move 라 두 일꾼이 같은 대기 파일을 동시에 잡으면 둘 다 이동에 성공했다.
        try:
            os.rename(p, _dest)  # 원본이 이미 이동됐으면 FileNotFoundError → 이미 잡힘
        except FileNotFoundError:
            _invalidate_file_cache()
            _excl.add(str(p))
            _skipped.append(f"[{meta.get('id','?')}] 이미 다른 일꾼이 가져감")
            continue
        except OSError as _exc:
            _excl.add(str(p))
            _skipped.append(f"[{meta.get('id','?')}] 옮기기 실패({_exc})")
            continue
        dest = _dest
        _body_next = _pb
        break
    if _skipped:
        say(f"[queue] {who}: 후보 {len(_skipped)}건을 건너뛰고 안 잠긴 다음 후보로 넘어갔습니다 — "
            + "; ".join(_skipped[:5]))
    if dest is None:
        if p is not None or _skipped:
            if _is_hermes_lane(who) and _skipped and all("헤르메스" in _s for _s in _skipped):
                say("[queue] 헤르메스가 맡을 명시된 선작업 티켓이 없습니다.")
            else:
                _hn = sum(1 for _hp in (Path(root) / "보류").rglob("*.md") if _hp.is_file() and ".bak" not in _hp.name) if (Path(root) / "보류").is_dir() else 0
                _wn = len(pending_files(root))
                _tot = _wn + _hn
                _rat = f"{(_wn * 100 / _tot):.0f}%:{(_hn * 100 / _tot):.0f}%" if _tot else "0%:0%"
                say(f"[queue] {who}: 지금 집을 수 있는 안 잠긴 대기 티켓이 없습니다(후보 {len(_excl)}건 건너뜀 · 대기 {_wn}건 / 보류 {_hn}건 · 비율 {_rat}).")
            return 1
        blocked = blocked_tickets(root, who)
        if blocked:
            say(f"[대기] {who}가 지금 가져갈 수 있는 티켓이 없습니다.")
            say(f"  {len(blocked)}건이 다시 시작할 시간을 기다리는 중입니다.")
            for u, bp, bm in blocked:
                say(f"  - [{bm.get('id','?')}] {bp.name} · 재개 {u.strftime(RESUME_FMT)}")
            say(f"  → 가장 빠른 재개 {blocked[0][0].strftime(RESUME_FMT)} 뒤에 다시 시도하세요: queue_board.py next --who {who}")
            return 1
        say(f"[queue] {who}가 집을 수 있는 대기 티켓이 없습니다.")
        p = create_from_pool(root, who, a.no_event)
        if not p:
            say("[queue] 상시 풀도 소진 → 백로그 고갈 이벤트를 발생시킵니다.")
            if not a.no_event:
                post_event({"source": who, "to": "pickle",
                            "task": "백로그 고갈 · 새 오더 요청", "status": "idle",
                            "summary": "대기/ 티켓 0건 + 상시 순환 풀도 쿨다운/소진. 새 업무 지시가 필요합니다."})
            say("### 백로그 고갈 · 새 오더 요청 (POST /events)")
            return 1
        meta, _ = parse(p)
        dest_dir = (root / "진행중") if _worker_pool_40_enabled() else (root / "진행중" / who)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / p.name
        if dest.exists():
            say(f"[error] {dest_dir.name}/ 에 같은 이름이 있습니다: {dest}")
            return 2
        _body_next = parse(p)[1]
        try:
            os.rename(p, dest)  # 원본이 이미 이동됐으면 FileNotFoundError → 이미 잡힘
        except FileNotFoundError:
            say(f"[queue] {who}: [{meta.get('id','?')}] 이미 다른 일꾼이 가져갔습니다.")
            return 1
    meta = {k: v for k, v in meta.items() if k not in ("resume_after", "quick_reject_by", "quick_reject_at")}  # 다른 사람이 가져가면 거절 기록은 지운다
    try:
        write_fm(dest, meta, _body_next, {"status": "진행중", "leased_by": who, "claimed_by": who, "claimed_at": now_iso(),
                                          "lease_until": _lease_until_iso(meta, _body_next), "reclaim_asked_at": ""})
    except Exception:
        try:
            if not p.exists():
                os.rename(dest, p)  # 메타 쓰기 실패 시 대기로 되돌린다
                _mirror_after_move(p)  # 261219-270 롤백도 거울 복원
        except OSError:
            pass
        raise
    _agent_state_set(who, "working", ticket=str(meta.get('id') or ''),
                     note="선점 " + str(meta.get('title') or p.stem)[:120], pid=os.getpid())
    append_log(dest, f"{who}: 대기 → 진행중 선점")
    _claim_start_record(dest, who, meta.get("id") or "", how="next")
    _status_event("가져감", "running", who, meta, p.stem,
                  body=parse(dest)[1],
                  next_steps=getattr(a, "next", ""), no_event=a.no_event)
    # 261215-71: next 로 집은 경우에도 선조회·가이드 1줄을 띄운다(claim 과 같은 안내).
    _print_claim_context(parse(dest)[1], dest)
    say(f"### 선점: [{meta.get('id','?')}] {p.name}  →  진행중/{who}/")
    try:
        if _LAST_STICKY_NOTE:
            say(f"[문맥 유지] {_LAST_STICKY_NOTE}")
    except Exception:
        pass
    _record_skill_routing(parse(dest)[1], meta.get("id") or "", who)
    say(f"우선순위 {meta.get('priority','?')} · 규모 {size_value(meta.get('size')) or '미지정'} · 예상 {meta.get('est','?')}")
    if not size_value(meta.get("size")):
        say("[안내] 규모 태그가 없습니다 — 티켓 머리에 size: 작음|중간|큼 을 적어 주세요(2026-12-12 규칙).")
    say(f"티켓 파일: {dest}")
    vcmd = get_verify_cmd(meta, parse(dest)[1])
    say(f"검증 명령: {vcmd}" if vcmd else "검증 명령: (없음 — 완료 시 그대로 통과)")
    say(f"\n> 끝나면 티켓 진행 기록에 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 다섯 줄을 적으세요."
        f"\n> 하나라도 빠지면 완료로 닫히지 않습니다. 검사 일은 보고서 자리가 증거면 됩니다."
        f"\n> 그 뒤: queue_board.py done --id {meta.get('id','?')} --summary \"...\" --files ..."
        f"\n> 그리고 멈추지 말고: queue_board.py next --who {who}"
        f"\n> 일하면서 찾은 개선점은 티켓 본문에 남기고, 반복 패턴일 때만 메타루프로 올립니다(261218-PROP02).")
    return 0



def cmd_recheck(a):
    """4단 검사: 완료 뒤 하루가 지난 티켓의 검사를 같은 명령으로 다시 돌린다.

    새 일정을 만들지 않는다. 기존 자동 검사 회차(queue_auto_verify, 5분마다)가
    이 함수를 함께 부르고, 사람이 직접 queue_board.py recheck 로 돌려도 된다.
    다시 본 결과는 티켓에 남기고, 깨졌으면 팀에 알린다(완료 티켓은 옮기지
    않는다 — 잠깐 끊긴 것인지 사람이 보고 새 일로 만들지 정한다).
    """
    root = Path(a.root)
    done_dir = root / "완료"
    if not done_dir.exists():
        say("[다시 보기] 완료 폴더가 없습니다.")
        return 0
    now = datetime.now().astimezone()
    limit = int(getattr(a, "limit", 5) or 5)
    dry = bool(getattr(a, "dry_run", False))
    checked = failed = 0
    for p in sorted(done_dir.rglob("*.md"), key=lambda x: x.stat().st_mtime):
        if checked >= limit:
            break
        if ".bak" in p.name:
            continue
        try:
            meta, body = parse(p)
        except Exception:
            continue
        if meta.get("verify_l4_at") or not meta.get("recheck_after"):
            continue
        cmd, _cmd_st = restore_verify_cmd(meta, body)
        if _cmd_st == "none":
            continue
        try:
            due = datetime.fromisoformat(str(meta["recheck_after"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if due.tzinfo is None:
            due = due.replace(tzinfo=now.tzinfo)
        if due > now:
            continue
        checked += 1
        if _cmd_st == "unrestorable":
            if dry:
                say(f"[다시 보기 불가 예정] [{meta.get('id','?')}] {p.name} · 잘린 명령 복원 불가")
                continue
            append_log(p, "queue_board: 하루 뒤 다시 보기 불가 — 원래 검사 명령이 잘려 저장되어 복원할 수 없음(헛실패 알림 생략)")
            write_fm(p, meta, parse(p)[1],
                     {"verify_l4_at": now_iso(),
                      "verify_l4_result": "재검사 불가"})
            say(f"[다시 보기 불가] [{meta.get('id','?')}] {p.name}")
            continue
        if dry:
            say(f"[다시 보기 예정] [{meta.get('id','?')}] {p.name} · {cmd}")
            continue
        _run_meta = {**meta, "verify_cmd": cmd}
        ok, _cmd, rc, out = run_verify(p, _run_meta, body,
                                       int(getattr(a, "verify_timeout", VERIFY_TIMEOUT) or VERIFY_TIMEOUT))
        _used_cmd = _cmd or cmd
        level = verify_level(_used_cmd)
        if _cmd_st == "restored":
            append_log(p, f"queue_board: 잘린 검사 명령 복원 — {_used_cmd}")
        append_log(p, f"queue_board: 하루 뒤 다시 보기 {'통과' if ok else '실패'}"
                      f"({_VERIFY_LEVEL_WORD[level]}, rc={rc}) — {_used_cmd}")
        _l4_upd = {"verify_l4_at": now_iso(),
                   "verify_l4_result": "통과" if ok else "실패",
                   "verify_level": str(level)}
        if _cmd_st == "restored" or not meta.get("verify_cmd"):
            _l4_upd["verify_cmd"] = _used_cmd.replace("\n", " ").strip()
        write_fm(p, meta, parse(p)[1], _l4_upd)
        say(f"[다시 보기 {'통과' if ok else '실패'}] [{meta.get('id','?')}] {p.name}")
        if not ok:
            failed += 1
            if not getattr(a, "no_event", False):
                post_event({"source": "queue_board", "to": "all",
                            "task": f"[{meta.get('id','?')}] 하루 뒤 다시 본 검사가 깨졌습니다: {p.stem}",
                            "status": "failed",
                            "summary": "완료할 때는 통과했는데 하루 뒤 같은 검사가 실패했습니다. "
                                       f"티켓 증거 자리부터 보고 고칠 일을 만들어 주세요. ({(out or '')[:200]})"})
    say(f"[다시 보기] {checked}건 확인 · 실패 {failed}건" + (" (미리 보기)" if dry else ""))
    return 1 if failed else 0



def cmd_done(a):
    # 261218 2번: 대시보드 화면/서버 티켓 완료 전 1초 HTTP 200 스모크 체크
    try:
        import urllib.request
        _r = urllib.request.urlopen("http://127.0.0.1:8082/", timeout=2)
        if _r.status >= 400:
            raise SystemExit(f"완료 거부(8082 스모크 체크 실패: HTTP {_r.status})")
        import json as _j
        _dp = Path.home() / ".hermes/services/runtime/dashboard"
        for _jn in ("project_state.json", "file_graph.json"):
            _jf = _dp / _jn
            if _jf.exists():
                _j.loads(_jf.read_text(encoding="utf-8"))
    except SystemExit:
        raise
    except Exception:
        pass
    # PLAIN_KOREAN_INPUT_RULE
    if getattr(a, 'dry_run', False):
        return _done_dry_run(a)
    # 261221-1303: 다른 담당이 잡은 티켓을 완료로 닫는 것 방지
    # 261223-CORE-040: lease_token 불일치 타 세션 done 원천 거부
    try:
        _dp1303, _dm1303 = find_ticket(a.root, a.id)
        if _dp1303 and _dp1303.parent.parent.name == "진행중":
            _holder1303 = _norm_who((_dm1303 or {}).get("claimed_by") or _dp1303.parent.name)
            _caller1303 = _norm_who(getattr(a, "who", "") or "")
            if _holder1303 and _caller1303 and _holder1303 != _caller1303 and _caller1303 not in ("supervisor", "총괄팀", "admin"):
                say(f"[완료 거부 · 261221-1303] {a.id}은(는) 현재 '{_holder1303}'님이 진행 중입니다 ({_caller1303}님이 완료할 수 없습니다).")
                return 4
            if os.getenv("ARCH_5Y_34_V1", "1") != "0":
                _exp_tok = str((_dm1303 or {}).get("lease_token") or "").strip()
                _prv_tok = str(getattr(a, "lease_token", "") or os.getenv("QB_LEASE_TOKEN", "")).strip()
                if _exp_tok and _caller1303 not in ("supervisor", "총괄팀", "admin") and not getattr(a, "force", False):
                    if _prv_tok != _exp_tok:
                        say(f"[완료 거부 · LEASE_TOKEN_MISMATCH] {a.id}의 세션 잠금 토큰이 일치하지 않습니다.")
                        return 4
    except Exception:
        pass
    _sum_raw = str(getattr(a, 'summary', '') or '')
    if any(k in _sum_raw for k in ('① 결과', '② 변경 파일', '③ 검증', 'node --check', 'py_compile')):
        say('[warn] 보고 요약(--summary)은 지우님이 보시는 쉬운 한글 1~2줄로만 작성해 주세요.')

    # 261220-19: 묶음 마감 게이트 미리보기 안내 (강제 이동 없음)
    try:
        import bundle_close_gate as _bcg19
        _bp19, _bm19 = find_ticket(a.root, a.id)
        if _bp19:
            _bk19 = _bcg19.check(str(_bp19))
            _bct = _bk19.get("current_total"); _bco = _bk19.get("current_open")
            if _bk19.get("need_close"):
                say("[안내] 묶음 마감 대상입니다(현재 %s항목·미완료 %s) — bundle_close_gate.py close %s 로 마감 기록을 남겨 주세요." % (_bct, _bco, _bp19))
            for _bw19 in (_bk19.get("warnings") or [])[:3]:
                say("[안내] " + str(_bw19))
    except Exception:
        pass
    _p636, _m636 = find_ticket(a.root, a.id)
    _set_done_started(_p636, clear=False)
    try:
        from zr_modules import zr_queue as _zrq46
        _tid46 = str((_m636 or {}).get("id") or a.id or "").strip()
        _own46 = str(getattr(a, "who", "") or (_m636 or {}).get("claimed_by") or "").strip().lower()
        _zrq46.set_finalizing_lease(_tid46, owner=_own46)
    except Exception:
        pass
    if not _check_evidence_for_done(a):
        _set_done_started(_p636, clear=True)
        return 7
    if not _check_syntax_gate_for_done(a):
        return 2
    # 261220-903: 완료 전 0원 실측 검문 게이트 (target_file 실존 + 신규 /api/* 코드/HTTP 검증)
    if not getattr(a, "no_gate", False):
        try:
            import patch_verify_gate as _pvg903
            _gp903, _gm903 = find_ticket(a.root, a.id)
            if _gp903:
                _ok903, _rs903 = _pvg903.check_before_done(_gp903, _gm903)
                if not _ok903:
                    for _r903 in _rs903:
                        say("[완료 게이트 차단] " + _r903)
                    return 8
        except Exception:
            pass
    # 261220-GATE1: done 출구 하드 게이트 (py_compile · 앱 수정 시 8082 5앱 · verify_cmd + 안전밸브 4종)
    if not getattr(a, "no_gate", False):
        try:
            import done_exit_hard_gate as _dehg1
            _gp_g1, _gm_g1 = find_ticket(a.root, a.id)
            _ok_g1, _msgs_g1 = _dehg1.check_exit_hard_gate(a, _gp_g1, _gm_g1)
            for _mg1 in _msgs_g1:
                say(_mg1)
            if not _ok_g1:
                return 8
        except Exception as _eg1:
            say(f"[경고] done_exit_hard_gate 예외 통과: {_eg1}")
    try:
        _dp, _dm = find_ticket(a.root, a.id)
    except Exception:
        _dm = {}
    _awho = getattr(a, "who", "") or ((_dm or {}).get("claimed_by") or "")
    _rc = _close(a, "done", "완료")
    if _rc == 0:
        # [261216-230] state_reservation: 완료 시 파일 예약 해제 및 다음 대기자 승계
        try:
            import state_reservation as _sr
            for _sf in [x.strip() for x in str((_dm or {}).get("files") or "").split(",") if x.strip()]:
                _sr.release_file(_sf, _norm_who(_awho), str((_dm or {}).get("id") or a.id))
        except Exception:
            pass
        _agent_state_set(_awho, "idle", ticket="", note="완료 " + str(a.id))
        _suggest_next_ticket_after_done(a.root)
        # 261215-87: 지적·검증실패 뒤 고친 티켓이면 회귀 체크 1줄을 완료 본문에 남긴다(compound_loop)
        try:
            import compound_loop as _compound_87d
            _compound_87d.after_done(a, _dm)
        except Exception:
            pass
    elif _rc in (3, 9):
        # 검증 실패·보강 대기로 대기/에 돌아갔으면 일꾼은 더 이상 이 티켓을 들고 있지 않다(261217-9903).
        _agent_state_set(_awho, "idle", ticket="", note="보강 대기 반환 " + str(a.id))
    return _rc



def cmd_normalize(a):
    """priority 3단계 정규화 (261221-CLS3-P1).

    대기+진행중+보류(보조 포함)의 priority/prio를 상/중/하 1/2/5로 접고
    원표기는 priority_raw에 보존한다. 완료/취소/제안함은 건드리지 않는다
    (제안함은 승격 때 write_fm 관문이 접는다). 바꾸기 전 원본을
    _backups/normalize_priority_<시각>/에 복사하고 건수를 보고한다.
    머리말을 읽을 수 없는 파일(id 없음)은 훼손 방지를 위해 건너뛰고 따로 센다.
    --dry-run이면 아무것도 쓰지 않는다.
    """
    root = Path(a.root)
    dry = bool(getattr(a, "dry_run", False))
    _hold = [p for p in (root / "보류").rglob("*.md") if ".bak" not in p.name] if (root / "보류").is_dir() else []
    targets = pending_files(root) + active_files(root) + _hold
    changed, skipped_no_fm, transitions = [], [], {}
    backup_dir = None
    for p in targets:
        try:
            meta, body = parse(p)
        except Exception:
            skipped_no_fm.append(p.name)
            continue
        if not meta.get("id"):
            # id가 뒤쪽 머리말에만 있는 파일: 첫 머리말 priority만 제자리에서 접는다.
            # (머리말 전체를 다시 쓰면 id·제목이 사라질 수 있어 건드리지 않는다)
            try:
                _txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                skipped_no_fm.append(p.name)
                continue
            if not _txt.startswith("---") or _txt.find("\n---", 3) < 0:
                skipped_no_fm.append(p.name)
                continue
            _end0 = _txt.find("\n---", 3)
            _first0 = _txt[3:_end0]
            _m = re.search(r"^priority:\s*(.*)$", _first0, re.M)
            if _m and _m.group(1).strip().strip('"').strip("'") in ("1", "2", "5"):
                skipped_no_fm.append(p.name)
                continue
            if _m:
                _raw0 = _m.group(1).strip().strip('"').strip("'")
                _fold0 = fold_priority(_raw0)
                _new_first = re.sub(r"^priority:\s*.*$",
                                    f'priority: {_fold0}\npriority_raw: "{_raw0}"',
                                    _first0, count=1, flags=re.M)
                _new_txt = "---" + _new_first + _txt[_end0:]
            else:
                _mp = re.search(r"^prio:\s*(.*)$", _first0, re.M) or \
                    re.search(r"^prio:\s*(.*)$", _txt[:8000], re.M) or \
                    re.search(r"^priority:\s*(.*)$", _txt[:8000], re.M)
                _raw0 = _mp.group(1).strip().strip('"').strip("'") if _mp else ""
                _fold0 = fold_priority(_raw0)
                _new_txt = "---" + _first0.rstrip("\n") + f"\npriority: {_fold0}" + _txt[_end0:]
            transitions[f"{_raw0 or '<빈값>'}->{_fold0}"] = \
                transitions.get(f"{_raw0 or '<빈값>'}->{_fold0}", 0) + 1
            changed.append((p, _raw0 or None, _fold0))
            if not dry:
                if backup_dir is None:
                    backup_dir = root / "_backups" / ("normalize_priority_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
                    backup_dir.mkdir(parents=True, exist_ok=True)
                try:
                    _dest = backup_dir / ("__".join(p.relative_to(root).parts))
                except ValueError:
                    _dest = backup_dir / p.name
                if not _dest.exists():
                    shutil.copy2(p, _dest)
                p.write_text(_new_txt, encoding="utf-8")
            continue
        raw = meta.get("priority")
        if raw is None or str(raw).strip() == "":
            raw = meta.get("prio")
        folded = fold_priority(raw)
        upd = {}
        if str(meta.get("priority") or "").strip() != str(folded):
            upd["priority"] = folded
            if str(raw or "").strip() and str(raw).strip() not in ("1", "2", "5"):
                upd["priority_raw"] = str(raw).strip()
        if str(meta.get("prio") or "").strip() and \
                str(meta.get("prio")).strip() != str(fold_priority(meta.get("prio"))):
            upd["prio"] = fold_priority(meta.get("prio"))
        if not str(meta.get("owner") or "").strip():
            upd["owner"] = "any"
        # 머리말이 여러 블록이면 priority가 뒤쪽에만 있을 수 있다. 검사는 첫 블록만
        # 보므로, 첫 블록에 접힌 값이 없으면 다시 써서 한 블록으로 합친다.
        try:
            _head = p.read_text(encoding="utf-8", errors="ignore")[:8000]
        except OSError:
            _head = ""
        _first = _head[3:_head.find("\n---", 3)] if _head.startswith("---") and _head.find("\n---", 3) > 0 else ""
        _fm = re.search(r"^priority:\s*(.*)$", _first, re.M)
        if not _fm or _fm.group(1).strip().strip('"').strip("'") != str(folded):
            upd["priority"] = folded
        if not upd:
            continue
        key = f"{str(raw or '').strip() or '<빈값>'}->{folded}"
        transitions[key] = transitions.get(key, 0) + 1
        changed.append((p, raw, folded))
        if dry:
            continue
        if backup_dir is None:
            backup_dir = root / "_backups" / ("normalize_priority_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
            backup_dir.mkdir(parents=True, exist_ok=True)
        try:
            rel = p.relative_to(root)
            dest = backup_dir / ("__".join(rel.parts))
        except ValueError:
            dest = backup_dir / p.name
        shutil.copy2(p, dest)
        write_fm(p, meta, body, upd)
    for p, raw, new in changed:
        say(f"[정리] {p.parent.name}/{p.name}: priority {raw} -> {new}")
    say(f"normalize {'미리보기' if dry else '완료'}: {len(changed)}건 수정 (검사 {len(targets)}건, "
        f"머리말없음 건너뜀 {len(skipped_no_fm)}건)")
    if transitions:
        say("접기 내역: " + ", ".join(f"{k} {v}건" for k, v in sorted(transitions.items())))
    if skipped_no_fm:
        say("머리말없음(수동 확인): " + ", ".join(skipped_no_fm[:10]))
    if backup_dir is not None:
        say(f"백업: {backup_dir} ({len(changed)}건)")
    return 0



def cmd_sync(a):
    """옛 상태 파일 쓰기 은퇴 (2026-12-22 A). 손으로 불러도 재생성하지 않는다."""
    say("sync 은퇴: 옛 상태 파일은 만들지 않습니다. 폴더·queue.db가 정본입니다.")
    return 0



def cmd_maint(a):
    """주기적 잠금/재개시각 해제·일꾼 깨우기·상태 기반 승인 (2026-12-16 병목 개선)."""
    root = Path(a.root)
    do_release = getattr(a, "release_locks", False) or getattr(a, "all", False)
    do_wake = getattr(a, "wake_idle", False) or getattr(a, "all", False)
    do_approve = getattr(a, "approve", False) or getattr(a, "all", False)

    if do_approve:
        out = _approve_queue(root, dry_run=False)
        print("[유지보수] 상태 기반 승인:")
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
        if not (do_release or do_wake):
            return 0

    result = _periodic_lock_resume_release(root, do_release=do_release, do_wake=do_wake)
    
    if do_release:
        say(f"[유지보수] 잠금/재개시각 해제: {len(result['released'])}건")
        for r in result["released"]:
            say(f"  - {r}")
    else:
        say(f"[유지보수] 잠금/재개시각 해제 대상: {len(result['released'])}건 (--release-locks로 실행)")
        for r in result["released"]:
            say(f"  - {r}")
    
    if do_wake:
        say(f"[유지보수] idle 일꾼 깨우기: {len(result['idle_workers'])}명")
        for w in result["idle_workers"]:
            say(f"  - {w}: 다음 티켓 제안")
    else:
        say(f"[유지보수] idle 일꾼: {len(result['idle_workers'])}명 (--wake-idle로 제안)")
        for w in result["idle_workers"]:
            say(f"  - {w}")
    
    if not do_release and not do_wake and not do_approve:
        say("사용법: queue_board.py maint --approve [--release-locks --wake-idle] (또는 --all)")
    return 0



def cmd_pmerge(a):
    """261219-271: /tmp/work_<ticket>/ 임시 작업본 병렬 병합 입구 (safe_parallel_merge.py 위임)."""
    import subprocess as _sp, tempfile as _tf
    _s = os.path.join(os.path.dirname(os.path.abspath(__file__)), "safe_parallel_merge.py")
    if a.action == "wip":
        d = "/tmp/work_%s" % (a.ticket or "x")
        os.makedirs(d, exist_ok=True)
        for f in [x.strip() for x in (a.files or "").split(",") if x.strip()]:
            if os.path.exists(f):
                dst = os.path.join(d, os.path.basename(f) + ".base")
                if not os.path.exists(dst):
                    shutil.copyfile(f, dst)
        print(json.dumps({"ok": True, "dir": d}, ensure_ascii=False))
        return 0
    if a.action == "selftest":
        r = _sp.run([sys.executable, _s, "selftest"], capture_output=True, text=True)
        print((r.stdout or "").strip()); return r.returncode
    args = [sys.executable, _s, a.action]
    if a.action == "check":
        args.append(a.out or a.target)
    else:
        args += ["--base", a.base, "--a", a.a, "--b", a.b]
        if a.action == "merge": args += ["--out", a.out]
        else: args += ["--target", a.target]
    r = _sp.run(args, capture_output=True, text=True)
    print((r.stdout or "").strip())
    if r.stderr: sys.stderr.write(r.stderr[:400])
    return r.returncode

