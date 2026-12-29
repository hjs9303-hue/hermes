#!/usr/bin/env python3
"""1시간 마감·정산 스냅샷 (0토큰, 중복 방지용 기존 티켓 제목 포함 + 대화록 결정)."""
import datetime as _dt, json, re, sys, time
from pathlib import Path

_args = sys.argv[1:]
_usage = "사용법: hourly_closeout_snapshot.py [--dry-run]  (무인자=실제 정산, --dry-run 단독=미리보기)"
if _args in (["-h"], ["--help"]):
    print(_usage); sys.exit(0)
if _args not in ([], ["--dry-run"]):
    print(_usage, file=sys.stderr); sys.exit(2)

BASE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
DLG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/대화록")
SEEN = Path.home() / ".hermes/state/dialogue_seen.json"
now = time.time()


def _md_top(folder):
    """그 폴더 바로 아래 .md 만(백업 제외). 대기·보류·제안함을 세는 자리."""
    try:
        return [f for f in folder.glob("*.md") if ".bak" not in f.name]
    except Exception:
        return []


def _md_tree(folder, exclude_top=()):
    """하위까지 .md(백업·지정 하위폴더 제외). 진행중·완료를 세는 자리."""
    out = []
    try:
        for f in folder.rglob("*.md"):
            if ".bak" in f.name:
                continue
            try:
                rel = f.relative_to(folder)
            except Exception:
                rel = None
            if rel is not None and rel.parts and rel.parts[0] in exclude_top:
                continue
            out.append(f)
    except Exception:
        pass
    return out


# --- 정산 숫자 정본 규칙 (사용자 확정 2026-12-20 19:03) ---
# 상태는 폴더가 정본: 대기=대기/*.md · 진행중=진행중/*/*.md · 보류=보류/*.md(하위 아카이브 제외)
# · 제안함=제안함/*.md + 제안함/보강요청/*.md · 완료=완료/**/*.md(완료/_아카이브 제외).
# queue_state.json·queue.db 는 정본으로 쓰지 않는다. 완료는 파일이 바뀐 수가 아니라 증거 있는 완료만 성과로 센다.
wait_files = _md_top(BASE / "대기")
hold_files = _md_top(BASE / "보류")
doing_files = _md_tree(BASE / "진행중")
prop_files_rule = _md_top(BASE / "제안함") + _md_top(BASE / "제안함" / "보강요청")
done_files = _md_tree(BASE / "완료", exclude_top=("_아카이브",))
wait_n, doing_n, hold_n = len(wait_files), len(doing_files), len(hold_files)
done_all = len(done_files)

_EV_OK = re.compile(r"(통과|pass|ok|success|true)", re.I)
_stages = {k: 0 for k in ("작업완료", "적용완료", "최종완료", "미분류")}
_폰제외 = 0
_ev_n = _noev_n = 0
_done_1h = []
_done_1h_ev = 0
_cut_1h = now - 3600

# 261230 mega_s1 #1: 완료 티켓 증분 스캔 — (mtime_ns,size) 서명이 그대로면 파생값을 캐시에서 쓴다.
#   안 바뀐 3,300여 장을 매 회차 다시 읽지 않는다. 롤백(1초): HCS_DONE_SCAN_CACHE_V1=0 (또는 SCAN_MEMO_V1=0).
_HCS_MEMO = None
_HCS_MISS = None
try:
    import os as _hcs_os
    if _hcs_os.environ.get("HCS_DONE_SCAN_CACHE_V1", "1").strip() != "0":
        _hcs_zr = str(Path.home() / ".hermes/scripts/zr_modules")
        if _hcs_zr not in sys.path:
            sys.path.insert(0, _hcs_zr)
        import scan_memo as _hcs_sm
        _HCS_MEMO = _hcs_sm.done_scan()
        _HCS_MISS = _hcs_sm.MISS
except Exception:
    _HCS_MEMO = None


def _hcs_done_rec(txt):
    """완료 티켓 한 장에서 뽑는 파생값(본문 전문 대신 이 작은 dict 를 캐시)."""
    _m = re.search(r"^completion_stage:\s*\"?([^\"\n]*)", txt, re.M)
    _vr = re.search(r"^verify_result:\s*\"?([^\"\n]*)", txt, re.M)
    _ca = re.search(r"^completed_at:\s*\"?([^\"\n]*)", txt, re.M)
    return {
        "stg": _m.group(1).strip() if _m else "",
        "pok": bool(re.search(r"phone_eye_check:\s*(true|yes|완료|통과)", txt) or re.search(r"폰 ?눈확인[^\n]{0,30}(완료|통과|이상 ?없|정상|확인했)", txt)),
        "pmis": bool(re.search(r"폰 ?눈확인[^\n]{0,30}(아직|미확인|안 ?됨|필요|대기)", txt)),
        "ca": _ca.group(1).strip() if _ca else "",
        "vrok": bool(_vr and _EV_OK.search(_vr.group(1))),
        "miss": bool(re.search(r"^evidence_missing:\s*\"?\s*(true|yes|예)", txt, re.M | re.I)),
        "how": ("확인 방법" in txt),
        "evi": ("증거 자리" in txt),
    }


for _f in done_files:
    _rec = None
    _sig = None
    if _HCS_MEMO is not None:
        try:
            _stt = _hcs_os.stat(str(_f))
            _sig = [int(_stt.st_mtime_ns), int(_stt.st_size)]
            _rec = _HCS_MEMO.get("hcs_done|" + str(_f), _sig)
            if _rec is _HCS_MISS:
                _rec = None
        except Exception:
            _rec = None
    if _rec is None:
        try:
            _txt = _f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            _txt = ""
        _rec = _hcs_done_rec(_txt)
        if _HCS_MEMO is not None and _sig is not None:
            try:
                _HCS_MEMO.put("hcs_done|" + str(_f), _sig, _rec)
            except Exception:
                pass
    _v = _rec["stg"]
    if _v == "최종완료":
        if not _rec["pok"] or _rec["pmis"]:
            _v = "적용완료"
            _폰제외 += 1
    _stages[_v if _v in _stages else "미분류"] += 1
    # 증거 있는 완료 = completed_at 있음 + verify_result 통과 + 본문에 '확인 방법'·'증거 자리' 둘 다 + evidence_missing 없음
    _ca_v = _rec["ca"]
    _vr_ok = _rec["vrok"]
    _miss = _rec["miss"]
    _evidenced = bool(_ca_v) and _vr_ok and _rec["how"] and _rec["evi"] and not _miss
    if _evidenced:
        _ev_n += 1
    else:
        _noev_n += 1
    if _ca_v:
        try:
            if _dt.datetime.fromisoformat(_ca_v).timestamp() >= _cut_1h:
                _done_1h.append(_f.name)
                if _evidenced:
                    _done_1h_ev += 1
        except Exception:
            pass
done_1h = sorted(_done_1h)
_보관 = {"취소": len(_md_tree(BASE / "취소")), "아카이브": len(_md_tree(BASE / "아카이브")) + len(_md_tree(BASE / "완료_아카이브")), "중복": len(_md_tree(BASE / "보류_중복정리"))}
print(f"현황: 대기={wait_n} 진행중={doing_n} 보류={hold_n} 제안함={len(prop_files_rule)} 완료={done_all}(증거있음={_ev_n}·증거없음={_noev_n}) 완료3단={_stages}(폰눈확인없어최종제외={_폰제외}) 보관={_보관} | 최근1시간완료={len(done_1h)}(증거있음={_done_1h_ev}·증거없음={len(done_1h) - _done_1h_ev})")
for name in done_1h[:10]:
    print("  [1h완료]", name[:60])

# --- 대화록 결정 (지우님 2026-12-18 21:44) ---
seen = {}
try:
    if SEEN.exists():
        seen = json.loads(SEEN.read_text(encoding="utf-8"))
except Exception:
    seen = {}

DONE_WORDS = ("완료", "끝냄", "마침")
new_lines = []
ticket_hit = 0
files = sorted(DLG.glob("*.md")) if DLG.exists() else []
for f in files:
    if f.name.startswith("README") or f.name.endswith("_작업기록.md"):
        continue
    try:
        if f.stat().st_size > 200_000:
            continue
    except Exception:
        continue
    try:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        continue
    start = max(int(seen.get(f.name, 0)), max(0, len(lines) - 60))
    for ln in lines[start:]:
        s = ln.strip()
        if s.startswith("## 자동 기록"):
            break   # 자동 기록 절은 티켓 줄이라 '결정'으로 세지 않는다
        if s.startswith("- ") and len(s) > 2:
            new_lines.append((f.stem, s))
            if re.search(r"\b(26\d{4}-\d+|\d{5})\b", s):
                ticket_hit += 1
    if "--dry-run" not in sys.argv:
        seen[f.name] = len(lines)

# 7일 이상 지난 대화록 파일은 seen 에서 정리
today = time.strftime("%Y-%m-%d")
seen = {k: v for k, v in seen.items() if today[:7] in k or k >= today}
if "--dry-run" not in sys.argv:
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    SEEN.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")

print(f"--- 대화록 결정 (지난 정산 이후 새 기록 {len(new_lines)}건, 티켓 언급 {ticket_hit}건) ---")
for st, s in new_lines[:20]:
    print(f"  [{st}] {s[:110]}")
if not new_lines:
    print("  (새 기록 없음)")

# --- 기계 알림 요약 (지우님 2026-12-18: 대화에 올리지 않고 정산 한 줄로 묶는다) ---
try:
    import collections as _cl, datetime as _dtm
    _evp = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
    _cut = _dtm.datetime.now().astimezone() - _dtm.timedelta(hours=1)
    _cnt = _cl.Counter()
    _by_src = _cl.Counter()
    _tot = 0
    if _evp.exists():
        _sz = _evp.stat().st_size
        with open(_evp, "rb") as _fh:
            if _sz > 1_500_000:
                _fh.seek(_sz - 1_500_000); _fh.readline()
            for _ln in _fh.read().decode("utf-8", "replace").splitlines():
                _ln = _ln.strip()
                if not _ln:
                    continue
                try:
                    _e = json.loads(_ln)
                except Exception:
                    continue
                _ts = str(_e.get("ts") or "")
                try:
                    if _ts and _dtm.datetime.fromisoformat(_ts) < _cut:
                        continue
                except Exception:
                    pass
                _st = str(_e.get("status") or "").strip().lower()
                _sm = str(_e.get("summary") or _e.get("task") or "")
                if _st not in ("queued", "running", "notice", "doing", "start"):
                    continue
                if "생존확인 핑" in _sm or "가 스스로 가져감" in _sm or "자율 워커가 선점" in _sm \
                        or "선점: 진행중/" in _sm or "착수: " in _sm or "이동 완료" in _sm:
                    _k = "선점·회수"
                elif "공지" in _sm or "ack" in _sm.lower() or "확인" in _sm:
                    _k = "공지 확인"
                else:
                    _k = "진행 알림"
                _cnt[_k] += 1
                _by_src[str(_e.get("source") or "?")] += 1
                _tot += 1
    _parts = ", ".join(f"{k} {v}" for k, v in _cnt.most_common())
    print(f"--- 기계 알림 최근 1시간: {_tot}건 (대화 숨김) · {_parts or '없음'} ---")
    if _by_src:
        print("  상위:", ", ".join(f"{k} {v}" for k, v in _by_src.most_common(5)))
except Exception as _e:
    print("--- 기계 알림 요약 실패:", _e, "---")

print("--- 기존 대기·진행 티켓 키워드(중복 방지) ---")
try:
    import sqlite3 as _sq
    _qdb = Path.home() / ".hermes/state/queue.db"
    if _qdb.exists():
        with _sq.connect(f"file:{_qdb}?mode=ro", uri=True, timeout=10) as _c:
            for (_fn,) in _c.execute("SELECT filename FROM tickets WHERE status='대기' ORDER BY filename LIMIT 25"):
                print("  [대기]", Path(_fn).name[:55])
except Exception:
    print("  [대기] queue.db 조회 실패")

prop_files = sorted(prop_files_rule, key=lambda p: p.stat().st_mtime, reverse=True)
print(f"--- 제안함(총 {len(prop_files)}건) 최신·추천 후보 ---")
for f in prop_files[:5]:
    print("  [제안]", f.name[:60])


import subprocess as _sp
_sp.run(["python3", str(Path.home() / ".hermes/scripts/tool_usage_audit.py")], check=False)

# --- 5대 앱 생존 감시 (261219-Z03, 0토큰) ---
try:
    import urllib.request as _ur
    _bad = []
    for _name, _path in [("음악","/music.html"),("교번","/shift.html"),("투자","/invest.html"),("공부","/study.html"),("대시보드","/collab.html")]:
        try:
            with _ur.urlopen("http://127.0.0.1:8082"+_path, timeout=5) as _r:
                _body = _r.read()
                if _r.status != 200 or len(_body) < 1000:
                    _bad.append(f"{_name} {_r.status} {len(_body)}")
        except Exception as _e:
            _bad.append(f"{_name} 실패 {_e}")
    print("--- 5대 앱 감시: " + ("이상 " + "; ".join(_bad) if _bad else "정상 5/5") + " ---")
except Exception as _e:
    print("--- 5대 앱 감시 실패:", _e, "---")

# --- 전 분야 통계 누적 (261219-Z07, 0토큰) ---
try:
    import collections as _c2, datetime as _d2
    _doing_by = _c2.Counter()
    for _f in (BASE / "진행중").rglob("*.md"):
        if ".bak" not in _f.name:
            _doing_by[_f.parent.name] += 1
    _timers = len(list((Path.home() / ".config/systemd/user").glob("*.timer")))
    _out = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/상태/all_stats_summary.json")
    _prev = {}
    try:
        _prev = json.loads(_out.read_text(encoding="utf-8"))
    except Exception:
        _prev = {}
    _hist = _prev.get("history", []) if isinstance(_prev, dict) else []
    _hour = _d2.datetime.now().strftime("%Y-%m-%dT%H")
    _entry = {"hour": _hour, "wait": wait_n, "doing": doing_n, "hold": hold_n,
              "done_all": done_all, "done_1h": len(done_1h),
              "done_evidenced": _ev_n, "done_unevidenced": _noev_n,
              "done_1h_evidenced": _done_1h_ev,
              "proposals": len(prop_files), "timers": _timers,
              "doing_by": dict(_doing_by.most_common())}
    _hist = [h for h in _hist if h.get("hour") != _hour] + [_entry]
    _data = {"updated_at": _d2.datetime.now().astimezone().isoformat(timespec="seconds"),
             "latest": _entry, "history": _hist[-48:]}
    if "--dry-run" not in sys.argv:
        _out.parent.mkdir(parents=True, exist_ok=True)
        _tmp = _out.with_suffix(".tmp")
        _tmp.write_text(json.dumps(_data, ensure_ascii=False, indent=1), encoding="utf-8")
        _tmp.replace(_out)
    print("--- 전 분야 통계: 대기", wait_n, "진행중", doing_n, "제안함", len(prop_files), "타이머", _timers, "---")
except Exception as _e:
    print("--- 전 분야 통계 실패:", _e, "---")


# --- 누적 집계 빠진 곳 전수 연결 (261219-Z06, 0토큰) ---
# 새 타이머 없이 이 정산 실행 때마다 오늘치를 다시 세어 daily_team_stats.json 의
# 날짜 칸을 덮어쓴다(재실행해도 중복 누적 없음). ask/reply 전용 상태가 없어
# 응답률은 스레드 기준: 뿌리 글 대비 답글이 달린 뿌리 비율로 센다.
try:
    import collections as _c3, datetime as _d3, subprocess as _sp3
    _today = _d3.date.today().isoformat()
    _evp3 = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
    _workers = {}
    _tot3 = _mech3 = _err429 = _errto = 0
    _roots = set(); _replied = set(); _replies = 0
    def _w(name):
        return _workers.setdefault(name, {"done": 0, "returned": 0, "blocked": 0, "failed": 0, "err_429": 0, "err_timeout": 0})
    if _evp3.exists():
        for _ln in _evp3.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                _e = json.loads(_ln)
            except Exception:
                continue
            if not str(_e.get("ts") or "").startswith(_today):
                continue
            _tot3 += 1
            if _e.get("mech"):
                _mech3 += 1
            _tid = str(_e.get("thread_id") or "")
            _eid = str(_e.get("id") or "")
            if _tid and _eid and _tid != _eid:
                _replies += 1; _replied.add(_tid)
            elif _tid:
                _roots.add(_tid)
            _who = str(_e.get("actor") or _e.get("source") or "?")
            _st3 = str(_e.get("status") or "").strip().lower()
            _stage = str(_e.get("stage") or "")
            _sm3 = str(_e.get("summary") or _e.get("task") or "")
            if _st3 in ("done", "완료") or _stage in ("완료", "done"):
                _w(_who)["done"] += 1
            if _st3 in ("blocked", "block") or _stage in ("차단", "보류"):
                _w(_who)["blocked"] += 1
            if "반납" in _sm3 or "return" in _st3:
                _w(_who)["returned"] += 1
            if _st3 in ("failed", "error"):
                _w(_who)["failed"] += 1
            if "429" in _sm3:
                _w(_who)["err_429"] += 1; _err429 += 1
            if "타임아웃" in _sm3 or "timeout" in _sm3.lower():
                _w(_who)["err_timeout"] += 1; _errto += 1
    _ask = _reply = 0
    _conv = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/대화록") / ("사내연락망_" + _today + ".md")
    try:
        for _ln in _conv.read_text(encoding="utf-8", errors="replace").splitlines():
            if re.match(r"^- \d{2}:\d{2} ask\b", _ln):
                _ask += 1
            elif re.match(r"^- \d{2}:\d{2} reply\b", _ln):
                _reply += 1
    except Exception:
        pass
    _done_today_files = 0
    for _f in done_files:
        try:
            _rec2 = None
            _sig2 = None
            if _HCS_MEMO is not None:
                try:
                    _stt2 = _hcs_os.stat(str(_f))
                    _sig2 = [int(_stt2.st_mtime_ns), int(_stt2.st_size)]
                    _rec2 = _HCS_MEMO.get("hcs_done|" + str(_f), _sig2)
                    if _rec2 is _HCS_MISS:
                        _rec2 = None
                except Exception:
                    _rec2 = None
            if _rec2 is None:
                _ftxt = _f.read_text(encoding="utf-8", errors="ignore")
                _rec2 = _hcs_done_rec(_ftxt)
                if _HCS_MEMO is not None and _sig2 is not None:
                    try:
                        _HCS_MEMO.put("hcs_done|" + str(_f), _sig2, _rec2)
                    except Exception:
                        pass
            _dcav = _rec2["ca"]
            if _dcav:
                _dfile_day = _dt.datetime.fromisoformat(_dcav).date().isoformat()
            else:
                _dfile_day = _d3.date.fromtimestamp(_f.stat().st_mtime).isoformat()
            if _dfile_day == _today:
                _done_today_files += 1
        except Exception:
            pass
    if _HCS_MEMO is not None:
        try:
            _HCS_MEMO.save()
        except Exception:
            pass
    def _failed_units(args):
        try:
            _r = _sp3.run(args, capture_output=True, text=True, timeout=10)
            return [x.split()[0] for x in _r.stdout.splitlines() if x.strip()]
        except Exception:
            return []
    _fu_user = _failed_units(["systemctl", "--user", "--failed", "--no-legend"])
    _fu_sys = _failed_units(["systemctl", "--failed", "--no-legend"])
    _ghost = _mismatch = 0
    for _folder, _expect in [("대기", "대기"), ("보류", "보류")]:
        for _f in (BASE / _folder).rglob("*.md"):
            if ".bak" in _f.name:
                continue
            try:
                _head = _f.read_text(encoding="utf-8", errors="replace")[:2000]
            except Exception:
                continue
            _m = re.search(r'^status:\s*"?([^"\n]+)"?', _head, re.M)
            if _m:
                _sv = _m.group(1).strip()
                if _folder == "대기" and _sv == "진행중":
                    _ghost += 1
                if _sv not in (_expect, ""):
                    _mismatch += 1
    _out3 = Path.home() / ".hermes/state/daily_team_stats.json"
    _prev3 = {}
    try:
        _prev3 = json.loads(_out3.read_text(encoding="utf-8"))
    except Exception:
        _prev3 = {}
    _days = _prev3.get("days", {}) if isinstance(_prev3, dict) else {}
    _runs = int((_days.get(_today) or {}).get("runs", 0)) + (0 if "--dry-run" in sys.argv else 1)
    _entry3 = {
        "updated_at": _d3.datetime.now().astimezone().isoformat(timespec="seconds"),
        "runs": _runs,
        "workers": _workers,
        "done_today_files": _done_today_files,
        "bus": {"events_today": _tot3, "mech_today": _mech3, "roots": len(_roots),
                "replies": _replies, "replied_roots": len(_replied & _roots) if _roots else len(_replied),
                "ask": _ask, "reply": _reply,
                "reply_rate": round(_reply / _ask, 3) if _ask else None,
                "thread_reply_rate": round(len(_replied & _roots) / len(_roots), 3) if _roots else None,
                "err_429": _err429, "err_timeout": _errto},
        "faults": {"systemd_failed_user": _fu_user, "systemd_failed_system": _fu_sys,
                   "ghost_in_wait": _ghost, "status_mismatch": _mismatch},
    }
    _days[_today] = _entry3
    if "--dry-run" not in sys.argv:
        _out3.parent.mkdir(parents=True, exist_ok=True)
        _tmp3 = _out3.with_suffix(".tmp")
        _tmp3.write_text(json.dumps({"updated_at": _entry3["updated_at"], "days": _days},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
        _tmp3.replace(_out3)
    print(f"--- 누적 집계(Z06): 오늘 이벤트 {_tot3} 기계 {_mech3} 응답률 {_entry3['bus']['reply_rate']} "
          f"완료파일 {_done_today_files} 429 {_err429} 타임아웃 {_errto} "
          f"실패유닛 user{len(_fu_user)}/sys{len(_fu_sys)} ghost {_ghost} mismatch {_mismatch} ---")
except Exception as _e:
    print("--- 누적 집계(Z06) 실패:", _e, "---")
