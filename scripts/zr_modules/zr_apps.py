"""zero_routines domain module: zr_apps (17 routines, ZR_4SPLIT_V1)."""
from zr_modules.zr_core import *
from zr_modules.zr_core import _entry_signal_text, _gdrive_advisory_md, _gdrive_cmd, _gdrive_due, _gdrive_remote, _gdrive_replyask_process, _gdrive_state_load, _gdrive_state_save, _heavy_due, _heavy_mark, _heavy_skip, _heavy_skip_mesh, _is_real_notify, _mesh_build, _notify_cmd, _radar_sent_recently, _run, _run_zero_script  # [AUTO_PRIV_FIX]
from zr_modules import zr_core as _core

def r04_music_unplayable(apply=False):
    # 261219 AA037 후속: 후보 목록(music_recover_candidates.json)도 같이 갱신해야
    # AA037 'exec 연결' 이 실제로 산출물을 남긴다.
    code, out = _run([PY, SCRIPTS + "/zero_music_match.py", "--report-only", "--candidates"], 90)
    txt = out.splitlines()[-1] if out.strip() else "응답없음"
    return {"name": "r04_music_unplayable", "field": "앱", "ok": code == 0,
            "summary": "MuseWave 가사·메타 점검: " + txt[:180], "detail": []}



def r09_life_expiry(apply=False):
    """생활 데이터의 만료·기변·DIA 변화 후보를 훑는다(읽기만)."""
    cands = []
    for fn in ("life_items.json", "life_expiry.json", "subscriptions.json"):
        p = os.path.join(DASH, "data", fn)
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        rows = d if isinstance(d, list) else d.get("items", d.get("rows", []))
        if isinstance(rows, list):
            for r in rows:
                if isinstance(r, dict):
                    exp = str(r.get("expires") or r.get("expiry") or r.get("next") or "")
                    if re.match(r"\d{4}-\d{2}-\d{2}", exp):
                        try:
                            dd = datetime.strptime(exp[:10], "%Y-%m-%d").date()
                            if (dd - date.today()).days <= 30:
                                cands.append("%s %s" % (r.get("name", fn), exp[:10]))
                        except ValueError:
                            pass
    # 교번 DIA 변화: shift_data.json 의 내일 다이아가 오늘과 다른지
    dia = ""
    try:
        sd = json.load(open(os.path.join(DASH, "shift_data.json"), encoding="utf-8"))
        if isinstance(sd, dict) and sd.get("today"):
            dia = "교번 today=%s" % str(sd.get("today"))[:40]
    except Exception:
        pass
    return {"name": "r09_life_expiry", "field": "생활·돈", "ok": True,
            "summary": "30일 내 만료 후보 %d건 %s" % (len(cands), dia), "detail": cands[:6]}



def r10_line2_sync(apply=False):
    code, out = _run([PY, SCRIPTS + "/shift_line2_sync.py"], 120)
    tail = out.splitlines()[-1] if out.strip() else ""
    # 261220: BUSAN_SUBWAY_KEY 미설정은 '고장'이 아니라 '미구성'이다.
    #   키가 없으면 이 루틴 하나 때문에 30종 전체가 실패(exit 1)로 뒤집혀
    #   zero-routines.service 가 매 회차 실패 → self-heal 재시작 루프가 돌았다.
    if "no serviceKey" in tail:
        return {"name": "r10_line2_sync", "field": "생활·돈", "ok": True,
                "summary": "건너뜀 — BUSAN_SUBWAY_KEY 미설정(설정 시 자동 수집)", "detail": []}
    return {"name": "r10_line2_sync", "field": "생활·돈", "ok": code in (0,),
            "summary": "2호선 시각표 캐시: " + tail[:160], "detail": []}



def r11_study_today10(apply=False):
    """AA038: 공부앱 오늘의 10문제를 0토큰으로 생성(정답 있는 문항만, 날짜 시드 고정)."""
    code, out = _run([PY, SCRIPTS + "/study_weak_plan.py", "today10"], 60)
    tail = out.splitlines()[-1] if out.strip() else ""
    if not tail and out.strip():
        tail = out.strip().splitlines()[-1]
    gn_flag = "--apply" if apply else "--dry-run"
    gn_code, gn_out = _run([PY, SCRIPTS + "/study_goodnotes_sync.py", gn_flag], 90)
    gn_tail = gn_out.splitlines()[-1] if gn_out.strip() else f"rc={gn_code}"
    return {"name": "r11_study_today10", "field": "생활·돈", "ok": code in (0,),
            "summary": "공부앱 오늘의 10문제: " + tail[:100] + " · 굿노트: " + gn_tail[:60], "detail": []}



def r20_field_quiz(apply=False):
    """261219-919: 2호선 비상 6종 → 공부앱 1일 1실무 퀴즈(study_field_quiz.json) 생성."""
    code, out = _run([PY, SCRIPTS + "/study_field_quiz.py"], 60)
    tail = out.splitlines()[-1] if out.strip() else ""
    return {"name": "r20_field_quiz", "field": "생활·돈", "ok": code in (0,),
            "summary": "공부앱 1일 1실무 퀴즈: " + tail[:160], "detail": []}



def check_derived_freshness(sources=None, derived=None, grace_sec=300, now_epoch=None):
    """261222-TZ-01: 파생물 낡음 검사. 내부 비교는 epoch(int) 단일 기준.

    실경로 바인딩(실측): shift_morning.json 의 원본은 shift_dia.db 가 아니라
    shift_data.json + shift_src/modules/00-core.js 다(생성기 shift_morning_brief.py).
    원본이 파생물보다 grace_sec(기본 300초=5분) 넘게 새로우면 낡음으로 본다.
    FRESHNESS_GATE_V1=0 이면 즉시 OFF(검사 생략, ok=True).
    """
    import time as _time
    if os.environ.get("FRESHNESS_GATE_V1", "1") == "0":
        return {"ok": True, "skipped": True, "summary": "FRESHNESS_GATE_V1=0 검사 생략"}
    if sources is None:
        sources = [os.path.join(DASH, "shift_data.json"),
                   os.path.join(DASH, "shift_src", "modules", "00-core.js")]
    if derived is None:
        derived = os.path.join(DASH, "data", "shift_morning.json")
    now = int(now_epoch if now_epoch is not None else _time.time())
    try:
        derived_epoch = int(os.path.getmtime(derived))
    except OSError:
        return {"ok": False, "derived": derived, "summary": "파생물 없음: " + derived}
    stale = []
    for src in sources:
        try:
            src_epoch = int(os.path.getmtime(src))
        except OSError:
            stale.append({"source": src, "missing": True})
            continue
        lag = src_epoch - derived_epoch
        if lag > int(grace_sec):
            stale.append({"source": src, "source_epoch": src_epoch,
                          "derived_epoch": derived_epoch, "lag_sec": lag})
    age = now - derived_epoch
    if stale:
        return {"ok": False, "derived": derived, "derived_epoch": derived_epoch,
                "age_sec": age, "grace_sec": int(grace_sec), "stale": stale,
                "summary": "파생물 낡음 %d건 (유예 %d초 초과): %s" % (
                    len(stale), int(grace_sec),
                    ", ".join(os.path.basename(s["source"]) for s in stale))}
    return {"ok": True, "derived": derived, "derived_epoch": derived_epoch,
            "age_sec": age, "grace_sec": int(grace_sec), "stale": [],
            "summary": "파생물 신선 (원본 대비 유예 %d초 안, 파생 나이 %d초)" % (int(grace_sec), age)}


def r12_dia_db_build(apply=False):
    """AA036: 교번표 DIA JSON -> SQLite DB 자동 갱신(shift_db_build). JSON 이 DB 보다 새로울 때만 다시 빌드."""
    js = os.path.join(DASH, "shift_dia.json")
    db = os.path.join(DASH, "shift_dia.db")
    try:
        if os.path.isfile(db) and os.path.isfile(js) and os.path.getmtime(db) >= os.path.getmtime(js):
            _fr = check_derived_freshness()
            return {"name": "r12_dia_db_build", "field": "생활·돈", "ok": _fr["ok"],
                    "summary": "교번 다이아 DB 최신 (재빌드 생략) · " + _fr["summary"],
                    "detail": [_fr]}
    except OSError:
        pass
    code, out = _run([PY, SCRIPTS + "/shift_db_build.py"], 120)
    tail = out.splitlines()[-1] if out.strip() else ""
    _fr = check_derived_freshness()
    return {"name": "r12_dia_db_build", "field": "생활·돈",
            "ok": code in (0,) and _fr["ok"],
            "summary": "교번 다이아 DB 빌드: " + tail[:120] + " · " + _fr["summary"],
            "detail": [_fr]}



def r14_study_data_divergence(apply=False):
    """261219-25: dashboard/data/study_*.json 사본과 실제 서빙 사본(nas_mirror→NAS)이
    갈라지면 알린다(읽기 전용). data/ 를 고쳐도 API 가 안 읽어 헛수고가 나던 함정을 매 실행에서 드러낸다.
    어느 쪽 내용이 맞는지는 사람이 정한다 — 이 루틴은 바꾸지 않는다."""
    import glob
    diffs = []
    try:
        names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(DATA_DIR, "study_*.json")))
    except OSError:
        names = []
    for fn in names:
        dp = os.path.join(DATA_DIR, fn)
        mp = os.path.join(STUDY_MIRROR_DIR, fn)
        sp = os.path.join(STUDY_SRC_DIR, fn)
        served = mp if (os.path.isfile(mp) and os.path.getsize(mp) > 0) else sp
        if not os.path.isfile(served):
            continue
        try:
            ds, ss = os.path.getsize(dp), os.path.getsize(served)
        except OSError:
            continue
        if ds != ss:
            diffs.append({"file": fn, "data_bytes": ds, "served_bytes": ss,
                          "data_mtime": int(os.path.getmtime(dp)),
                          "served_mtime": int(os.path.getmtime(served)),
                          "data_newer": os.path.getmtime(dp) > os.path.getmtime(served)})
    try:
        os.makedirs(os.path.dirname(DIVERGE_JSON), exist_ok=True)
        json.dump({"ts": datetime.now().isoformat(timespec="seconds"), "checked": len(names),
                   "diverged": diffs}, open(DIVERGE_JSON, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    except OSError:
        pass
    if not diffs:
        return {"name": "r14_study_data_divergence", "field": "문서·색인", "ok": True,
                "summary": "공부 자료 data/ 사본과 서빙 사본 일치 (%d개 확인)" % len(names), "detail": []}
    lines = ["%s data=%dB served=%dB%s" % (d["file"], d["data_bytes"], d["served_bytes"],
                                           " (data가 더 새로움=편집이 반영 안 됨)" if d["data_newer"] else "")
             for d in diffs]
    return {"name": "r14_study_data_divergence", "field": "문서·색인", "ok": True,
            "summary": "공부 자료 사본 갈라짐 %d/%d — data/ 편집은 서빙에 반영되지 않음: %s"
                       % (len(diffs), len(names), "; ".join(lines)[:220]),
            "detail": lines}



def r15_invest_entry_points(apply=False):
    """AA039: 투자 6종목 타점 상태를 0토큰으로 숫자·기준 시각과 함께 남기고, 필요하면 1회 알린다.

    입력은 차분 라이브 레이더(chabun_live_radar.py)가 이미 만든 chabun_radar_last.json 뿐이다.
    값을 지어내지 않는다 — 레이더에 없는 종목·숫자는 '미수집'으로 적는다.
    레이더가 같은 신호를 방금 직접 보냈으면 또 보내지 않는다(알림 중복 방지).
    매수·매도 주문은 하지 않는다(알림만).
    """
    try:
        d = json.load(open(RADAR, encoding="utf-8"))
    except Exception as e:
        return {"name": "r15_invest_entry_points", "field": "생활·돈", "ok": True,
                "summary": "타점 알림: 레이더 자료 없음(%s) — 알림 없음" % type(e).__name__,
                "detail": []}

    age = None
    try:
        dt = datetime.strptime(str(d.get("ts") or "")[:19], "%Y-%m-%d %H:%M:%S")
        age = int((datetime.now() - dt).total_seconds())
    except Exception:
        age = None
    if age is not None and age > ENTRY_MAX_STALE:
        return {"name": "r15_invest_entry_points", "field": "생활·돈", "ok": True,
                "summary": "타점 알림: 레이더 자료가 %d분 낡음 — 알림 없음(먼저 레이더를 돌려야 함)"
                           % (age // 60), "detail": []}

    rows = d.get("results") or []
    if not rows:
        return {"name": "r15_invest_entry_points", "field": "생활·돈", "ok": True,
                "summary": "타점 알림: 레이더에 종목이 0개 — 알림 없음", "detail": []}

    try:
        st = json.load(open(ENTRY_STATE, encoding="utf-8")) or {}
    except Exception:
        st = {}
    sent = st.get("sent") or {}
    now = time.time()

    lines, hits, skipped, board = [], [], [], []
    for r in rows:
        sym = str(r.get("sym") or "").upper()
        name = r.get("name") or sym
        px = r.get("price")
        e20, bb, rsi = r.get("ema20"), r.get("bb_lo"), r.get("rsi")
        sl, wtrend = r.get("stop_loss"), r.get("weekly_trend")
        if px is None:
            lines.append("%s 미수집(가격 없음)" % name)
            board.append({"name": name, "sym": sym, "status": "미수집",
                          "reason": "가격 없음"})
            continue
        try:
            px = float(px)
        except Exception:
            lines.append("%s 미수집(가격 형식)" % name)
            board.append({"name": name, "sym": sym, "status": "미수집",
                          "reason": "가격 형식"})
            continue
        d20 = ("%+.1f%%" % ((px - float(e20)) / float(e20) * 100)) if e20 else "-"
        dbb = ("%+.1f%%" % ((px - float(bb)) / float(bb) * 100)) if bb else "-"
        sigs = _entry_signal_text(r)
        line = "%s %s %.2f · EMA20 %s · 볼밴하단 %s · RSI %s · 주봉 %s" % (
            name, sym, px, d20, dbb,
            ("%.1f" % float(rsi)) if rsi is not None else "-", wtrend or "-")
        if sigs:
            line += " · 신호 " + ", ".join(sigs)
        lines.append(line)
        board.append({"name": name, "sym": sym, "status": "수집", "price": px,
                      "ema20": e20, "bb_lo": bb, "rsi": rsi, "weekly_trend": wtrend,
                      "stop_loss": sl, "signals": sigs})

        if not sigs:
            skipped.append("%s 신호없음" % name)
            continue
        if all(x == "RSI과열" for x in sigs):
            skipped.append("%s 과열만" % name)
            continue
        key = sym + ":" + "|".join(sorted(sigs))
        if now - float(sent.get(key) or 0) < ENTRY_COOL:
            skipped.append("%s 쿨다운" % name)
            continue
        if _radar_sent_recently(sym, r.get("signals"), now):
            skipped.append("%s 레이더가 이미 보냄" % name)
            continue
        hits.append((key, line + ((" · 손절가 %.2f" % float(sl)) if sl else "")))

    # 상태 숫자판: 화면·다른 스크립트가 읽을 수 있게 남긴다(기준 시각 포함)
    try:
        os.makedirs(os.path.dirname(ENTRY_BOARD), exist_ok=True)
        json.dump({"ts": datetime.now().isoformat(timespec="seconds"),
                   "source_ts": d.get("ts"), "source_age_sec": age,
                   "count": len(board),
                   "collected": sum(1 for b in board if b.get("status") == "수집"),
                   "not_collected": sum(1 for b in board if b.get("status") != "수집"),
                   "signaled": sum(1 for b in board if b.get("signals")),
                   "symbols": board},
                  open(ENTRY_BOARD, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except OSError:
        pass

    hits = hits[:ENTRY_MAX_ALERTS]
    sent_out = 0
    if hits:
        body = "6종목 타점 신호 %d건 (자료 %s)\n" % (len(hits), d.get("ts") or "?") + "\n".join(
            "- " + h[1] for h in hits)
        notify = _notify_cmd()
        real = _is_real_notify(notify)
        test_send = False
        if apply:
            code, out = _run([notify, "투자 6종목 타점 신호", body], 25)
            if code != 0:
                return {"name": "r15_invest_entry_points", "field": "생활·돈", "ok": False,
                        "summary": "타점 알림 발송 실패(%s): %s" % (notify, out[:120]), "detail": lines}
            if real:
                for k, _ in hits:
                    sent[k] = now
                sent_out = len(hits)
            else:
                test_send = True
        try:
            os.makedirs(os.path.dirname(ENTRY_STATE), exist_ok=True)
            json.dump({"ts": datetime.now().isoformat(timespec="seconds"),
                       "sent": {k: v for k, v in sent.items() if now - float(v) < 86400}},
                      open(ENTRY_STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except OSError:
            pass

    if hits and test_send:
        summary = "타점 알림 %d건 시험 발송(%s, 실제 폰 발송 없음): %s" % (
            len(hits), _notify_cmd(), "; ".join(h[0] for h in hits))
    elif hits and sent_out:
        summary = "타점 알림 %d건 발송: %s" % (sent_out, "; ".join(h[0] for h in hits))
    elif hits:
        summary = "타점 신호 %d건 있음(미리보기, --apply 로 발송): %s" % (
            len(hits), "; ".join(h[0] for h in hits))
    else:
        summary = "타점 알림 없음 — 발송 조건 미충족(%s)" % ("; ".join(skipped)[:150] or "신호 없음")
    return {"name": "r15_invest_entry_points", "field": "생활·돈", "ok": True,
            "summary": summary + " · 기준 %s · 수집 %d/%d" % (
                d.get("ts") or "?", sum(1 for b in board if b.get("status") == "수집"), len(board)),
            "detail": lines}



def r28_research_map_index(apply):
    map_dir = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도")
    files = sorted([f for f in map_dir.rglob("*.md") if f.name != "INDEX.md"], key=lambda x: x.stat().st_mtime, reverse=True)
    lines = ["# 조사지도 한눈 목차 (자동 갱신 · 총 %d개)" % len(files), "", "작업 시작 전 아래 최신·핵심 지도부터 1초 만에 훑고 착수하세요.", ""]
    for f in files[:25]:
        rel = str(f.relative_to(map_dir))
        head = ""
        for l in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = l.strip().lstrip("#").strip()
            if s and not s.startswith("---"):
                head = s[:55]
                break
        lines.append(f"- `{rel}` — {head}")
    idx = map_dir / "INDEX.md"
    if apply:
        idx.write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
    return {"name": "r28_research_map_index", "field": "문서·색인", "ok": True,
            "summary": f"조사지도 INDEX.md 갱신(총 {len(files)}개 중 상위 25개)", "detail": []}



def r26_knowledge_mesh(apply=False):
    """261219-889: 0원 지식 그물망 빌더 — dependency_mesh.json + 조사지도/그래프_맵.md 생성."""
    if not _heavy_due("r26_knowledge_mesh"):
        return _heavy_skip_mesh()
    try:
        mesh, st, orphans, missing = _mesh_build(apply=apply)
    except Exception as e:
        return {"name": "r26_knowledge_mesh", "field": "문서·색인", "ok": False,
                "summary": "ERR %s: %s" % (type(e).__name__, str(e)[:120]), "detail": []}
    summary = ("파일 %d · 티켓 %d · 지도 %d · 레시피 %d · 교훈 %d · 고아 %d · 누락후속 %d%s"
               % (st.get("files", 0), st.get("tickets", 0), st.get("maps", 0), st.get("recipes", 0),
                  st.get("lessons", 0), len(orphans), len(missing), "" if apply else " (미리보기)"))
    if apply:
        _heavy_mark("r26_knowledge_mesh")
    return {"name": "r26_knowledge_mesh", "field": "문서·색인", "ok": True,
            "summary": summary[:170], "detail": []}



def r27_music_qa(apply=False):
    return _run_zero_script("zero_music_qa.py", "r27_music_qa", "앱·품질", apply)



def r73_gemini_pack_ingest(apply=False):
    """261220-930 (keyring_5): 공유/총괄_함/*_설계팩.json 을 0원으로 검문·중복제거 후
    대기/·제안함/ 에 적재한다. 1시간 주기로만 실제 실행(무거운 루틴)."""
    name = "r73_gemini_pack_ingest"
    inbox = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/총괄_함"
    try:
        packs = [f for f in os.listdir(inbox) if f.endswith("_설계팩.json")]
    except OSError:
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "총괄_함 없음 — 적재 대상 0", "detail": []}
    if not packs:
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "설계팩 0개 — 할 일 없음", "detail": []}
    if not apply:
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "설계팩 %d개 대기(미리보기)" % len(packs), "detail": []}
    if not _heavy_due(name):
        return _heavy_skip(name, "문서·색인", "설계팩 자동 적재")
    script = os.path.join(SCRIPTS, "gemini_pack_to_tickets.py")
    if not os.path.isfile(script):
        return {"name": name, "field": "문서·색인", "ok": True,
                "summary": "gemini_pack_to_tickets.py 없음 — 건너뜀", "detail": []}
    try:
        import subprocess as _sp
        r = _sp.run([sys.executable, script, "--limit", "10"],
                    capture_output=True, text=True, timeout=280)
        _heavy_mark(name)
        tail = [l for l in (r.stdout or "").splitlines() if l.startswith("결과:")]
        return {"name": name, "field": "문서·색인", "ok": r.returncode == 0,
                "summary": "설계팩 %d개 적재 · %s" % (len(packs), tail[-1] if tail else "rc=%d" % r.returncode),
                "detail": []}
    except Exception as e:
        return {"name": name, "field": "문서·색인", "ok": False,
                "summary": "ERR %s: %s" % (type(e).__name__, str(e)[:120]), "detail": []}



def r34_invest_core3(apply=False):
    """261221-INV1: 제미나이 회신 3종(스킬 슬림 라우터·0원 찬반 카드·주간 GitHub 레이더) 0토큰 실행.
    각각 INV_SKILL_CORE=0 / INVEST_DEBATE_V1=0 / GH_RADAR_V1=0 으로 즉시 OFF."""
    try:
        import zero_inv_core3 as _zic
        res = _zic.run_routine(apply=apply, notify_cmd=_notify_cmd())
        res.setdefault("name", "r34_invest_core3")
        res.setdefault("field", "생활·돈")
        return res
    except Exception as e:
        return {"name": "r34_invest_core3", "field": "생활·돈", "ok": False,
                "summary": "ERR %s: %s" % (type(e).__name__, str(e)[:120]), "detail": []}



def r74_lifecycle_dday(apply=False):
    """261221-LIFE21: 시한폭탄 6종 D-day 감지(값 출력 없음, 읽기만)."""
    name = "r74_lifecycle_dday"
    try:
        alerts = []
        rc = check_rclone_health()
        if rc is not None and rc <= 30:
            alerts.append("rclone client_id D-%d" % rc)
        if check_reboot_required():
            alerts.append("N100 재부팅 필요(/var/run/reboot-required)")
        core = [os.path.join(SCRIPTS, "zero_routines.py"), os.path.join(SCRIPTS, "auto_queue_self_heal.py")]
        alerts += check_perm_drift([], core)
        alerts += trim_runtime_bloat() if apply else []
        alerts += check_core_lock_ttl()
        alerts += check_api_expiry_and_budget()
        return {"name": name, "field": "서버·NAS", "ok": True,
                "summary": "D-day 경보 %d건%s" % (len(alerts), (" — " + " / ".join(alerts[:3])) if alerts else ""),
                "detail": alerts[:10]}
    except Exception as e:
        return {"name": name, "field": "서버·NAS", "ok": False, "summary": "ERR %s" % str(e)[:100], "detail": []}



def r38_invest_brief3(apply=False):
    """레이더 자료만 읽어 결정카드를 상태판에 남긴다. 알림·실행 없음."""
    if os.getenv("INVEST_BRIEF3_V1", "1") == "0":
        return {"name": "r38_invest_brief3", "field": "생활·돈", "ok": True,
                "summary": "결정카드 OFF (INVEST_BRIEF3_V1=0)", "detail": []}
    try:
        d = json.load(open(RADAR, encoding="utf-8"))
    except Exception as e:
        return {"name": "r38_invest_brief3", "field": "생활·돈", "ok": True,
                "summary": "결정카드: 레이더 자료 없음(%s) — 미확인" % type(e).__name__, "detail": []}
    cards = [inv2_decision_card(r, d.get("ts")) for r in (d.get("results") or [])]
    stale_n = sum(1 for c in cards if c["stale"])
    board = {"ts": datetime.now().isoformat(timespec="seconds"), "banner": INV2_BANNER,
             "source_ts": d.get("ts"), "count": len(cards), "stale": stale_n, "cards": cards}
    try:
        os.makedirs(os.path.dirname(INV2_BOARD), exist_ok=True)
        json.dump(board, open(INV2_BOARD, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except OSError:
        pass
    return {"name": "r38_invest_brief3", "field": "생활·돈", "ok": True,
            "summary": "결정카드 %d장 · 낡음 경보 %d장 · %s" % (len(cards), stale_n, INV2_BANNER),
            "detail": ["%s %s" % (c["name"], c["warning"] or c["metrics"]) for c in cards[:6]]}



def r79_gdrive_sync(apply=False):
    name, field = 'r79_gdrive_sync', '서버·NAS'
    if os.environ.get('GDRIVE_SYNC', '1') == '0':
        return {'name': name, 'field': field, 'ok': True, 'summary': 'GDRIVE_SYNC=0 꺼짐(롤백 상태)', 'detail': []}
    if not os.path.exists(GDRIVE_RCLONE):
        return {'name': name, 'field': field, 'ok': False, 'summary': 'rclone 없음', 'detail': []}
    state = _gdrive_state_load(); now = time.time(); detail, ng = [], 0
    dry = [] if apply else ['--dry-run']
    missing = set()
    for folder in GDRIVE_WHITELIST:
        rc, _o = _gdrive_cmd(['lsd', _gdrive_remote(folder), '--max-depth', '1'], timeout=30)
        if rc != 0:
            if apply:
                rc2, _o2 = _gdrive_cmd(['mkdir', _gdrive_remote(folder)], timeout=30)
                detail.append('mkdir %s rc=%d' % (folder, rc2)); ng += 0 if rc2 == 0 else 1
            else:
                missing.add(folder); detail.append('폴더없음(적용 시 mkdir) %s' % folder)
    jobs = []
    jobs.append(('제미나이수거', ['copy', _gdrive_remote('제미나이_함'), GDRIVE_DESIGN_DIR, '--include', '*REPLY_ASK_*.md', '--max-age', '30d', '--timeout', '60s'] + dry))
    jobs.append(('투입함수거', ['copy', _gdrive_remote('지우님_투입함'), '/home/fred9303/.hermes/shared/jiwoo_inbox', '--max-age', '30d', '--timeout', '60s'] + dry))
    advisory_local = '/home/fred9303/.hermes/state/gdrive_advisory_latest.md'
    if _gdrive_due(state, 'advisory_ts', 3, now):
        try:
            open(advisory_local, 'w', encoding='utf-8').write(_gdrive_advisory_md())
        except OSError:
            pass
        jobs.append(('자문요청업로드', ['copyto', advisory_local, _gdrive_remote('제미나이_함/N100_에서_온_자료/N100_양방향_자문요청_최신.md'), '--timeout', '60s'] + dry))
    if datetime.now().hour == 4 and _gdrive_due(state, 'backup_ts', 20, now):
        snap = '/home/fred9303/.hermes/state/queue_snapshot.db'
        code = 'import sqlite3; s=sqlite3.connect("file:/home/fred9303/.hermes/state/queue.db?mode=ro",uri=True); d=sqlite3.connect("' + snap + '"); s.backup(d); d.close(); s.close()'
        rc, out = _run(['/usr/bin/python3', '-c', code], timeout=60)
        if rc == 0:
            jobs.append(('야간백업', ['copyto', snap, _gdrive_remote('N100_백업/queue_%s.db' % datetime.now().strftime('%Y%m%d')), '--timeout', '120s'] + dry))
        else:
            detail.append('queue 스냅샷 실패 rc=%d' % rc); ng += 1
    report = '/home/fred9303/.hermes/logs/backup_daily_report.log'
    if os.path.exists(report) and _gdrive_due(state, 'report_ts', 20, now):
        jobs.append(('리포트보관', ['copyto', report, _gdrive_remote('N100_리포트/backup_daily_report_%s.log' % datetime.now().strftime('%Y%m%d')), '--timeout', '60s'] + dry))
    deploy_dir = '/home/fred9303/.hermes/shared/study_deploy'
    if os.path.isdir(deploy_dir) and os.listdir(deploy_dir):
        jobs.append(('배포함배포', ['copy', deploy_dir, _gdrive_remote('공부앱_배포함'), '--timeout', '60s'] + dry))
    for label, args in jobs:
        remotes = [a for a in args if isinstance(a, str) and a.startswith('jiwoo:')]
        if any(a[len('jiwoo:'):].split('/')[0] in missing for a in remotes):
            detail.append('%s 건너뜀(폴더없음, 적용 시 mkdir 뒤 실행)' % label); continue
        rc, out = _gdrive_cmd(args, timeout=150)
        detail.append('%s rc=%d%s' % (label, rc, ' (dry-run)' if dry else ''))
        if rc != 0:
            ng += 1
        elif apply:
            key = {'자문요청업로드': 'advisory_ts', '야간백업': 'backup_ts', '리포트보관': 'report_ts'}.get(label)
            if key:
                state[key] = now
    detail += _gdrive_replyask_process(state, apply=apply)
    if apply:
        _gdrive_state_save(state)
    receipt = {'ts': datetime.now().isoformat(timespec='seconds'), 'apply': bool(apply), 'jobs': detail, 'ng': ng,
        'whitelist_block_test': _gdrive_remote('비밀폴더/x') is None and _gdrive_cmd(['delete', 'jiwoo:제미나이_함/x'])[0] == -2}
    try:
        json.dump(receipt, open(GDRIVE_RECEIPT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except OSError:
        pass
    return {'name': name, 'field': field, 'ok': ng == 0,
        'summary': 'gdrive %s 작업 %d건 실패 %d건' % ('적용' if apply else 'dry-run', len(jobs), ng), 'detail': detail}



def r47_naver_auth_precheck(apply=False):
    """0토큰: 네이버·OAuth 인증 파일 및 최근 401 이벤트 사전 점검 (AUTH_PRECHECK_V1=0 즉시 OFF)."""
    if os.getenv("AUTH_PRECHECK_V1", "1") != "1":
        return {"name": "r47_naver_auth_precheck", "field": "인증·보안", "ok": True, "summary": "OFF(ENV)", "detail": []}
    import json, re as _re_auth, time
    ev_file = os.path.expanduser("~/.hermes/state/events.jsonl")
    naver_401 = False
    _guard_on = os.getenv("ZERO_FP_GUARD_V1", "1") != "0"
    _max_age_s = 21600 if _guard_on else 86400
    _ts_line_re = _re_auth.compile(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})")
    if os.path.exists(ev_file):
        try:
            import datetime as _dt
            _ck = os.path.expanduser("~/.hermes/secrets/naver_cookies.json")
            _ck_mtime = os.path.getmtime(_ck) if os.path.exists(_ck) else 0
            _cutoff = max(time.time() - _max_age_s, _ck_mtime)
            with open(ev_file, "rb") as f:
                f.seek(max(0, os.path.getsize(ev_file) - 65536))
                tail = f.read().decode("utf-8", "ignore")
            for _ln in tail.splitlines():
                if _guard_on:
                    _hit = (
                        "errorCode 0004" in _ln
                        or "HTTP 401" in _ln
                        or "401 Unauthorized" in _ln
                        or ("NAVER-CRAWL1" in _ln and "401" in _ln)
                    )
                else:
                    _hit = "errorCode 0004" in _ln or ("NAVER-CRAWL1" in _ln and "401" in _ln)
                if not _hit:
                    continue
                _ev_ts = 0.0
                try:
                    _ev = json.loads(_ln)
                    _raw = _ev.get("ts") or _ev.get("created_at") or _ev.get("time") or ""
                    if isinstance(_raw, (int, float)):
                        _ev_ts = float(_raw)
                    elif isinstance(_raw, str) and _raw:
                        _ev_ts = _dt.datetime.fromisoformat(_raw.replace("Z", "+00:00")).timestamp()
                except Exception:
                    _ev_ts = 0.0
                if _guard_on and _ev_ts == 0.0:
                    _tm = _ts_line_re.search(_ln)
                    if _tm:
                        try:
                            _kst = _dt.timezone(_dt.timedelta(hours=9))
                            _ev_ts = _dt.datetime.strptime(
                                _tm.group(1).replace("T", " "), "%Y-%m-%d %H:%M:%S"
                            ).replace(tzinfo=_kst).timestamp()
                        except ValueError:
                            _ev_ts = 0.0
                if _ev_ts > _cutoff:
                    naver_401 = True
                    break
        except OSError:
            pass
    st_path = os.path.expanduser("~/.hermes/state/auth_health.json")
    oauth_res = {"checked": 0, "expiring": [], "refreshed": [], "failed": []}
    try:
        import account_health as _ah
        oauth_res = _ah.check_oauth_tokens(refresh_within_sec=1800, apply=apply, dry_run=(not apply))
    except Exception:
        pass
    _stale_arch = []
    if os.getenv("ZERO_FP_GUARD_V1", "1") != "0" and isinstance(oauth_res, dict):
        _act_exp, _act_fail = [], []
        for _it in (oauth_res.get("expiring") or []):
            if "providers.nous" in str(_it.get("account") or "") and int(_it.get("left_sec") or 0) < -2592000:
                _stale_arch.append(_it)
            else:
                _act_exp.append(_it)
        for _it in (oauth_res.get("failed") or []):
            if "providers.nous" in str(_it.get("account") or "") and int(_it.get("left_sec") or 0) < -2592000:
                if _it.get("account") not in [x.get("account") for x in _stale_arch]:
                    _stale_arch.append(_it)
            else:
                _act_fail.append(_it)
        oauth_res["stale_archived"] = _stale_arch
        oauth_res["expiring"] = _act_exp
        oauth_res["failed"] = _act_fail
    health = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "naver_status": "EXPIRED_401" if naver_401 else "OK_NO_RECENT_401",
              "oauth": oauth_res}
    try:
        os.makedirs(os.path.dirname(st_path), exist_ok=True)
        with open(st_path, "w", encoding="utf-8") as f:
            json.dump(health, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    oauth_bad = len(oauth_res.get("failed") or [])
    ok_all = (not naver_401) and (oauth_bad == 0)
    detail = []
    if naver_401:
        detail.append("naver_1/naver_2 세션 만료")
    for item in (oauth_res.get("failed") or [])[:5]:
        detail.append(f"{item.get('account')}({item.get('why')})")
    summary = "네이버 401 만료 감지(재로그인 필요)" if naver_401 else f"최근 401 없음 · OAuth {oauth_res.get('checked', 0)}건(임박/실패 {oauth_bad}건)"
    return {"name": "r47_naver_auth_precheck", "field": "인증·보안", "ok": ok_all,
            "summary": summary,
            "detail": detail}

