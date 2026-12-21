import pathlib
#!/usr/bin/env python3
"""zero_routines.py — 5분야 10종 0원 자동 루틴 러너 (261218-42).

토큰 0원. LLM 안 부른다. 새 타이머·서비스도 만들지 않는다 —
queue_auto_triage.py --routines 로 부르거나 손으로 한 번 돌린다.

기본은 미리보기(--apply 없으면 아무것도 바꾸지 않는다). 각 루틴은 이미 있는
0원 스크립트를 '부르는' 것이 원칙이고, 없던 검사만 여기서 직접 한다.

분야·10종
 1 큐·일꾼  (1) 유령/멈춤 일꾼 회수 점검   (2) 선행 완료 후속 자동 승격 (hold_unblock)
 2 앱        (3) 4대 앱 HTTP/API 0원 건강검진  (4) MuseWave 재생불가 곡 교체 후보 (zero_music_match)
 3 문서·색인 (5) .bak_*·미진행 서류 아카이브 후보  (6) 조사지도 INDEX·Meilisearch 동기화 (meili_sync)
 4 서버·NAS  (7) 폭주 고아 프로세스 컷 점검  (8) /dev/shm 캐시 유지 (shm_index_sync) · 코어 잠금 재잠금 (core_lock due)
 5 생활·돈   (9) 만료·실손·DIA 변화 사전 추출  (10) 교번앱 2호선 시각표 캐시 일일 갱신 (shift_line2_sync) · (11) 공부앱 오늘의 10문제 생성 (study_weak_plan today10)

쓰기: python3 zero_routines.py            # 미리보기(읽기만)
      python3 zero_routines.py --apply    # 안전한 것만 실제 적용
      python3 zero_routines.py --json

알림 시험(실제 폰 발송 없이): --notify-cmd=echo 또는 환경변수 ZERO_ROUTINES_NOTIFY_CMD=echo
      python3 zero_routines.py --only=r15 --apply --notify-cmd=echo
결과 상태: ~/.hermes/state/zero_routines.json (마지막 실행)
"""
import json
import pathlib
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, date

SCRIPTS = "/home/fred9303/.hermes/scripts"
PY = "/usr/bin/python3"
STATE = "/home/fred9303/.hermes/state/zero_routines.json"
DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
QROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
SHM_CACHE = "/dev/shm/n100_cache"


def _run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, out.strip()
    except Exception as e:
        return -1, "%s: %s" % (type(e).__name__, str(e)[:120])


REAL_NOTIFY = ("n100-notify", "/home/fred9303/.hermes/bin/n100-notify",
               "/usr/local/bin/n100-notify")


def _notify_cmd():
    """알림 발송 명령. --notify-cmd=... 또는 ZERO_ROUTINES_NOTIFY_CMD 로 갈아 끼운다.

    시험(--notify-cmd=echo)일 때는 실제 폰으로 아무것도 나가지 않고,
    발송 쿨다운 상태(sent)도 쓰지 않는다 — 시험이 진짜 알림을 막지 않게.
    """
    for a in sys.argv:
        if a.startswith("--notify-cmd="):
            return a.split("=", 1)[1]
        if a == "--no-notify":
            return "echo"
    env_cmd = os.environ.get("ZERO_ROUTINES_NOTIFY_CMD")
    if env_cmd:
        return env_cmd
    import shutil as _sh
    found = _sh.which("n100-notify")
    if found:
        return found
    for cand in REAL_NOTIFY:
        if cand.startswith("/") and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return "n100-notify"  # 261221-1913


def _is_real_notify(cmd):

    return os.path.basename(str(cmd).strip()) in [os.path.basename(x) for x in REAL_NOTIFY]


# ---------------------------------------------------------------- 1 큐·일꾼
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
    except OSError:
        pass
    stale = []
    now = datetime.now()
    prog = os.path.join(QROOT, "진행중")
    try:
        for wd in os.listdir(prog):
            wpath = os.path.join(prog, wd)
            if not os.path.isdir(wpath):
                continue
            for fn in os.listdir(wpath):
                if not fn.endswith(".md"):
                    continue
                try:
                    mt = datetime.fromtimestamp(os.path.getmtime(os.path.join(wpath, fn)))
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


# ---------------------------------------------------------------- 2 앱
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


def r04_music_unplayable(apply=False):
    # 261219 AA037 후속: 후보 목록(music_recover_candidates.json)도 같이 갱신해야
    # AA037 'exec 연결' 이 실제로 산출물을 남긴다.
    code, out = _run([PY, SCRIPTS + "/zero_music_match.py", "--report-only", "--candidates"], 90)
    txt = out.splitlines()[-1] if out.strip() else "응답없음"
    return {"name": "r04_music_unplayable", "field": "앱", "ok": code == 0,
            "summary": "MuseWave 가사·메타 점검: " + txt[:180], "detail": []}


# ---------------------------------------------------------------- 3 문서·색인
def r05_archive_candidates(apply=False):
    """공유 폴더의 .bak_* 와 오래된 미진행 서류 후보 수만 센다(이동은 --apply)."""
    roots = ["/mnt/nas_10tb/hermes/04_에이전트_협업/공유"]
    baks = 0
    for root in roots:
        try:
            for d in os.listdir(root):
                if ".bak_" in d or d.startswith("_bak"):
                    baks += 1
        except OSError:
            pass
    try:
        n = sum(1 for f in os.listdir(os.path.join(QROOT, "보류")) if f.endswith(".md"))
    except OSError:
        n = 0
    return {"name": "r05_archive_candidates", "field": "문서·색인", "ok": True,
            "summary": "공유 .bak_* %d건 · 보류 %d건 — 아카이브 후보(이동은 별도 승인)" % (baks, n),
            "detail": []}


def r06_meili_sync(apply=False):
    if not apply:
        return {"name": "r06_meili_sync", "field": "문서·색인", "ok": True,
                "summary": "Meilisearch 색인 동기화 미리보기(적용은 --apply)", "detail": []}
    if not _heavy_due("r06_meili_sync"):
        return _heavy_skip("r06_meili_sync", "문서·색인", "Meilisearch 전체 재색인")
    code, out = _run([PY, SCRIPTS + "/meili_sync.py"], 300)
    if code == 0:
        _heavy_mark("r06_meili_sync")
    tail = out.splitlines()[-1] if out.strip() else ""
    return {"name": "r06_meili_sync", "field": "문서·색인", "ok": code == 0,
            "summary": "Meilisearch 색인 동기화: " + tail[:160], "detail": []}


# ---------------------------------------------------------------- 4 서버·NAS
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


# ---------------------------------------------------------------- 5 생활·돈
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
    return {"name": "r11_study_today10", "field": "생활·돈", "ok": code in (0,),
            "summary": "공부앱 오늘의 10문제: " + tail[:160], "detail": []}


def r20_field_quiz(apply=False):
    """261219-919: 2호선 비상 6종 → 공부앱 1일 1실무 퀴즈(study_field_quiz.json) 생성."""
    code, out = _run([PY, SCRIPTS + "/study_field_quiz.py"], 60)
    tail = out.splitlines()[-1] if out.strip() else ""
    return {"name": "r20_field_quiz", "field": "생활·돈", "ok": code in (0,),
            "summary": "공부앱 1일 1실무 퀴즈: " + tail[:160], "detail": []}


def r12_dia_db_build(apply=False):
    """AA036: 교번표 DIA JSON -> SQLite DB 자동 갱신(shift_db_build). JSON 이 DB 보다 새로울 때만 다시 빌드."""
    js = os.path.join(DASH, "shift_dia.json")
    db = os.path.join(DASH, "shift_dia.db")
    try:
        if os.path.isfile(db) and os.path.isfile(js) and os.path.getmtime(db) >= os.path.getmtime(js):
            return {"name": "r12_dia_db_build", "field": "생활·돈", "ok": True,
                    "summary": "교번 다이아 DB 최신 (json 보다 새로움, 재빌드 생략)", "detail": []}
    except OSError:
        pass
    code, out = _run([PY, SCRIPTS + "/shift_db_build.py"], 120)
    tail = out.splitlines()[-1] if out.strip() else ""
    return {"name": "r12_dia_db_build", "field": "생활·돈", "ok": code in (0,),
            "summary": "교번 다이아 DB 빌드: " + tail[:160], "detail": []}


DEDUPE_MD = "/home/fred9303/.hermes/state/nas_dedupe_report.md"
DEDUPE_JSON = "/home/fred9303/.hermes/state/nas_dedupe_report.json"


def r13_nas_dedupe(apply=False):
    """AA040: NAS 중복정리 다이어트 보고를 0토큰으로 생성(읽기 전용, 삭제·이동 없음)."""
    code, out = _run([PY, SCRIPTS + "/nas_dedupe_report.py", "--md", DEDUPE_MD, "--json", DEDUPE_JSON,
                      "--max-seconds", "120", "--read-budget-mb", "800"], 200)
    tail = out.splitlines()[-1] if out.strip() else ""
    cand = ""
    try:
        if os.path.exists(DEDUPE_MD):
            cand = " | 보고서=%s (%d bytes)" % (DEDUPE_MD, os.path.getsize(DEDUPE_MD))
    except OSError:
        pass
    return {"name": "r13_nas_dedupe", "field": "서버·NAS", "ok": code in (0,),
            "summary": "NAS 중복정리 보고: " + tail[:170] + cand, "detail": []}


DATA_DIR = os.path.join(DASH, "data")
STUDY_MIRROR_DIR = os.path.join("/home/fred9303", "hot_cache", "nas_mirror", "study")
STUDY_SRC_DIR = "/mnt/nas_10tb/hermes/01_부산교통공사_운전직"
DIVERGE_JSON = "/home/fred9303/.hermes/state/study_data_divergence.json"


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


RADAR = "/home/fred9303/.hermes/runtime/state/chabun_radar_last.json"
ENTRY_STATE = "/home/fred9303/.hermes/state/invest_entry_alert.json"
ENTRY_BOARD = "/home/fred9303/.hermes/state/invest_entry_board.json"
RADAR_COOLDOWN = "/tmp/radar_ntfy_cooldown.json"
ENTRY_COOL = 600        # 같은 종목 같은 신호는 10분에 한 번만
ENTRY_MAX_STALE = 1200  # 레이더 자료가 20분보다 낡으면 알림 없음
ENTRY_MAX_ALERTS = 5    # 한 번에 최대 5건
ENTRY_RADAR_DEDUP = 1200  # 레이더가 같은 신호를 20분 안에 이미 보냈으면 중복 발송하지 않는다


def _entry_signal_text(r):
    """신호 문구 → 짧은 한글 이름 (같은 뜻은 같은 열쇠로 묶는다)."""
    out = []
    for sg in (r.get("signals") or []):
        t = str(sg)
        if "볼린저 하단" in t:
            out.append("볼밴하단")
        elif "EMA20 리테스트" in t:
            out.append("EMA20리테스트")
        elif "과매도" in t:
            out.append("RSI과매도")
        elif "과열" in t:
            out.append("RSI과열")
        elif "볼륨스파이크" in t:
            out.append("볼륨스파이크")
        elif "저항" in t:
            out.append("저항돌파")
        elif "저점" in t:
            out.append("저점지지")
        else:
            out.append(t[:16])
    return out


def _radar_sent_recently(sym, raw_signals, now):
    """레이더(chabun_live_radar)가 같은 종목·같은 신호를 최근에 직접 보냈는지.
    레이더는 숫자만 다른 같은 신호를 한 신호로 보므로 그 규칙(괄호 숫자 제거·정렬)을 그대로 따른다."""
    try:
        cd = json.load(open(RADAR_COOLDOWN, encoding="utf-8")) or {}
    except Exception:
        return False
    norm = sorted(re.sub(r"\([\d.,]+\)", "", str(s)).strip() for s in (raw_signals or []))
    t = cd.get("%s:%s" % (sym, "|".join(norm)))
    try:
        return bool(t) and (now - float(t)) < ENTRY_RADAR_DEDUP
    except Exception:
        return False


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


def r16_daily_cleanup(apply=False):
    """261219-487 (keyring_2 2026-12-19): 일회성 잔재 자동 청소 영구화.
    /tmp/*.py 24시간 초과 · .bak* 는 24시간 지난 것만 파일당 최신 1개 남기고 삭제(444 코어·인우 제외).
    261221-544: 24시간 안에 만든 백업은 지우지 않는다(수리 중 원본 복원 불가 방지).
    """
    import glob as _glob
    now = time.time()
    day = 86400
    # (1) /tmp/*.py 24시간 초과
    tmp = [f for f in _glob.glob("/tmp/*.py") if os.path.isfile(f) and now - os.path.getmtime(f) > day]
    # (2) .bak* 최신 1개만 남김 — 단 24시간 안에 만든 백업은 건드리지 않는다
    #     261221-544: 수리 도중 만든 .bak 이 몇 분 만에 지워져 원본 복원이 불가능했다.
    #     지우지 않고 24시간 지난 것만, 그것도 파일당 최신 1개를 남기고 정리한다.
    PROTECT_S = 24 * 3600

    def _baks(pat):
        fs = [f for f in _glob.glob(pat) if os.path.isfile(f)]
        groups = {}
        for f in fs:
            groups.setdefault(f.split(".bak")[0], []).append(f)
        old = []
        protected = 0
        for _b, g in groups.items():
            g.sort(key=lambda x: os.path.getmtime(x), reverse=True)
            for f in g[1:]:
                try:
                    age = now - os.path.getmtime(f)
                except OSError:
                    protected += 1
                    continue
                if age < PROTECT_S:
                    protected += 1   # 오늘 만든 백업은 보호
                    continue
                old.append(f)
        return len(fs), len(old), old, protected
    d_tot, d_old, d_list, d_prot = _baks(DASH + "/*.bak*")
    s_tot, s_old, s_list, s_prot = _baks(SCRIPTS + "/*.bak*")
    removed_tmp = removed_bak = 0
    if apply:
        for f in tmp:
            try:
                os.remove(f); removed_tmp += 1
            except OSError:
                pass
        for f in (d_list + s_list):
            try:
                os.remove(f); removed_bak += 1
            except OSError:
                pass
    summary = ("/tmp/*.py 24h↑ %s · dashboard .bak %d→%d · scripts .bak %d→%d%s"
               % (("%d 삭제" % removed_tmp) if apply else ("%d 대상" % len(tmp)),
                  d_tot, d_tot - (removed_bak if apply else len(d_list)),
                  s_tot, s_tot - (0 if apply else 0) if False else (s_tot - 0),
                  "" if apply else " (미리보기)"))
    summary = ("/tmp/*.py 24h↑ %d · dash .bak %d(정리대상 %d·보호 %d) · scripts .bak %d(정리대상 %d·보호 %d)%s"
               % (removed_tmp if apply else len(tmp), d_tot, d_old, d_prot,
                  s_tot, s_old, s_prot,
                  "" if apply else " (미리보기)"))
    return {"name": "r16_daily_cleanup", "field": "자원·정리", "ok": True, "summary": summary,
            "detail": []}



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


def r17_silent_failure_watch(apply=False):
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
        except Exception:
            pass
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
        except Exception:
            pass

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
        return {"name": "r17_silent_failure_watch", "field": "고장감시", "ok": True,
                "summary": "정상 (failed=0, burst=0, ghost=0 · 무알림)", "detail": []}
    # 261221: 남의 유닛 failed 는 '경보'지 이 러너의 고장이 아니다.
    # failed_units 를 NG 로 승격하면 zero-routines 자신이 failed 가 되고 다음 회차가
    # 그것을 또 감지해 self-sustaining streak(7일 257회)이 됐다. 경보 발행은 그대로 두고 ok 만 분리한다.
    warn_only = all(f.startswith("failed_units=") for f in faults)
    return {"name": "r17_silent_failure_watch", "field": "고장감시", "ok": warn_only,
            "summary": f"고장{'경보' if warn_only else '감지'}: {'; '.join(faults)} ({','.join(acted) or 'cool/dry'})",
            "detail": faults}


# ---------------------------------------------------------------- 6 DB 백업·무결성 (261219-484)
DB_INTEG_STATE = "/home/fred9303/.hermes/state/zero_db_backup_integrity.json"
DB_INTEG_DIR = "/home/fred9303/.hermes/state/db_backup_integrity"
DB_INTEG_PERIOD = 24 * 3600
DB_INTEG_KEEP = 3
DB_INTEG_TARGETS = [
    ("state.db", "/home/fred9303/.hermes/state.db"),
    ("tickets_wal.db", "/home/fred9303/.hermes/state/tickets_wal.db"),
    ("queue_ledger.db", "/home/fred9303/.hermes/state/queue_ledger.db"),
    ("queue.db", "/home/fred9303/.hermes/state/queue.db"),
    ("shift_dia.db", "/home/fred9303/.hermes/services/runtime/dashboard/shift_dia.db"),
    ("investigation_log.db", "/home/fred9303/.hermes/investigation_log.db"),
    ("music_search.db", "/home/fred9303/.hermes/services/runtime/dashboard/music_search.db"),
    ("life_items.db", "/home/fred9303/.hermes/services/runtime/dashboard/life_items.db"),
]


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
            dcon = sqlite3.connect(dst)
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
    except OSError:
        pass
    good_n = sum(1 for r in results if r.get("ok"))
    return {"name": "r18_db_backup_integrity", "field": "서버·NAS", "ok": ok_all,
            "summary": "DB 백업 %d/%d · integrity_check %s (%.1fs) → %s"
                       % (good_n, len(results), "PASS" if ok_all else "FAIL",
                          time.time() - t0, daydir),
            "detail": detail[:12]}


CHROME_CLEANUP_SAFE_UNITS = (
    "pickle-bridge.service", "hermes-dashboard-web.service",
    "hermes-queue-watcher.service", "hermes-queue-push.service",
    "hermes-wake-subscriber.service", "hermes-presence-sync.service",
    "hermes-backlog-worker.service", "hermes-pipeline-meta-loop.service",
)


def _chrome_parent_comm(ppid):
    try:
        return open("/proc/%d/comm" % ppid, encoding="utf-8").read().strip()
    except Exception:
        return ""


def _chrome_cgroup_unit(pid):
    try:
        txt = open("/proc/%d/cgroup" % pid, encoding="utf-8").read()
    except Exception:
        return ""
    tail = txt.replace("\n", "").split("::")[-1]
    parts = [x.strip() for x in tail.split("/") if x.strip()]
    return parts[-1] if parts else ""


def _chrome_is_orphan(ppid, pid):
    """부모가 없거나(ppid=1) systemd(user) 로 재부모화된 고아만 True.
    실제 서비스 유닛(.service)에 속한 프로세스는 고아 모양이어도 건드리지 않는다(오살 방지)."""
    if ppid != 1:
        if os.path.exists("/proc/%d" % ppid) and _chrome_parent_comm(ppid) != "systemd":
            return False
    unit = _chrome_cgroup_unit(pid)
    if unit.endswith(".service") and unit not in CHROME_CLEANUP_SAFE_UNITS:
        return False
    return True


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




def _run_zero_script(script_name, routine_name, field, apply=False):
    sp = os.path.join(os.path.dirname(os.path.abspath(__file__)), script_name)
    if not os.path.exists(sp):
        return {"name": routine_name, "field": field, "ok": False,
                "summary": f"{script_name} 없음", "detail": []}
    cmd = ["python3", sp] + (["--apply"] if apply else [])
    rc, out = _run(cmd, timeout=45)
    line = (out or "").strip().splitlines()[-1] if (out or "").strip() else f"rc={rc}"
    return {"name": routine_name, "field": field, "ok": (rc == 0),
            "summary": line[:180], "detail": [] if rc == 0 else [out[:300]]}


def r21_wait_ready_normalizer(apply=False):
    return _run_zero_script("wait_ready_normalizer.py", "r21_wait_ready_normalizer", "큐·정합", apply)


def r22_hold_due_reclaimer(apply=False):
    return _run_zero_script("hold_due_reclaimer.py", "r22_hold_due_reclaimer", "큐·정합", apply)


def r23_proposal_dedup_closer(apply=False):
    return _run_zero_script("proposal_dedup_closer.py", "r23_proposal_dedup_closer", "큐·정합", apply)


# ---------------------------------------------------------------- 유휴 일꾼 P0 펌프 (261219-918)
PUMP_STATE = "/home/fred9303/.hermes/state/idle_p0_pump.json"


def _pump_state():
    try:
        return json.load(open(PUMP_STATE, encoding="utf-8"))
    except Exception:
        return {}


def _pump_save(d):
    try:
        os.makedirs(os.path.dirname(PUMP_STATE), exist_ok=True)
        tmp = PUMP_STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, PUMP_STATE)
    except OSError:
        pass


def idle_workers():
    """지금 빈손으로 일을 받을 수 있는 일꾼(worker_verdict 기준·진행중 없음·선작업 전용 제외)."""
    try:
        import worker_verdict as _wv
        import ticket_wake as _tw
    except Exception:
        return []
    try:
        names = _tw.roster()
    except Exception:
        return []
    out = []
    for w in names:
        try:
            if _tw.holds_ticket(w) or _tw._is_prework_only(w):
                continue
            if _tw.is_blocked_status(_tw.worker_status(w)):
                continue
            v = _wv.judge(w)
            if not v.get("assignable") or v.get("working"):
                continue
        except Exception:
            continue
        out.append(w)
    return out


def p0_ready_tickets():
    """대기/ 의 ready P0(priority<=1) 티켓."""
    try:
        import queue_board as _qb
    except Exception:
        return []
    out = []
    wdir = os.path.join(QROOT, "대기")
    try:
        names = sorted(n for n in os.listdir(wdir) if n.endswith(".md") and ".bak" not in n)
    except OSError:
        return []
    for fn in names:
        p = os.path.join(wdir, fn)
        try:
            meta, _body = _qb.parse(pathlib.Path(p))
        except Exception:
            continue
        if str(meta.get("ready", "")).strip().lower() != "true":
            continue
        try:
            pr = _qb.meta_prio(meta, 50)
        except Exception:
            continue
        if pr > 1:
            continue
        out.append({"id": str(meta.get("id") or fn.split("_")[0]), "file": fn,
                    "owner": str(meta.get("owner") or "any").strip(), "prio": pr})
    return out


def _pump_launch(w):
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    try:
        p = subprocess.run(["systemctl", "--user", "start", "--no-block",
                            "agent-wake@%s.service" % w],
                           capture_output=True, text=True, timeout=10, env=env)
        return p.returncode == 0
    except Exception:
        return False


def _pump_notify(msg):
    try:
        subprocess.run([PY, SCRIPTS + "/team_bus.py", "send", "#총괄", msg,
                        "--from", "zero_routines", "--kind", "wake"],
                       capture_output=True, text=True, timeout=15)
        return True
    except Exception:
        return False


def pump_idle_p0(apply=False, min_interval_sec=300, _idle=None, _tickets=None,
                 _launch=None, _notify=None, _now=None):
    """유휴 일꾼과 P0 ready 대기 티켓이 함께 있으면 즉시 깨운다(0토큰). 결과 dict."""
    now = time.time() if _now is None else _now
    st = _pump_state()
    if min_interval_sec and now - float(st.get("last_run") or 0) < min_interval_sec:
        return {"ok": True, "skipped": "throttle", "idle": 0, "p0": 0, "woken": []}
    try:
        import load_gate as _lg
        _g = _lg.check()
        if not _g.get("allowed", True):
            return {"ok": True, "skipped": "load_gate", "load1": _g.get("load1"),
                    "d_state": _g.get("d_state"), "reason": _g.get("reason"), "woken": []}
        if _g.get("jitter_s"):
            time.sleep(_g["jitter_s"])
    except Exception:
        try:
            import dynamic_load_limit as _dll
            load1 = os.getloadavg()[0]
            lim = _dll.get_load_limit(15.0)
            if load1 > lim:
                return {"ok": True, "skipped": "load", "load1": round(load1, 1), "limit": lim, "woken": []}
        except Exception:
            pass
    idle = idle_workers() if _idle is None else list(_idle)
    tickets = p0_ready_tickets() if _tickets is None else list(_tickets)
    matches = []
    if idle and tickets:
        try:
            import queue_board as _qb
        except Exception:
            _qb = None
        used_files = set()
        for w in idle:
            for t in tickets:
                if t["file"] in used_files:
                    continue
                if t.get("owner") not in ("any", "", w, "미정", "none", "null"):
                    continue
                if _qb is not None:
                    try:
                        p = os.path.join(QROOT, "대기", t["file"])
                        meta, _body = _qb.parse(pathlib.Path(p))
                        if not _qb.usable(p, meta, w):
                            continue
                    except Exception:
                        pass
                matches.append((w, t["id"], t["file"]))
                used_files.add(t["file"])
                break
    launch = _pump_launch if _launch is None else _launch
    notify = _pump_notify if _notify is None else _notify
    woken = []
    lw = dict(st.get("last_wake") or {})
    for w, tid, fn in matches:
        if now - float(lw.get(w) or 0) < 300:
            continue
        if apply:
            ok = bool(launch(w))
            if not ok:
                continue
            lw[w] = now
            woken.append(w)
            notify("[P0펌프] 유휴 %s → P0 %s 즉시 깨움" % (w, tid))
    if apply:
        st["last_run"] = now
        st["last_wake"] = lw
        _pump_save(st)
    return {"ok": True, "idle": len(idle), "idle_names": idle[:6], "p0": len(tickets),
            "matched": len(matches), "woken": woken, "apply": bool(apply)}


def r25_idle_p0_pump(apply=False):
    r = pump_idle_p0(apply=apply)
    w = ",".join(r.get("woken") or []) or str(r.get("skipped") or "-")
    return {"name": "r25_idle_p0_pump", "field": "큐·일꾼", "ok": bool(r.get("ok")),
            "summary": ("유휴 일꾼 %d · P0 ready %d · 깨움 %s" % (r.get("idle", 0), r.get("p0", 0), w))[:170],
            "detail": r.get("idle_names", [])}


def r24_app_health_zero_check(apply=False):
    return _run_zero_script("app_health_zero_check.py", "r24_app_health_zero_check", "앱·품질", apply)


# ---------------------------------------------------------------- 지식 그물망 (261219-889)
# 코드파일 ↔ 티켓 ↔ 조사지도 ↔ 레시피 ↔ 교훈을 0원으로 이어 단일 dependency_mesh.json +
# 조사지도/그래프_맵.md(옵시디언 [[위키링크]])를 만든다. 새 데몬 없음 — 이 루틴(r26)만 15분 주기에 얹는다.
# 인우 폴더는 건드리지 않고, 활성 티켓 + 최근 완료 티켓만 읽어 증분 갱신한다.
SHARE_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
MAP_DIR = SHARE_DIR + "/조사지도"
RECIPE_FILE = QROOT + "/성공레시피.json"
LESSON_FILE = SHARE_DIR + "/lessons_learned.jsonl"
MESH_PATH = "/home/fred9303/.hermes/state/dependency_mesh.json"
MESH_CACHE = "/home/fred9303/.hermes/state/knowledge_mesh_cache.json"
MESH_MAP_CACHE = "/home/fred9303/.hermes/state/knowledge_mesh_mapcache.json"
MESH_MAP_MD = MAP_DIR + "/그래프_맵.md"
MESH_DONE_LIMIT = 300
MESH_ACTIVE_LANES = ("대기", "진행중", "보류")

MESH_DOMAINS = (
    ("1) 협업큐·코어", ("queue_board.py", "factory_supervisor.py", "ticket_wake.py", "team_bus.py")),
    ("2) 8082 대시보드·통합관제", ("index.html", "server.py", "routes/system.py", "routes/collab.py")),
    ("3) 교번표 앱", ("shift.html", "routes/shift.py")),
    ("4) 뮤직앱 MuseWave", ("music.html", "routes/music.py")),
    ("5) 공부앱·교재", ("study.html", "routes/study.py")),
    ("6) 투자 데스크", ("invest.html", "routes/investment.py")),
    ("7) 0원 루틴·청소·절전", ("zero_routines.py", "queue_auto_triage.py", "auto_queue_self_heal.py")),
    ("8) 선작업·지원팀·레시피·교훈", ("free_team_prework.py", "compound_loop.py", "lesson_store.py")),
    ("9) 지식 API·유튜브·조사지도", ("knowledge_compound_ingest.py", "research_db.py")),
    ("10) 생활·돈·보안", ("life.html", "aptech.html", "ledger.html", "routes/life.py")),
)

_MESH_FILE_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./\-]*\.(?:py|html|js|json|jsonl|db|sh|css|yaml|yml|sql)")
_MESH_LINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
_MESH_TID_RE = re.compile(r"(?:2612\d\d|PROP-\d{8}|AA\d{3})[-A-Za-z0-9_]*")


def _mesh_read(path, limit=300000):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read(limit)
    except Exception:
        return ""


def _mesh_frontmatter(text):
    meta = {}
    if not text or not text.startswith("---"):
        return meta, text or ""
    end = text.find("\n---", 3)
    if end == -1:
        return meta, text
    head = text[3:end]
    body = text[end + 4:]
    for line in head.splitlines():
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if k:
            meta[k] = v
    return meta, body


def _mesh_norm_file(raw):
    s = str(raw or "").strip().strip("\"'`").strip()
    if not s or s in ("없음", "미지정", "-", "none", "None", "null"):
        return ""
    s = s.replace("\\", "/")
    for pre in ("/home/fred9303/.hermes/services/runtime/dashboard/", DASH + "/"):
        if s.startswith(pre):
            s = "dash:" + s[len(pre):]
            break
    for pre in ("/home/fred9303/.hermes/scripts/", SCRIPTS + "/"):
        if s.startswith(pre):
            s = "script:" + s[len(pre):]
            break
    s = s.lstrip("./")
    if s.startswith("dash:"):
        return s[len("dash:"):].split("/")[-1] if "/" not in s[len("dash:"):] else s[len("dash:"):]
    if s.startswith("script:"):
        return s[len("script:"):].split("/")[-1] if "/" not in s[len("script:"):] else s[len("script:"):]
    return s


def _mesh_file_key(raw):
    s = _mesh_norm_file(raw)
    if not s:
        return ""
    if ("/" in s and not _mesh_exists_cached(os.path.join(DASH, s))
            and _mesh_exists_cached(os.path.join(SCRIPTS, s.split("/")[-1]))):
        return s.split("/")[-1]
    return s


_MESH_EXISTS_CACHE = {}
# 261220-904: CIFS 에서 파일마다 stat 하는 대신 디렉터리를 한 번만 훑어 집합으로 만든다.
# (_mesh_build 한 회차에 os.path.exists 가 3,123회 → 디렉터리 listdir 몇 회)
_MESH_DIRLIST = {}


def _mesh_dirlist(root, max_depth=3):
    """root 아래 상대경로 집합. 한 회차 안에서 한 번만 만든다(캐시)."""
    key = (root, max_depth)
    got = _MESH_DIRLIST.get(key)
    if got is not None:
        return got
    files = set()
    base_depth = str(root).rstrip("/").count("/")
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            if str(dirpath).rstrip("/").count("/") - base_depth >= max_depth:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames
                           if d not in ("node_modules", "__pycache__", ".git", "backups", "_티켓백업")]
            rel = os.path.relpath(dirpath, root)
            for fn in filenames:
                files.add(fn if rel == "." else os.path.join(rel, fn))
    except OSError:
        pass
    _MESH_DIRLIST[key] = files
    return files


def _mesh_exists_cached(path):
    """경로 존재 여부. DASH·SCRIPTS 아래면 디렉터리 목록으로, 그 밖은 stat 으로 판정한다."""
    v = _MESH_EXISTS_CACHE.get(path)
    if v is not None:
        return v
    for _root in (DASH, SCRIPTS):
        _pre = _root.rstrip("/") + "/"
        if path.startswith(_pre):
            v = os.path.relpath(path, _root) in _mesh_dirlist(_root)
            break
    else:
        try:
            v = os.path.exists(path)
        except OSError:
            v = False
    _MESH_EXISTS_CACHE[path] = v
    return v


def _mesh_file_exists(key):
    if not key:
        return False
    if "." not in key.split("/")[-1]:
        return False
    return (_mesh_exists_cached(os.path.join(DASH, key))
            or _mesh_exists_cached(os.path.join(SCRIPTS, key.split("/")[-1])))


def _mesh_skip(path):
    p = str(path)
    if any(x in p for x in ("_티켓백업", "/_archive", "/_아카이브", "/backups", "/백업", "/완료_아카이브", "/취소")):
        return True
    name = os.path.basename(p)
    return name.startswith(".") or ".bak" in name


def _mesh_split_ids(raw):
    out = []
    for x in re.split(r"[,\s]+", str(raw or "")):
        x = x.strip().strip("\"'[]")
        if x and _MESH_TID_RE.fullmatch(x) and x not in out:
            out.append(x)
    return out


def _mesh_files_in_text(text):
    out = []
    for m in _MESH_FILE_RE.finditer(text or ""):
        k = _mesh_file_key(m.group(0))
        if k and k not in out and len(k) <= 90:
            out.append(k)
    return out


def _mesh_wiki(name):
    s = str(name or "")
    if s.endswith(".md"):
        s = s[:-3]
    return s


def _mesh_ticket_paths():
    root = pathlib.Path(QROOT)
    out = []
    for lane in MESH_ACTIVE_LANES:
        d = root / lane
        if not d.exists():
            continue
        try:
            for p in sorted(d.rglob("*.md")):
                if not _mesh_skip(p):
                    out.append((lane, p))
        except OSError:
            pass
    done = root / "완료"
    if done.exists():
        cands = []
        try:
            for p in done.rglob("*.md"):
                if _mesh_skip(p):
                    continue
                try:
                    cands.append((p.stat().st_mtime, p))
                except OSError:
                    continue
        except OSError:
            pass
        cands.sort(key=lambda x: -x[0])
        for _mt, p in cands[:MESH_DONE_LIMIT]:
            out.append(("완료", p))
    return out


def _mesh_load_mapcache():
    """261220-904: 조사지도 md 파싱 결과를 mtime·size 로 캐시한다(CIFS 재읽기 제거)."""
    try:
        return json.loads(_mesh_read(MESH_MAP_CACHE, 4000000) or "{}").get("entries") or {}
    except Exception:
        return {}


def _mesh_load_cache():
    try:
        return json.loads(_mesh_read(MESH_CACHE, 8000000) or "{}").get("entries") or {}
    except Exception:
        return {}


def _mesh_parse_ticket(lane, path, text):
    meta, body = _mesh_frontmatter(text)
    tid = str(meta.get("id") or "").strip()
    if not tid:
        m = _MESH_TID_RE.search(os.path.basename(str(path)))
        tid = (m.group(0).rstrip("_") if m else os.path.splitext(os.path.basename(str(path)))[0][:32])
    files = []
    for x in [meta.get("target_file") or ""] + str(meta.get("files") or "").split(","):
        k = _mesh_file_key(x)
        if k and k not in files:
            files.append(k)
    deps = []
    for k in ("depends_on", "after", "parent", "representative_ticket"):
        for x in _mesh_split_ids(meta.get(k)):
            if x != tid and x not in deps:
                deps.append(x)
    body_files = [k for k in _mesh_files_in_text(body) if _mesh_file_exists(k)]
    links = [m.group(1).strip() for m in _MESH_LINK_RE.finditer(body) if m.group(1).strip()]
    dur = None
    try:
        if str(meta.get("duration_min") or "").strip() != "":
            dur = float(meta.get("duration_min"))
            dur = int(dur) if dur == int(dur) else dur
    except Exception:
        dur = None
    rec = {
        "id": tid,
        "lane": lane,
        "title": str(meta.get("title") or os.path.splitext(os.path.basename(str(path)))[0])[:120],
        "project": str(meta.get("project") or "")[:40],
        "target_file": _mesh_file_key(meta.get("target_file") or ""),
        "files": files,
        "body_files": body_files[:12],
        "depends_on": deps,
        "chain": str(meta.get("chain") or "")[:160],
        "worker": str(meta.get("completed_by") or meta.get("claimed_by") or meta.get("owner") or "").strip().lower(),
        "claim_worker": str(meta.get("claimed_by") or meta.get("owner") or "").strip().lower(),
        "duration_min": dur,
        "used_research_map": str(meta.get("used_research_map") or "").strip().lower(),
        "recipe_id": str(meta.get("recipe_id") or "").strip(),
        "llm_calls": None,
        "tokens_est": None,
        "completed_at": str(meta.get("completed_at") or meta.get("verified_at") or "")[:19],
        "links": links[:40],
        "has_map_ref": ("## 조사지도 참조" in body) or ("조사지도 참조" in body),
        "path": str(path),
    }
    return tid, rec, body


def _mesh_collect():
    """티켓·조사지도·레시피·교훈을 읽는다. 캐시(mtime·size)로 바뀐 파일만 다시 읽는다(증분)."""
    cache = _mesh_load_cache()
    new_cache = {}
    tickets = {}
    bodies = {}
    for lane, p in _mesh_ticket_paths():
        sp = str(p)
        try:
            stt = p.stat()
            sig = [int(stt.st_mtime), stt.st_size]
        except OSError:
            continue
        ent = cache.get(sp)
        if ent and ent.get("sig") == sig and ent.get("rec"):
            tid, rec, body_head = ent.get("tid"), ent.get("rec"), ent.get("body_head") or ""
        else:
            text = _mesh_read(sp)
            if not text:
                continue
            tid, rec, body = _mesh_parse_ticket(lane, p, text)
            body_head = body[:5000]
            ent = {"sig": sig, "tid": tid, "rec": rec, "body_head": body_head}
        new_cache[sp] = ent
        rec = dict(rec)
        rec["lane"] = lane
        if tid in tickets:
            continue
        tickets[tid] = rec
        bodies[tid] = ent.get("body_head") or ""

    maps = {}
    new_map_cache = {}
    map_dir = pathlib.Path(MAP_DIR)
    if map_dir.exists():
        map_cache = _mesh_load_mapcache()
        for p in sorted(map_dir.glob("*.md")):
            name = p.name
            if name in ("INDEX.md", "그래프_맵.md") or ".bak" in name or name.startswith("."):
                continue
            try:
                _mst = p.stat()
                _msig = [int(_mst.st_mtime), _mst.st_size]
            except OSError:
                continue
            _ment = map_cache.get(str(p))
            if _ment and _ment.get("sig") == _msig and _ment.get("rec"):
                maps[name] = _ment["rec"]
                new_map_cache[str(p)] = _ment
                continue
            text = _mesh_read(str(p), 200000)
            title = ""
            for ln in text.splitlines():
                s = ln.strip().lstrip("#").strip()
                if s and not s.startswith("---"):
                    title = s[:90]
                    break
            mfiles = [k for k in _mesh_files_in_text(text) if _mesh_file_exists(k)]
            mtids = []
            for m in _MESH_TID_RE.finditer(text):
                t = m.group(0)
                if t not in mtids and len(t) <= 24:
                    mtids.append(t)
            links = [m.group(1).strip() for m in _MESH_LINK_RE.finditer(text) if m.group(1).strip()]
            _rec = {"name": name, "stem": name[:-3], "title": title, "files": mfiles[:25],
                    "tickets": mtids[:30], "links": links[:30]}
            maps[name] = _rec
            new_map_cache[str(p)] = {"sig": _msig, "rec": _rec}
    map_stems = {v["stem"]: k for k, v in maps.items()}

    recipes = {}
    try:
        rj = json.loads(_mesh_read(RECIPE_FILE, 4000000) or "{}")
        for r in rj.get("recipes") or []:
            key = str(r.get("key") or "").strip()
            if not key:
                continue
            rfiles = []
            for f in r.get("files") or []:
                k = _mesh_file_key(f)
                if k and k not in rfiles:
                    rfiles.append(k)
            for k in _mesh_files_in_text(r.get("증거") or ""):
                if _mesh_file_exists(k) and k not in rfiles:
                    rfiles.append(k)
            recipes[key] = {"key": key, "ticket": str(r.get("ticket") or "").strip(),
                            "title": str(r.get("title") or "")[:100], "files": rfiles[:8],
                            "added": str(r.get("added") or "")[:19],
                            "다시쓸것": str(r.get("다시쓸것") or "")[:160]}
    except Exception:
        recipes = {}

    lessons = []
    try:
        for ln in _mesh_read(LESSON_FILE, 2000000).splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                j = json.loads(ln)
            except Exception:
                continue
            if isinstance(j, dict):
                lessons.append({"ts": str(j.get("ts") or "")[:19], "ticket": str(j.get("ticket") or "").strip(),
                                "area": str(j.get("area") or "")[:30], "lesson": str(j.get("lesson") or "")[:200]})
    except Exception:
        lessons = []
    # 연쇄(후속) 티켓 파일명으로 부모를 훑는다 — 보류_중복정리·취소에 간 후속까지 '있음'으로 본다.
    chain_parents = set()
    root = pathlib.Path(QROOT)
    for sub in ("대기", "진행중", "보류", "완료", "취소", "보류_중복정리"):
        d = root / sub
        if not d.exists():
            continue
        try:
            for p in d.rglob("auto_chain_*.md"):
                m = re.match(r"auto_chain_(.+?)_\d+_", p.name)
                if m:
                    chain_parents.add(m.group(1))
        except OSError:
            pass
    return tickets, bodies, maps, map_stems, recipes, lessons, new_cache, chain_parents, new_map_cache


def _mesh_build(apply=False):
    tickets, bodies, maps, map_stems, recipes, lessons, new_cache, chain_parents, new_map_cache = _mesh_collect()
    files = {}

    def _node(key):
        n = files.get(key)
        if n is None:
            kind = "기타"
            if key.startswith("routes/") or key.endswith(".html") or key in ("server.py", "index.html"):
                kind = "대시보드"
            elif _mesh_exists_cached(os.path.join(SCRIPTS, key.split("/")[-1])):
                kind = "스크립트"
            path = ""
            for cand in (os.path.join(DASH, key), os.path.join(SCRIPTS, key.split("/")[-1])):
                if _mesh_exists_cached(cand):
                    path = cand
                    break
            n = {"name": key, "path": path, "kind": kind, "tickets": [], "active_tickets": [],
                 "recent_done": [], "maps": [], "recipes": [], "lessons": [],
                 "affected": [], "score": 0}
            files[key] = n
        return n

    # 도메인 대표 파일은 항상 등록
    for _label, names in MESH_DOMAINS:
        for nm in names:
            k = _mesh_file_key(nm)
            if k and _mesh_file_exists(k):
                _node(k)

    # 티켓 → 파일·맵·레시피·교훈 연결
    ticket_maps = {}
    for tid, t in tickets.items():
        fkeys = []
        for f in list(t.get("files") or []) + list(t.get("body_files") or []):
            k = _mesh_file_key(f) if f else ""
            if k and k not in fkeys:
                fkeys.append(k)
        t["files"] = fkeys[:14]
        body = bodies.get(tid, "")
        for name, m in maps.items():
            if name in body or (m["stem"] and m["stem"] in body):
                ticket_maps.setdefault(tid, []).append(name)
        t["maps"] = ticket_maps.get(tid, [])[:8]
        t["links_resolved"] = []
        for l in t.get("links") or []:
            k = _mesh_file_key(l)
            if k in files:
                t["links_resolved"].append(k)
            elif l in map_stems:
                if map_stems[l] not in t["maps"]:
                    t["maps"].append(map_stems[l])
            elif l in tickets and l != tid:
                t["links_resolved"].append("ticket:" + l)
        for k in fkeys:
            n = _node(k)
            if tid not in n["tickets"]:
                n["tickets"].append(tid)
            if t.get("lane") == "완료":
                if tid not in n["recent_done"]:
                    n["recent_done"].append(tid)
            else:
                if tid not in n["active_tickets"]:
                    n["active_tickets"].append(tid)
        for mn in t.get("maps") or []:
            m = maps.get(mn)
            if m and tid not in m["tickets"]:
                m["tickets"].append(tid)

    # 조사지도 → 파일 연결
    for name, m in maps.items():
        for k in m.get("files") or []:
            if k not in files:
                continue
            n = files[k]
            if name not in n["maps"]:
                n["maps"].append(name)
    # 맵이 가리키는 파일이 아직 노드가 아니면 등록(존재하는 파일만)
    for name, m in maps.items():
        for k in m.get("files") or []:
            if k not in files and _mesh_file_exists(k):
                _node(k)
                files[k]["maps"].append(name)

    # 레시피 → 파일·티켓 연결
    for key, r in recipes.items():
        tid = r.get("ticket") or ""
        if tid and tid in tickets:
            if not tickets[tid].get("recipe_id"):
                tickets[tid]["recipe_id"] = key
            r["tickets"] = [tid]
        else:
            r["tickets"] = []
        for k in r.get("files") or []:
            if k not in files:
                _node(k)
            n = files[k]
            if key not in n["recipes"]:
                n["recipes"].append(key)

    # 교훈 → 티켓·파일 연결
    for ls in lessons:
        tid = ls.get("ticket") or ""
        ls["files"] = []
        t = tickets.get(tid)
        if t:
            ls["files"] = [k for k in (t.get("files") or []) if k in files]
        for k in _mesh_files_in_text(ls.get("lesson") or ""):
            if k in files and k not in ls["files"]:
                ls["files"].append(k)
        label = "[%s] %s · %s" % ((ls.get("ts") or "")[:10], tid or ls.get("area") or "-", (ls.get("lesson") or "")[:110])
        ls["label"] = label
        for k in ls["files"]:
            files[k]["lessons"].append(label)

    # 파일 간 영향(동시 등장) 계산
    co = {}

    def _pair(keys):
        keys = [k for k in keys if k in files]
        if len(keys) > 15:
            keys = keys[:15]
        for a in keys:
            s = co.setdefault(a, {})
            for b in keys:
                if a != b:
                    s[b] = s.get(b, 0) + 1
    for tid, t in tickets.items():
        _pair(t.get("files") or [])
    for name, m in maps.items():
        _pair(m.get("files") or [])
    for key, r in recipes.items():
        _pair(r.get("files") or [])
    for k, n in files.items():
        aff = sorted(co.get(k, {}).items(), key=lambda kv: -kv[1])
        n["affected"] = [a for a, _c in aff[:12]]
        n["score"] = (len(n["tickets"]) + 3 * len(n["active_tickets"]) + 2 * len(n["maps"])
                      + 2 * len(n["recipes"]) + 3 * len(n["lessons"]) + len(n["affected"]))
        n["tickets"] = sorted(n["tickets"], key=lambda x: (tickets[x].get("lane") != "완료", x))[:30]
        n["active_tickets"] = n["active_tickets"][:10]
        n["recent_done"] = n["recent_done"][:10]
        n["maps"] = n["maps"][:10]
        n["recipes"] = n["recipes"][:6]
        n["lessons"] = n["lessons"][-5:]

    # 티켓 depends_on/after 해석 + 고아 티켓·누락 후속
    done_ids = {tid for tid, t in tickets.items() if t.get("lane") == "완료"}
    for tid, t in tickets.items():
        t["depends_on_resolved"] = [d for d in (t.get("depends_on") or []) if d in tickets]
    orphan_tickets = []
    for tid, t in tickets.items():
        if t.get("lane") in ("대기", "진행중"):
            linked = bool(t.get("files") or t.get("maps") or t.get("recipe_id"))
            if not linked:
                orphan_tickets.append({"id": tid, "lane": t.get("lane"), "title": t.get("title", "")[:90],
                                       "project": t.get("project", "")})
    orphan_tickets.sort(key=lambda x: x["id"])
    children_of = {}
    for tid, t in tickets.items():
        for d in t.get("depends_on") or []:
            if d != tid:
                children_of.setdefault(d, set()).add(tid)
    missing_followups = []
    for tid, t in tickets.items():
        if t.get("lane") != "완료":
            continue
        ch = t.get("chain") or ""
        if "[후속]" in ch and not children_of.get(tid) and tid not in chain_parents:
            missing_followups.append({"id": tid, "title": t.get("title", "")[:90],
                                      "expected": ch[:120]})

    # 측정 집계(#888 연계): duration_min·used_research_map + recipe_id·llm_calls·tokens_est
    metrics = _mesh_metrics(tickets, files, maps, recipes, lessons)

    # 직렬화
    out_tickets = {}
    for tid, t in sorted(tickets.items()):
        out_tickets[tid] = t
    out_files = {}
    for k in sorted(files, key=lambda x: -files[x]["score"]):
        out_files[k] = files[k]
    stats = {
        "files": len(out_files), "tickets": len(out_tickets), "maps": len(maps),
        "recipes": len(recipes), "lessons": len(lessons),
        "active_tickets": sum(1 for t in tickets.values() if t.get("lane") != "완료"),
        "done_tickets_in_mesh": sum(1 for t in tickets.values() if t.get("lane") == "완료"),
        "orphan_tickets": len(orphan_tickets), "missing_followups": len(missing_followups),
    }
    mesh = {
        "schema": "hermes.knowledge-mesh.v1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "generated_ts": time.time(),
        "stats": stats,
        "scope": {"done_limit": MESH_DONE_LIMIT, "active_lanes": list(MESH_ACTIVE_LANES),
                  "sources": [MAP_DIR, RECIPE_FILE, LESSON_FILE, QROOT]},
        "metrics": metrics,
        "files": out_files,
        "tickets": out_tickets,
        "maps": maps,
        "recipes": recipes,
        "lessons": lessons,
        "orphan_tickets": orphan_tickets[:40],
        "missing_followups": missing_followups[:40],
    }

    if apply:
        os.makedirs(os.path.dirname(MESH_PATH), exist_ok=True)
        tmp = MESH_PATH + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(mesh, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, MESH_PATH)
        with open(MESH_CACHE, "w", encoding="utf-8") as fh:
            json.dump({"updated_at": mesh["generated_at"], "entries": new_cache}, fh, ensure_ascii=False)
        try:
            _mtmp = MESH_MAP_CACHE + ".tmp.%d" % os.getpid()
            with open(_mtmp, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": mesh["generated_at"], "entries": new_map_cache}, fh, ensure_ascii=False)
            os.replace(_mtmp, MESH_MAP_CACHE)
        except OSError:
            pass
        try:
            os.makedirs(MAP_DIR, exist_ok=True)
            tmpm = MESH_MAP_MD + ".tmp.%d" % os.getpid()
            with open(tmpm, "w", encoding="utf-8") as fh:
                fh.write(_mesh_render_md(mesh))
            os.replace(tmpm, MESH_MAP_MD)
        except OSError:
            pass
    return mesh, stats, orphan_tickets, missing_followups


def _mesh_tokens_est(tickets):
    """완료 티켓별 tokens_est·llm_calls를 0원으로 추정(#888 연계).
    token_estimate.estimate(day)의 에이전트별 배분액을, 그날 그 에이전트가 완료한 티켓들의
    소요시간(duration_min) 비중으로 나눈다(소요시간이 없으면 활동량 가중치 3으로 나눔)."""
    day_cache = {}
    try:
        import token_estimate as _te
    except Exception:
        _te = None
    days = sorted({(t.get("completed_at") or "")[:10] for t in tickets.values()
                   if t.get("lane") == "완료" and t.get("duration_min") is not None and t.get("completed_at")})
    for day in days[:5]:
        if _te is None:
            day_cache[day] = None
            continue
        try:
            day_cache[day] = _te.estimate(day)
        except Exception:
            day_cache[day] = None
    groups = {}
    for t in tickets.values():
        if t.get("lane") != "완료":
            continue
        day = (t.get("completed_at") or "")[:10]
        est = day_cache.get(day)
        if not est:
            continue
        who = t.get("worker") or t.get("claim_worker") or ""
        row = None
        for a in est.get("agents") or []:
            if a.get("agent") == who:
                row = a
                break
        if not row or (row.get("weight") or 0) <= 0 or (row.get("tokens") or 0) <= 0:
            continue
        g = groups.setdefault((day, who), {"tokens": row["tokens"], "weight": row["weight"],
                                           "avg": est.get("avg_tokens_per_call") or 0, "tickets": []})
        g["tickets"].append(t)
    for (_day, _who), g in groups.items():
        ts = g["tickets"]
        durs = [t.get("duration_min") for t in ts if isinstance(t.get("duration_min"), (int, float))]
        sum_dur = sum(durs)
        avg = g.get("avg") or 0
        for t in ts:
            d = t.get("duration_min")
            if isinstance(d, (int, float)) and sum_dur > 0:
                per = int(round(g["tokens"] * float(d) / sum_dur))
                t["tokens_est_method"] = "duration_share"
            else:
                per = int(round(g["tokens"] * 3.0 / g["weight"]))
                t["tokens_est_method"] = "activity_weight"
            t["tokens_est"] = per
            t["llm_calls"] = max(1, int(round(per / avg))) if avg and per > 0 else 0
    return day_cache


def _mesh_metrics(tickets, files, maps, recipes, lessons):
    _mesh_tokens_est(tickets)
    done = [t for t in tickets.values() if t.get("lane") == "완료"]
    dur_done = [t for t in done if isinstance(t.get("duration_min"), (int, float))]
    def _mean(vals):
        vals = [v for v in vals if isinstance(v, (int, float))]
        return round(sum(vals) / len(vals), 2) if vals else None
    def _median(vals):
        vals = sorted(v for v in vals if isinstance(v, (int, float)))
        if not vals:
            return None
        n = len(vals)
        return round(vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0, 2)
    base_dur = _mean([t.get("duration_min") for t in dur_done])
    base_dur_med = _median([t.get("duration_min") for t in dur_done])
    base_tok = _mean([t.get("tokens_est") for t in dur_done])
    base_tok_med = _median([t.get("tokens_est") for t in dur_done])

    def _savings(mean_v, base_v):
        if mean_v is None or not base_v:
            return None
        return round((base_v - mean_v) * 100.0 / base_v, 1)

    def _grp(ts):
        return {"n": len(ts), "mean_duration_min": _mean([t.get("duration_min") for t in ts]),
                "median_duration_min": _median([t.get("duration_min") for t in ts]),
                "mean_tokens_est": _mean([t.get("tokens_est") for t in ts]),
                "median_tokens_est": _median([t.get("tokens_est") for t in ts]),
                "tickets": [t.get("id") for t in ts][:12]}

    used_true = [t for t in dur_done if t.get("used_research_map") == "true"]
    used_false = [t for t in dur_done if t.get("used_research_map") == "false"]
    g_true, g_false = _grp(used_true), _grp(used_false)
    g_true["duration_savings_pct"] = _savings(g_true["mean_duration_min"], g_false["mean_duration_min"])
    g_true["token_savings_pct"] = _savings(g_true["mean_tokens_est"], g_false["mean_tokens_est"])

    by_map = {}
    for name, m in maps.items():
        ts = [tickets[tid] for tid in (m.get("tickets") or []) if tid in tickets and tickets[tid].get("lane") == "완료"
              and isinstance(tickets[tid].get("duration_min"), (int, float))]
        if not ts:
            continue
        g = _grp(ts)
        g["duration_savings_pct"] = _savings(g["mean_duration_min"], base_dur)
        g["token_savings_pct"] = _savings(g["mean_tokens_est"], base_tok)
        by_map[name] = g
    by_recipe = {}
    for key, r in recipes.items():
        tids = set(r.get("tickets") or [])
        for tid, t in tickets.items():
            if t.get("recipe_id") == key:
                tids.add(tid)
        ts = [tickets[tid] for tid in tids if tid in tickets and tickets[tid].get("lane") == "완료"
              and isinstance(tickets[tid].get("duration_min"), (int, float))]
        match = "ticket"
        if not ts and r.get("files"):
            rf = set(r.get("files") or [])
            ts = [t for t in dur_done if rf & set(t.get("files") or [])][:30]
            match = "file_overlap_fallback"
        if not ts:
            continue
        g = _grp(ts)
        g["duration_savings_pct"] = _savings(g["mean_duration_min"], base_dur)
        g["token_savings_pct"] = _savings(g["mean_tokens_est"], base_tok)
        g["title"] = r.get("title", "")
        g["match"] = match
        by_recipe[key] = g

    return {
        "note": "0원 집계 · duration_min/used_research_map은 #888이 완료 시 기록 · recipe_id는 성공레시피 연결(ticket 일치 우선, 없으면 파일 겹침 fallback) · tokens_est/llm_calls는 token_estimate.estimate(day) 에이전트 배분액을 그날 완료 티켓의 소요시간 비중으로 나눈 추정",
        "done_tickets": len(done),
        "done_with_duration": len(dur_done),
        "done_with_tokens_est": sum(1 for t in dur_done if t.get("tokens_est") is not None),
        "baseline": {"mean_duration_min": base_dur, "median_duration_min": base_dur_med,
                     "mean_tokens_est": base_tok, "median_tokens_est": base_tok_med, "n": len(dur_done)},
        "used_research_map": {"true": g_true, "false": g_false},
        "by_research_map": by_map,
        "by_recipe": by_recipe,
    }


def _mesh_render_md(mesh):
    st = mesh.get("stats") or {}
    mt = mesh.get("metrics") or {}
    files = mesh.get("files") or {}
    maps = mesh.get("maps") or {}
    recipes = mesh.get("recipes") or {}
    tickets = mesh.get("tickets") or {}
    L = []
    L.append("# 지식 그물망 그래프 맵 (자동 생성 · 0원)")
    L.append("")
    L.append("- 생성: %s · 갱신: zero_routines r26_knowledge_mesh (15분 주기)" % mesh.get("generated_at"))
    L.append("- 노드: 파일 %d · 티켓 %d · 조사지도 %d · 레시피 %d · 교훈 %d" % (
        st.get("files", 0), st.get("tickets", 0), st.get("maps", 0), st.get("recipes", 0), st.get("lessons", 0)))
    L.append("- 고아 티켓 %d · 누락 후속 %d · 활성 티켓 %d · 완료 티켓(수록) %d" % (
        st.get("orphan_tickets", 0), st.get("missing_followups", 0),
        st.get("active_tickets", 0), st.get("done_tickets_in_mesh", 0)))
    L.append("- 옵시디언에서 [[위키링크]]를 따라 파일·티켓·조사지도·레시피·교훈을 오갈 수 있습니다.")
    L.append("")
    L.append("## 10대 분야 연결 지도")
    for label, names in MESH_DOMAINS:
        parts = []
        for nm in names:
            k = _mesh_file_key(nm)
            if k in files:
                parts.append("[[%s]]" % k)
        if parts:
            L.append("- **%s**: %s" % (label, " · ".join(parts)))
    L.append("")
    L.append("## 파일별 그물망 (영향도 상위 60)")
    top = sorted(files.items(), key=lambda kv: -(kv[1].get("score") or 0))[:60]
    for k, n in top:
        L.append("")
        L.append("### [[%s]]" % k)
        L.append("- 영향도 %s · 티켓 %d(활성 %d) · 조사지도 %d · 레시피 %d · 교훈 %d · 영향 파일 %d" % (
            n.get("score"), len(n.get("tickets") or []), len(n.get("active_tickets") or []),
            len(n.get("maps") or []), len(n.get("recipes") or []), len(n.get("lessons") or []),
            len(n.get("affected") or [])))
        if n.get("active_tickets"):
            L.append("- 진행/대기 티켓: " + " · ".join("[[%s]]" % x for x in n["active_tickets"][:8]))
        if n.get("recent_done"):
            L.append("- 최근 완료 티켓: " + " · ".join("[[%s]]" % x for x in n["recent_done"][:6]))
        if n.get("maps"):
            L.append("- 조사지도: " + " · ".join("[[%s]]" % _mesh_wiki(x) for x in n["maps"][:6]))
        if n.get("recipes"):
            L.append("- 레시피: " + " · ".join("[[%s]]" % x for x in n["recipes"][:4]))
        if n.get("lessons"):
            L.append("- 최근 교훈: " + " / ".join(str(x).replace("\n", " ") for x in n["lessons"][-2:]))
        if n.get("affected"):
            L.append("- 영향 파일: " + " · ".join("[[%s]]" % x for x in n["affected"][:8]))
    L.append("")
    L.append("## 조사지도 목차 (%d개)" % len(maps))
    for name in sorted(maps):
        m = maps[name]
        L.append("- [[%s]] — %s (파일 %d · 티켓 %d)" % (_mesh_wiki(name), m.get("title", "")[:60],
                                                        len(m.get("files") or []), len(m.get("tickets") or [])))
    L.append("")
    L.append("## 최근 레시피 (%d건 중 30건)" % len(recipes))
    recs = sorted(recipes.values(), key=lambda r: r.get("added", ""), reverse=True)[:30]
    for r in recs:
        L.append("- [[%s]] — %s · 티켓 [[%s]] · 파일 %s" % (
            r.get("key"), (r.get("title") or "")[:70], r.get("ticket") or "-",
            ", ".join("[[%s]]" % x for x in (r.get("files") or [])[:4]) or "-"))
    L.append("")
    L.append("## 최근 교훈 (%d건 중 20건)" % len(mesh.get("lessons") or []))
    for ls in (mesh.get("lessons") or [])[-20:]:
        L.append("- %s" % (ls.get("label") or "").replace("\n", " "))
    L.append("")
    L.append("## 측정 (속도·토큰 절감 · 0원)")
    bl = mt.get("baseline") or {}
    L.append("- 기준선(완료 %d건 중 duration 기록 %d건): 평균 %.1f분 · 평균 tokens_est %s" % (
        mt.get("done_tickets", 0), mt.get("done_with_duration", 0),
        bl.get("mean_duration_min") or 0, bl.get("mean_tokens_est")))
    ur = (mt.get("used_research_map") or {})
    for flag in ("true", "false"):
        g = ur.get(flag) or {}
        if g.get("n"):
            L.append("- 조사지도 참조 %s: %d건 · 평균 %s분 · tokens_est %s" % (
                flag, g.get("n"), g.get("mean_duration_min"), g.get("mean_tokens_est")))
    if (ur.get("true") or {}).get("duration_savings_pct") is not None:
        L.append("- 조사지도 참조 절감율: 소요시간 %s%% · 토큰 %s%%" % (
            ur["true"].get("duration_savings_pct"), ur["true"].get("token_savings_pct")))
    bm = mt.get("by_research_map") or {}
    if bm:
        L.append("")
        L.append("### 조사지도별 (티켓이 연결된 완료 티켓 기준)")
        for name, g in sorted(bm.items(), key=lambda kv: -kv[1].get("n", 0))[:15]:
            L.append("- [[%s]]: %d건 · 평균 %s분(절감 %s%%) · tokens_est %s(절감 %s%%)" % (
                _mesh_wiki(name), g.get("n"), g.get("mean_duration_min"), g.get("duration_savings_pct"),
                g.get("mean_tokens_est"), g.get("token_savings_pct")))
    br = mt.get("by_recipe") or {}
    if br:
        L.append("")
        L.append("### 레시피별")
        for key, g in sorted(br.items(), key=lambda kv: -kv[1].get("n", 0))[:10]:
            L.append("- [[%s]] %s: %d건 · 평균 %s분(절감 %s%%) · tokens_est %s(절감 %s%%)" % (
                key, (g.get("title") or "")[:50], g.get("n"), g.get("mean_duration_min"),
                g.get("duration_savings_pct"), g.get("mean_tokens_est"), g.get("token_savings_pct")))
    L.append("")
    L.append("## 고아 티켓 (파일·조사지도·레시피 연결 없음) — %d건" % st.get("orphan_tickets", 0))
    for o in (mesh.get("orphan_tickets") or [])[:20]:
        L.append("- [[%s]] (%s) %s" % (o.get("id"), o.get("lane"), o.get("title")))
    L.append("")
    L.append("## 누락 후속 (완료 티켓에 [후속] 연쇄가 있는데 후속 티켓 없음) — %d건" % st.get("missing_followups", 0))
    for o in (mesh.get("missing_followups") or [])[:20]:
        L.append("- [[%s]] %s" % (o.get("id"), o.get("title")))
    L.append("")
    return "\n".join(L) + "\n"


def mesh_query(target, as_json=False):
    """지식 그물망에서 파일 하나를 조회한다. (노드, 출력문) 반환."""
    try:
        with open(MESH_PATH, "r", encoding="utf-8") as fh:
            mesh = json.load(fh)
    except Exception as e:
        return None, "지식 그물망 파일 없음(%s): %s" % (MESH_PATH, str(e)[:120])
    files = mesh.get("files") or {}
    t = str(target or "").strip()
    key = None
    if t in files:
        key = t
    else:
        base = os.path.basename(t)
        cands = [k for k in files if k == base or k.split("/")[-1] == base]
        if not cands and base:
            cands = [k for k in files if base in k]
        if cands:
            cands.sort(key=lambda k: -(files[k].get("score") or 0))
            key = cands[0]
    if key is None:
        return None, "지식 그물망에 '%s' 파일 없음 (예: queue_board.py, server.py, zero_routines.py)" % t
    n = files[key]
    if as_json:
        return n, json.dumps({"file": key, "node": n, "generated_at": mesh.get("generated_at")},
                             ensure_ascii=False, indent=1)
    lines = []
    lines.append("지식 그물망 조회: [[%s]]" % key)
    lines.append("  - 경로: %s" % (n.get("path") or "(파일 경로 미확인)"))
    lines.append("  - 영향도: 점수 %s · 티켓 %d건(활성 %d) · 조사지도 %d · 레시피 %d · 교훈 %d · 영향 파일 %d" % (
        n.get("score"), len(n.get("tickets") or []), len(n.get("active_tickets") or []),
        len(n.get("maps") or []), len(n.get("recipes") or []), len(n.get("lessons") or []),
        len(n.get("affected") or [])))
    lines.append("  - 연결 티켓(활성): %s" % (", ".join(n.get("active_tickets") or []) or "없음"))
    lines.append("  - 연결 티켓(최근 완료): %s" % (", ".join(n.get("recent_done") or []) or "없음"))
    lines.append("  - 조사지도: %s" % (", ".join("[[%s]]" % _mesh_wiki(x) for x in (n.get("maps") or [])[:8]) or "없음"))
    lines.append("  - 레시피: %s" % (", ".join("[[%s]]" % x for x in (n.get("recipes") or [])[:6]) or "없음"))
    lines.append("  - 최근 교훈: %s" % (" / ".join(str(x) for x in (n.get("lessons") or [])[-3:]) or "없음"))
    lines.append("  - 영향 파일: %s" % (", ".join("[[%s]]" % x for x in (n.get("affected") or [])[:10]) or "없음"))
    lines.append("  - 옵시디언: [[%s]]" % key)
    return n, "\n".join(lines)


def _heavy_skip_mesh():
    """주기 캐시로 건너뛸 때, 지난 실제 빌드(dependency_mesh.json)의 통계를 그대로 보고한다."""
    try:
        d = json.load(open(MESH_PATH, encoding="utf-8"))
        st = d.get("stats") or {}
        summary = ("파일 %d · 티켓 %d · 지도 %d · 레시피 %d · 교훈 %d · 고아 %d · 누락후속 %d"
                   % (st.get("files", 0), st.get("tickets", 0), st.get("maps", 0), st.get("recipes", 0),
                      st.get("lessons", 0), st.get("orphan_tickets", 0), st.get("missing_followups", 0)))
        summary += " — 주기 캐시(마지막 실제 빌드 %s)" % str(d.get("generated_at") or "")[:16]
    except Exception:
        summary = "지식 그물망 — 주기 캐시(지난 빌드 통계 없음, 다음 회차에 실행)"
    return {"name": "r26_knowledge_mesh", "field": "문서·색인", "ok": True,
            "summary": summary[:170], "detail": []}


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

# 261220-904: 15분마다 돌 필요가 없는 무거운 루틴은 주기(기본 60분)로만 실제 실행한다.
# 기능은 그대로 두고 실행 빈도만 줄인다(티켓 §4 경계: 삭제 금지).
_HEAVY_EVERY = int(os.environ.get("ZERO_HEAVY_EVERY_SEC", "3600"))
_HEAVY_STATE = "/home/fred9303/.hermes/state/zero_heavy_last.json"


def _heavy_due(name):
    """마지막 실제 실행이 _HEAVY_EVERY 안이면 False(이번 회차는 건너뛴다)."""
    try:
        d = json.load(open(_HEAVY_STATE, encoding="utf-8"))
    except Exception:
        d = {}
    last = float(d.get(name) or 0)
    return (time.time() - last) >= _HEAVY_EVERY


def _heavy_mark(name):
    try:
        d = {}
        try:
            d = json.load(open(_HEAVY_STATE, encoding="utf-8"))
        except Exception:
            pass
        d[name] = time.time()
        os.makedirs(os.path.dirname(_HEAVY_STATE), exist_ok=True)
        tmp = _HEAVY_STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(tmp, _HEAVY_STATE)
    except OSError:
        pass


def _heavy_skip(name, field, note):
    return {"name": name, "field": field, "ok": True,
            "summary": "%s — 주기 캐시(최근 실행 %d분 안, 다음 회차에 실행)" % (note, _HEAVY_EVERY // 60),
            "detail": []}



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
            # 261220-1095: 설계팩(*_설계팩.json)은 r18_gemini_pack_ingest 가 적재하므로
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
            except Exception:
                pass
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


def r18_gemini_pack_ingest(apply=False):
    """261220-930 (keyring_5): 공유/총괄_함/*_설계팩.json 을 0원으로 검문·중복제거 후
    대기/·제안함/ 에 적재한다. 1시간 주기로만 실제 실행(무거운 루틴)."""
    name = "r18_gemini_pack_ingest"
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


def r29_patch_verify_audit(apply=False):
    import patch_verify_gate as _pvg
    return _pvg.audit_recent_done(apply=apply, hours=24)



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
    except Exception:
        pass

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


# 261220-1168 (keyring_4): (A) BOOT 한 장 + 최근 교훈 5줄 세션 첫 턴 주입 블록
#                          (B) 14일 미참조 스크립트 '후보' 목록(삭제·이동 금지)
BOOT_MD = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/BOOT.md"
BOOT_INJECT_STATE = "/home/fred9303/.hermes/state/boot_lesson_inject.json"
BOOT_INJECT_MD = "/home/fred9303/.hermes/state/boot_lesson_inject.md"
DEAD_SCAN_STATE = "/home/fred9303/.hermes/state/dead_script_candidates.json"
DEAD_DAYS = 14
BOOT_LINE_MAX = 200
# 손대면 안 되는 코어·러너(참조 0이어도 후보로 올리지 않는다)
DEAD_PROTECT = {
    "queue_board.py", "zero_routines.py", "lesson_store.py", "team_bus.py",
    "queue_can_claim.py", "queue_auto_triage.py", "run_standard.py",
    "modular_zero_auto.py", "core_lock.py", "session_lib.sh",
}


def _boot_headlines(limit=200):  # 갈래A: 18줄 절단으로 BOOT 뒷부분(구조축·공용스킬·강제규칙)이 주입에서 빠지던 누수
    """BOOT.md 정본에서 제목·소제목·규칙 줄만 뽑는다(읽기 전용, 0원).

    규칙 줄은 `**` 강조가 없는 항목도 버리지 않는다 — 5계명 1~4번이 그렇다.
    긴 줄은 BOOT_LINE_MAX 자로 자른다(주입 블록이 부풀지 않게).
    """
    try:
        text = pathlib.Path(BOOT_MD).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], 0
    picks = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        is_head = s.startswith("#")
        is_rule = s.startswith("- ") or (len(s) > 2 and s[0].isdigit() and s[1] in ".)")
        if not (is_head or is_rule):
            continue
        picks.append(s if len(s) <= BOOT_LINE_MAX else s[:BOOT_LINE_MAX].rstrip() + "…")
        if len(picks) >= limit:
            break
    return picks, len(text.splitlines())


def _recent_lessons(limit=5):
    """lesson_store 정예 교훈에서 '읽히는' 최근 5줄을 고른다.

    티켓 파일명(.md)만 있는 줄·너무 짧은 조각은 교훈이 아니라서 건너뛴다.
    최근 생성 순 → 적중수 순. 5줄이 안 차면 적중수 순으로 채운다.
    """
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import lesson_store as _ls  # noqa: PLC0415
        rows = _ls.load()
    except Exception:
        return []

    def _usable(r):
        one = str(r.get("one_line") or "").strip()
        if len(one) < 20 or one.endswith(".md"):
            return ""
        cause = str(r.get("cause") or "").strip()
        if cause and cause not in one:
            one = one + " (원인: " + cause[:60] + ")"
        return one[:240]

    pool = [r for r in rows if _usable(r)]
    try:
        pool.sort(key=lambda r: (str(r.get("created") or ""), int(r.get("hits") or 0)),
                  reverse=True)
    except Exception:
        pass
    out = []
    for r in pool:
        one = _usable(r)
        if one and one not in out:
            out.append(one)
        if len(out) >= limit:
            break
    return out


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


def _dead_scan_refs():
    """scripts/*.py 파일명이 다른 코드·systemd·crontab 에서 몇 번 불리는지 한 번에 센다.

    반환: (files, blobs, env)
      blobs = [(파일 경로, 그 파일 본문)] — 자기 자신 참조를 빼려고 본문을 파일별로 들고 있는다.
    """
    root = pathlib.Path(SCRIPTS)
    files = []
    blobs = []
    # .py 뿐 아니라 같은 폴더의 .sh·.json 도 참조 출처다 — nas_backup_3day.sh 처럼
    # 셸에서 부르는 스크립트를 놓치면 살아있는 파일을 '미참조'로 잘못 올린다.
    scan_globs = ("*.py", "*.sh", "*.json", "*.yaml", "*.yml")
    scanned = set()
    for pat in scan_globs:
        for p in sorted(root.glob(pat)):
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_size > 2_000_000 or p in scanned:
                continue
            scanned.add(p)
            if p.suffix == ".py":
                files.append((p, st))
            try:
                blobs.append((p, p.read_text(encoding="utf-8", errors="ignore")))
            except OSError:
                blobs.append((p, ""))
    env = []
    for unit_root in ("/home/fred9303/.hermes/systemd", "/home/fred9303/.config/systemd/user"):
        for q in pathlib.Path(unit_root).rglob("*"):
            if q.is_file() and q.suffix in (".service", ".timer", ".path", ".sh"):
                try:
                    env.append(q.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
    try:
        rc, out = _run(["crontab", "-l"], timeout=10)
        if rc == 0:
            env.append(out)
    except Exception:
        pass
    return files, blobs, "\n".join(env)


def r33_dead_script_candidates(apply=False):
    """261220-1168 조각3-B: 14일 미참조 스크립트 '후보'만 뽑는다(삭제·이동 금지).

    미참조 판정 = ① mtime 이 14일보다 오래됨 ② 다른 .py·systemd 유닛·crontab 어디에도
    이름이 안 나옴 ③ 코어 보호 목록에 없음. 실제 아카이브 이동은 별도 승인 몫이다.
    참조는 낱말 경계로 센다 — `from scripts.x import`, `"x.py"`, `x(`, `x"` 를 모두 잡고,
    유닛 이름의 하이픈 표기(hermes-news-intelligence)도 같이 본다.
    """
    name = "r33_dead_script_candidates"
    if not _heavy_due(name):
        return _heavy_skip(name, "문서·색인", "14일 미참조 후보 스캔")
    try:
        files, blobs, env = _dead_scan_refs()
    except Exception as e:
        return {"name": name, "field": "문서·색인", "ok": False,
                "summary": "스캔 실패: %s" % str(e)[:100], "detail": []}
    now = time.time()
    cands = []
    for p, st in files:
        if p.name in DEAD_PROTECT:
            continue
        age_days = (now - st.st_mtime) / 86400.0
        if age_days < DEAD_DAYS:
            continue
        stem = p.stem
        pat = re.compile(r"(?<![\w])" + re.escape(stem) + r"(?![\w])")
        hyp = re.compile(r"(?<![\w])" + re.escape(stem.replace("_", "-")) + r"(?![\w])")
        refs = 0
        for _other, text in blobs:
            if not text:
                continue
            refs += len(pat.findall(text)) + len(hyp.findall(text))
        # 자기 자신 본문에서 센 몫은 참조가 아니다(정의·docstring).
        refs -= len(pat.findall(p.read_text(encoding="utf-8", errors="ignore"))) if p.exists() else 0
        refs += len(pat.findall(env)) + len(hyp.findall(env))
        if refs > 0:
            continue
        cands.append({"script": p.name, "age_days": round(age_days, 1),
                      "size": st.st_size,
                      "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")})
    cands.sort(key=lambda x: (-x["age_days"], x["script"]))
    try:
        os.makedirs(os.path.dirname(DEAD_SCAN_STATE), exist_ok=True)
        tmp = DEAD_SCAN_STATE + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"ts": datetime.now().isoformat(timespec="seconds"),
                       "scanned": len(files), "days": DEAD_DAYS,
                       "count": len(cands), "candidates": cands}, fh,
                      ensure_ascii=False, indent=1)
        os.replace(tmp, DEAD_SCAN_STATE)
    except OSError:
        pass
    _heavy_mark(name)
    return {"name": name, "field": "문서·색인", "ok": True,
            "summary": "스크립트 %d개 중 %d일 미참조 후보 %d건 — 목록만(이동·삭제는 별도 승인)"
                       % (len(files), DEAD_DAYS, len(cands)),
            "detail": ["%s (%s일)" % (c["script"], c["age_days"]) for c in cands[:5]]}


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


ROUTINES = [r01_stalled_workers, r02_hold_unblock, r03_app_health, r04_music_unplayable,
            r05_archive_candidates, r06_meili_sync, r07_rogue_process, r08_shm_and_lock,
            r09_life_expiry, r10_line2_sync, r11_study_today10, r20_field_quiz, r12_dia_db_build,
            r13_nas_dedupe, r14_study_data_divergence, r15_invest_entry_points, r16_daily_cleanup, r28_research_map_index, r17_silent_failure_watch, r18_db_backup_integrity, r19_zombie_chrome_cleanup, r21_wait_ready_normalizer, r22_hold_due_reclaimer, r23_proposal_dedup_closer, r24_app_health_zero_check, r25_idle_p0_pump, r26_knowledge_mesh, r27_music_qa, r18_gemini_pack_ingest, r29_patch_verify_audit, r17_hq_inbox_watch, r30_compound_pattern_and_light_route, r31_self_heal_error_watch,
            r32_boot_lesson_inject, r33_dead_script_candidates, r34_invest_core3]






# ==== 261221-LIFE21 생명주기 D-day · 1분 결재판 · 백업 복원 리허설 (0토큰 · 드라이런 기본) ====

def _l21_flag(name, default="1"):
    return os.getenv(name, default) != "0"

L21_RCLONE_EXPIRE = "2027-04-01"


def check_perm_drift(secret_paths=None, core_paths=None):
    """민감파일 600·보호코어 444 권한 드리프트만 본다(값 출력 없음)."""
    if not _l21_flag("PERM_DRIFT_CHK"):
        return []
    alerts = []
    for p in (secret_paths or []):
        try:
            m = os.stat(p).st_mode & 0o777
            if m != 0o600:
                alerts.append("SECRET_PERM %o %s" % (m, os.path.basename(p)))
        except OSError:
            pass
    for p in (core_paths or []):
        try:
            m = os.stat(p).st_mode & 0o777
            if m != 0o444:
                alerts.append("CORE_PERM %o %s" % (m, os.path.basename(p)))
        except OSError:
            pass
    return alerts


def check_reboot_required(path="/var/run/reboot-required"):
    if not _l21_flag("REBOOT_CHK"):
        return False
    return os.path.exists(path)


def check_rclone_health(today=None):
    if not _l21_flag("GAP_RCLONE"):
        return None
    d0 = today or date.today()
    y, m, d = [int(x) for x in L21_RCLONE_EXPIRE.split("-")]
    return (date(y, m, d) - d0).days


def check_api_expiry_and_budget(meta_path=None):
    """api_budget_meta.json: {items:[{name, expires}]} 만 읽는다(비밀값 없음). D-7 이하 경보."""
    if not _l21_flag("API_GUARD_ALERT"):
        return []
    meta_path = meta_path or "/home/fred9303/.hermes/state/api_budget_meta.json"
    alerts = []
    try:
        d = json.load(open(meta_path, encoding="utf-8"))
    except Exception:
        return alerts
    rows = d.get("items", d) if isinstance(d, dict) else d
    if isinstance(rows, dict):
        rows = [dict(v, name=k) for k, v in rows.items() if isinstance(v, dict)]
    for r in (rows if isinstance(rows, list) else []):
        if not isinstance(r, dict):
            continue
        try:
            dd = datetime.strptime(str(r.get("expires") or "")[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        left = (dd - date.today()).days
        if left <= 7:
            alerts.append("API_EXPIRY %s D-%d" % (r.get("name", "?"), left))
    return alerts


def trim_runtime_bloat(wal_path=None, max_mb=100):
    """queue.db-wal 이 max_mb 를 넘으면 WAL checkpoint(TRUNCATE). 조치 문자열 목록 반환."""
    if not _l21_flag("GAP_BLOAT"):
        return []
    wal_path = wal_path or os.path.join(QROOT, "queue.db-wal")
    out = []
    try:
        if os.path.exists(wal_path) and os.path.getsize(wal_path) > max_mb * 1024 * 1024:
            dbp = wal_path[:-4] if wal_path.endswith("-wal") else wal_path
            import sqlite3 as _sq
            con = _sq.connect(dbp, timeout=2)
            try:
                con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                con.close()
            out.append("WAL_CHECKPOINT %s %.1fMB" % (os.path.basename(dbp), os.path.getsize(wal_path) / 1048576.0))
    except Exception as e:
        out.append("WAL_ERR %s" % str(e)[:60])
    return out


def check_core_lock_ttl(lock_dir=None, ttl_sec=1800):
    """core_lock 30분 초과 방치 락 경보(읽기만)."""
    if not _l21_flag("LOCK_TTL_CHK"):
        return []
    lock_dir = lock_dir or "/home/fred9303/.hermes/locks"
    alerts = []
    now = time.time()
    try:
        for f in os.listdir(lock_dir):
            if "core" not in f.lower() or not f.endswith(".lock"):
                continue
            p = os.path.join(lock_dir, f)
            try:
                age = now - os.path.getmtime(p)
            except OSError:
                continue
            if age > ttl_sec:
                alerts.append("LOCK_STALE %s %dm" % (f, int(age // 60)))
    except OSError:
        pass
    return alerts


def render_one_min_board(date_str, approvals, visuals, blockers):
    """하루 1회 3줄 결재판(고정 3칸, 각 최대 3건)."""
    if not _l21_flag("DAILY_BOARD_1MIN"):
        return ""

    def fmt(items):
        trimmed = [str(s).strip()[:60] for s in (items or []) if str(s).strip()][:3]
        return " · ".join("[%d] %s" % (i + 1, v) for i, v in enumerate(trimmed)) if trimmed else "없음"

    return "\n".join([
        "[1분 결재판 | %s] (집계: 0토큰)" % date_str,
        "① 승인할 것(%d): %s" % (min(3, len(approvals or [])), fmt(approvals)),
        "② 폰 눈확인(%d): %s" % (min(3, len(visuals or [])), fmt(visuals)),
        "③ 막힌 것/시한폭탄(%d): %s" % (min(3, len(blockers or [])), fmt(blockers)),
        "→ 답장: 1 승인 / 2 보류 / 3 패스",
    ])


FORBIDDEN_PARTS = {".env", "rclone.conf", "id_rsa", "id_ed25519", "secrets", "credentials"}


def run_backup_rehearsal(local_db, src_dir, mirror_dir, git_tree_dir=None):
    """TemporaryDirectory 격리 복원 리허설: 원본은 읽기만. 합격 기준 위반만 반환."""
    if not _l21_flag("REHEARSAL_CHECK"):
        return {"status": "OFF"}
    import shutil as _sh, sqlite3 as _sq, tempfile as _tf
    issues = []
    with _tf.TemporaryDirectory(prefix="rehearsal_") as tmp:
        dst_db = os.path.join(tmp, "queue.db")
        try:
            _sh.copy2(local_db, dst_db)
            con = _sq.connect("file:%s?mode=ro" % dst_db, uri=True, timeout=5)
            try:
                chk = con.execute("PRAGMA integrity_check;").fetchone()[0]
            finally:
                con.close()
            if chk != "ok":
                issues.append("DB_CORRUPT:%s" % str(chk)[:60])
        except Exception as e:
            issues.append("DB_ERR:%s" % str(e)[:60])

        def _count(d):
            if not d or not os.path.isdir(d):
                return -1
            n = 0
            for dp, _, fn in os.walk(d):
                for f in fn:
                    if not f.endswith(("-wal", "-shm")) and not f.startswith("."):
                        n += 1
            return n

        cs, cm = _count(src_dir), _count(mirror_dir)
        if cs >= 0 and cm >= 0 and cs != cm:
            issues.append("COUNT_MISMATCH src=%d mirror=%d" % (cs, cm))
        for base in (git_tree_dir,):
            if base and os.path.isdir(base):
                for dp, _, fn in os.walk(base):
                    for f in fn:
                        if f in FORBIDDEN_PARTS or f.startswith(".env") or f.endswith(".pem"):
                            issues.append("FORBIDDEN_FILE %s" % os.path.relpath(os.path.join(dp, f), base))
                break
    return {"status": "FAIL" if issues else "OK", "issues": issues[:20]}


def r34_lifecycle_dday(apply=False):
    """261221-LIFE21: 시한폭탄 6종 D-day 감지(값 출력 없음, 읽기만)."""
    name = "r34_lifecycle_dday"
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
        except OSError:
            pass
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


def r36_backup_rehearsal(apply=False):
    """261221-LIFE21: 월 1회(1일 또는 --rehearsal-now) 격리 복원 리허설."""
    name = "r36_backup_rehearsal"
    if not _l21_flag("REHEARSAL_CHECK"):
        return {"name": name, "field": "서버·NAS", "ok": True, "summary": "OFF", "detail": []}
    force = "--rehearsal-now" in sys.argv
    if not force and date.today().day != 1:
        return {"name": name, "field": "서버·NAS", "ok": True, "summary": "월간 대기(1일 실행)", "detail": []}
    try:
        dbp = os.path.join(QROOT, "queue.db")
        res = run_backup_rehearsal(dbp, QROOT, "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
        return {"name": name, "field": "서버·NAS", "ok": res.get("status") != "FAIL",
                "summary": "복원 리허설 %s%s" % (res.get("status"),
                    (" — " + "; ".join(res.get("issues", [])[:3])) if res.get("issues") else ""), "detail": res.get("issues", [])}
    except Exception as e:
        return {"name": name, "field": "서버·NAS", "ok": False, "summary": "ERR %s" % str(e)[:100], "detail": []}



def r37_skill_doc_size(apply=False):
    """261221-SKL1: 공용스킬 정본 5KB 상한 가드. >5000 WARN, >6000 BLOCK."""
    name = "r37_skill_doc_size"
    base = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    targets = [(base / "00_공용스킬_통합.md", 5000, 6000),
               (base / "스킬/00_공용스킬_묶음.md", 1000, 2000),
               (base / "스킬/team-coordination/SKILL.md", 1000, 2000),
               (base / "스킬/README.md", 1000, 2000)]
    detail, ok = [], True
    for f, warn, block in targets:
        try:
            n = f.stat().st_size
        except OSError:
            detail.append(f"MISSING {f.name}"); ok = False; continue
        if n > block:
            detail.append(f"BLOCK_SKILL_DOC_BLOAT {f.name} {n}B>{block}B 상세는 전문 파일로 분리하라")
            ok = False
        elif n > warn:
            detail.append(f"WARN_SKILL_DOC_SIZE {f.name} {n}B>{warn}B")
        else:
            detail.append(f"OK {f.name} {n}B")
    return {"name": name, "field": "문서·색인", "ok": ok,
            "summary": "; ".join(detail)[:200], "detail": detail}


# ==== 261220-INV2 투자 READ_ONLY 30초 결정카드·4관점·Decimal 3지표 (0토큰) ====
# 4중 잠금: (1) 실행 키·함수 없음 (2) 조회 전용 배너 고정 (3) 낡은 자료는 숫자 대신 경보
# (4) 소수 계산은 Decimal 고정. 끄기: INVEST_BRIEF3_V1=0
INV2_BANNER = "조회 전용 · 투자 판단 참고용"
INV2_BOARD = "/home/fred9303/.hermes/state/invest_brief3.json"

def _inv2_dec(v):
    """숫자만 Decimal로. 참값·글자·무한값·0 이하 가격은 미확인(None)."""
    from decimal import Decimal, InvalidOperation
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str):
        v = v.strip().replace(",", "")
        if not v or v.lower() in ("nan", "inf", "-inf", "infinity"):
            return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() and d > 0 else None

def _inv2_q(d, places="0.01"):
    from decimal import Decimal
    return str(d.quantize(Decimal(places))) if d is not None else None

def inv2_metrics(prices):
    """가격열 -> 누적수익률%·최대낙폭%·샤프 근사치 (전부 Decimal, 자료 부족이면 None)."""
    from decimal import Decimal
    vals = [d for d in (_inv2_dec(p) for p in (prices or [])) if d is not None]
    if len(vals) < 2:
        return None
    cum = (vals[-1] / vals[0] - 1) * 100
    peak, mdd = vals[0], Decimal(0)
    for v in vals:
        peak = max(peak, v)
        mdd = min(mdd, (v / peak - 1) * 100)
    rets = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
    sharpe = None
    if len(rets) >= 2:
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        if var > 0:
            sharpe = mean / var.sqrt() * Decimal(252).sqrt()
    return {"cum_return_pct": _inv2_q(cum), "mdd_pct": _inv2_q(mdd),
            "sharpe_approx": _inv2_q(sharpe, "0.0001"), "points": len(vals),
            "source": "price_series"}

def _inv2_backtest_metrics(row):
    b = row.get("backtest_1y") if isinstance(row, dict) else None
    if not isinstance(b, dict):
        return None
    cagr, mdd, sharpe = _inv2_dec(b.get("cagr_pct")), None, None
    from decimal import Decimal, InvalidOperation
    try:
        mdd = Decimal(str(b.get("mdd_pct")))
        mdd = mdd if mdd.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        mdd = None
    try:
        sharpe = Decimal(str(b.get("sharpe")))
        sharpe = sharpe if sharpe.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        sharpe = None
    if cagr is None and mdd is None and sharpe is None:
        return None
    return {"cum_return_pct": _inv2_q(cagr), "mdd_pct": _inv2_q(mdd),
            "sharpe_approx": _inv2_q(sharpe, "0.0001"), "points": None,
            "source": "backtest_1y_cagr"}

def inv2_decision_card(row, source_ts, now=None):
    """30초 결정카드 1장. 낡았거나 시각을 모르면 숫자 대신 경보를 먼저 낸다."""
    row = row if isinstance(row, dict) else {}
    now = now or datetime.now()
    age = None
    try:
        dt = datetime.strptime(str(source_ts or "")[:19], "%Y-%m-%d %H:%M:%S")
        age = int((now - dt).total_seconds())
    except Exception:
        age = None
    stale = age is None or age > ENTRY_MAX_STALE
    name = str(row.get("name") or row.get("sym") or "미확인")
    views = {
        "기업": {"근거": name, "반대": "실적·공시 미확인"},
        "거시": {"근거": str(row.get("market_state") or "미확인"), "반대": "거시 지표 미확인"},
        "퀀트": {"근거": "신호 %s" % (", ".join(str(s) for s in (row.get("signals") or [])) or "없음"),
                 "반대": "과거 신호가 미래를 보장하지 않음"},
        "리스크": {"근거": "손절 기준 %s" % (row.get("stop_loss") if row.get("stop_loss") is not None else "미확인"),
                   "반대": "낙폭 확대 가능"},
    }
    card = {"name": name, "sym": str(row.get("sym") or ""), "banner": INV2_BANNER,
            "source_ts": source_ts, "source_age_sec": age, "stale": stale,
            "views": views, "metrics": None, "warning": None}
    if stale:
        card["warning"] = "시세 자료가 낡았거나 시각 미확인 — 숫자 대신 경보 우선"
        return card
    card["metrics"] = inv2_metrics(row.get("prices") or row.get("history")) or _inv2_backtest_metrics(row)
    if card["metrics"] is None:
        card["warning"] = "3지표 자료 미확인"
    return card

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


# ==== 261220-GDRIVE1 rclone(jiwoo:) 0토큰 자동화 흡수 ====
# 새 스크립트·데몬 0개. zero-routines 타이머(15분)에 r39로 탄다.
# 화이트리스트 폴더 밖 접근 금지, delete 금지(copy/copyto만), GDRIVE_SYNC=0 즉시 OFF.
# 현행 흡수분: 제미나이 수거는 gemini_box_sync.sh, 주간 오프사이트는 offsite_backup.sh.
GDRIVE_WHITELIST = ('제미나이_함', '지우님_투입함', '공부앱_배포함', 'N100_백업', 'N100_리포트')
GDRIVE_RCLONE = '/home/fred9303/.local/bin/rclone'
GDRIVE_STATE = '/home/fred9303/.hermes/state/gdrive_sync.json'
GDRIVE_RECEIPT = '/home/fred9303/.hermes/state/gdrive_sync_receipt.json'

def _gdrive_remote(path):
    p = str(path or '').strip().strip('/')
    if not p or '..' in p.split('/'):
        return None
    if p.split('/')[0] not in GDRIVE_WHITELIST:
        return None
    return 'jiwoo:' + p

def _gdrive_cmd(args, timeout=120):
    if not args or args[0] in ('delete', 'sync', 'purge', 'move', 'moveto', 'rmdir'):
        return -2, 'blocked_cmd'
    for a in args[1:]:
        if isinstance(a, str) and a.startswith('jiwoo:'):
            if _gdrive_remote(a[len('jiwoo:'):]) is None:
                return -2, 'blocked_whitelist'
    return _run([GDRIVE_RCLONE] + list(args), timeout=timeout)

def _gdrive_state_load():
    try:
        return json.loads(open(GDRIVE_STATE, encoding='utf-8').read())
    except Exception:
        return {}

def _gdrive_state_save(d):
    try:
        os.makedirs(os.path.dirname(GDRIVE_STATE), exist_ok=True)
        json.dump(d, open(GDRIVE_STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except OSError:
        pass

def _gdrive_due(state, key, hours, now=None):
    now = now or time.time()
    return now - float(state.get(key) or 0) >= hours * 3600

def _gdrive_advisory_md():
    def _count(sub):
        try:
            return len([f for f in os.listdir(os.path.join(QROOT, sub)) if f.endswith('.md')])
        except OSError:
            return -1
    try:
        load1 = os.getloadavg()[0]
    except OSError:
        load1 = -1
    return '\n'.join(['# N100 양방향 자문요청 (자동 집계)',
        '- 생성: ' + datetime.now().isoformat(timespec='seconds'),
        '- 부하 load1: %.2f' % load1,
        '- 대기 %d건 · 보류 %d건' % (_count('대기'), _count('보류')),
        '- 요청: 보류 적체와 반복 실패를 줄일 구조 개선 자문', ''])


# ==== 261221-GDRIVE-AUTO2 REPLY_ASK 자동 적재·티켓화·승인선 필터 ====
GDRIVE_DESIGN_DIR = '/home/fred9303/.hermes/shared/gemini_designs'
GDRIVE_PENDING = '/home/fred9303/.hermes/state/pending_approvals.json'
GDRIVE_APPROVAL_KEYWORDS = ('systemctl --user restart', 'disable --now', 'OnCalendar',
    '타이머', '삭제', '서비스 정지')

def _gdrive_replyask_specs(text):
    """REPLY_ASK 본문에서 티켓 스펙(id+제목)을 0토큰 파싱. 표 행·제목 줄만 본다."""
    specs, seen = [], set()
    for line in str(text or '').splitlines():
        s = line.strip()
        if not (s.startswith('|') or s.startswith('#') or s.startswith('- ')):
            continue
        m = re.search(r'\b(26\d{4}-[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*)\b', s)
        if not m or m.group(1) in seen:
            continue
        cells = [c.strip(' `*') for c in s.strip('|').split('|')] if s.startswith('|') else [s.lstrip('#- ').strip()]
        title = max(cells, key=len) if cells else m.group(1)
        title = re.sub(r'\s+', ' ', title)[:120]
        if len(title) < 8:
            title = m.group(1) + ' (REPLY_ASK 자동 티켓)'
        seen.add(m.group(1))
        specs.append({'id': m.group(1), 'title': title, 'line': s[:300]})
    return specs

def _gdrive_approval_hits(text):
    return [k for k in GDRIVE_APPROVAL_KEYWORDS if k in str(text or '')]

def _gdrive_ticket_exists(ticket_id, qroot=None):
    import glob as _glob
    root = qroot or QROOT
    for sub in ('대기', '진행중', '완료', '보류', '제안함'):
        if _glob.glob(os.path.join(root, sub, '**', '*' + ticket_id + '*'), recursive=True):
            return True
    return False

def _gdrive_replyask_process(state, apply=False, design_dir=None, qroot=None, pending_path=None):
    """새 REPLY_ASK만 티켓화. 승인선 포함은 보류+pending_approvals+#총괄 1줄.
    GDRIVE_AUTO_TICKET_V1=0 이면 티켓화 없이 정본 적재만 유지(호출측 수거 job)."""
    import hashlib as _hashlib
    detail = []
    if os.environ.get('GDRIVE_AUTO_TICKET_V1', '1') == '0':
        return ['티켓화 꺼짐(GDRIVE_AUTO_TICKET_V1=0), 정본 적재만']
    design_dir = design_dir or GDRIVE_DESIGN_DIR
    qroot = qroot or QROOT
    pending_path = pending_path or GDRIVE_PENDING
    processed = state.setdefault('replyask_processed', {})
    try:
        names = sorted(n for n in os.listdir(design_dir)
                       if 'REPLY_ASK_' in n and n.endswith('.md'))
    except OSError:
        return ['정본 폴더 없음: %s' % design_dir]
    for name in names:
        path = os.path.join(design_dir, name)
        try:
            raw = open(path, 'rb').read()
        except OSError:
            continue
        digest = _hashlib.sha256(raw).hexdigest()
        if processed.get(name) == digest:
            continue
        text = raw.decode('utf-8', errors='ignore')
        specs = _gdrive_replyask_specs(text)
        hits = _gdrive_approval_hits(text)
        if not specs:
            detail.append('%s 스펙 없음, 티켓화 생략' % name)
            if apply:
                processed[name] = digest
            continue
        for spec in specs:
            if _gdrive_ticket_exists(spec['id'], qroot):
                detail.append('%s 이미 있음, 건너뜀' % spec['id'])
                continue
            if hits:
                detail.append('%s 승인선(%s) 보류' % (spec['id'], ','.join(hits)))
                if apply:
                    hold = os.path.join(qroot, '보류')
                    os.makedirs(hold, exist_ok=True)
                    body = ('---\nid: "%s"\ntitle: "%s"\nstatus: "보류"\nready: "false"\n'
                            'blocked_reason: "지우님_승인필요"\nsource: "gdrive_auto"\n---\n'
                            'REPLY_ASK 정본: %s\n승인선 키워드: %s\n스펙 줄: %s\n'
                            % (spec['id'], spec['title'].replace('"', "'"), path, ', '.join(hits), spec['line']))
                    with open(os.path.join(hold, spec['id'] + '.md'), 'w', encoding='utf-8') as f:
                        f.write(body)
                    try:
                        pend = json.loads(open(pending_path, encoding='utf-8').read())
                        if not isinstance(pend, list):
                            pend = []
                    except Exception:
                        pend = []
                    pend.append({'id': spec['id'], 'title': spec['title'], 'keywords': hits,
                                 'source_file': path, 'ts': datetime.now().isoformat(timespec='seconds'),
                                 'reason': '지우님_승인필요'})
                    os.makedirs(os.path.dirname(pending_path), exist_ok=True)
                    json.dump(pend, open(pending_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                    _run(['/usr/bin/python3', '/home/fred9303/.hermes/scripts/team_bus.py', 'send', '#총괄',
                          '[승인필요] REPLY_ASK 자동 티켓 %s 보류: %s' % (spec['id'], ','.join(hits)),
                          '--from', 'muse_4_2'], timeout=30)
            else:
                detail.append('%s 티켓 발행%s' % (spec['id'], '' if apply else ' (dry-run)'))
                if apply:
                    rc, out = _run(['/usr/bin/python3', '/home/fred9303/.hermes/scripts/queue_board.py', 'add',
                                    '--id', spec['id'], '--title', spec['title'], '--owner', 'any',
                                    '--priority', '1', '--source', 'gdrive_auto',
                                    '--content', 'REPLY_ASK 정본: %s\n스펙 줄: %s' % (path, spec['line'])], timeout=60)
                    detail.append('%s add rc=%d' % (spec['id'], rc))
        if apply:
            processed[name] = digest
    return detail

def r39_gdrive_sync(apply=False):
    name, field = 'r39_gdrive_sync', '서버·NAS'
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

ROUTINES += [r34_lifecycle_dday, r35_one_min_board, r36_backup_rehearsal, r37_skill_doc_size, r38_invest_brief3]
ROUTINES += [r39_gdrive_sync]

def r40_orphan_guard(apply=False):
    # 261221 단순화 담당A(muse_4): 시험/고아 페이지 루트 재유입 + 접속 카운터 상태 검수
    return _run_zero_script("orphan_page_guard.py", "r40_orphan_guard", "앱·단순화", apply)

ROUTINES += [r40_orphan_guard]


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


ROUTINES += [r41_hq_zero_ask]



def main():
    apply = "--apply" in sys.argv
    as_json = "--json" in sys.argv
    only = [a.split("=", 1)[1] for a in sys.argv if a.startswith("--only=")]
    # 261219-889: 지식 그물망 조회 CLI — zero_routines.py --mesh-query <파일> [--json]
    if "--mesh-query" in sys.argv:
        _i = sys.argv.index("--mesh-query")
        _t = sys.argv[_i + 1] if _i + 1 < len(sys.argv) and not sys.argv[_i + 1].startswith("--") else ""
        if not _t:
            print("사용법: zero_routines.py --mesh-query <파일명> [--json]")
            return 2
        _node, _out = mesh_query(_t, as_json=as_json)
        print(_out)
        return 0 if _node is not None else 1
    # 261220-1168: 세션 첫 턴 주입 블록 — zero_routines.py --boot-inject
    if "--boot-inject" in sys.argv:
        _res = r32_boot_lesson_inject(apply=False)
        if not _res.get("ok"):
            print("BOOT_INJECT_FAIL " + str(_res.get("summary", ""))[:200])
            return 1
        try:
            print(pathlib.Path(BOOT_INJECT_MD).read_text(encoding="utf-8"))
        except OSError:
            print(_res.get("summary", ""))
        return 0
    t0 = time.time()
    results = []
    for fn in ROUTINES:
        name = fn.__name__
        if only and not any(o in name for o in only):
            continue
        try:
            results.append(fn(apply))
        except Exception as e:
            results.append({"name": name, "field": "?", "ok": False,
                            "summary": "ERR %s: %s" % (type(e).__name__, str(e)[:120]), "detail": []})
    report = {"ts": datetime.now().isoformat(timespec="seconds"), "apply": apply,
              "elapsed_s": round(time.time() - t0, 1), "results": results,
              "ok": sum(1 for r in results if r.get("ok")),
              "ng": sum(1 for r in results if not r.get("ok"))}
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(report, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except OSError:
        pass
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ng"] == 0 else 2
    print("ZERO_ROUTINES %s apply=%s ok=%d ng=%d (%.1fs)" % (
        report["ts"], apply, report["ok"], report["ng"], report["elapsed_s"]))
    for r in results:
        print("  [%s] %-9s %s :: %s" % ("OK" if r.get("ok") else "NG", r.get("field", ""),
                                       r["name"], r.get("summary", "")))
    return 0 if report["ng"] == 0 else 2


if __name__ == "__main__":
    sys.exit(main())

# ==== Auto cleanup added by script ===
def manage_backups_and_tmp():
    purge_backups('/home/fred9303/.hermes/services/runtime/dashboard')
    purge_backups('/home/fred9303/.hermes/scripts')
    purge_tmp_py()

if __name__ == "__main__":
    manage_backups_and_tmp()
