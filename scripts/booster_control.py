#!/usr/bin/env python3
"""실행팀(키링 1~5) 부스터 모드 관리 — 공용 규칙 `부스트모드_운영규칙.md` 연동 (2026-12-20).

상태 파일: 공유/지표/부스터상태.json (키링 가족별 병렬 슬롯 상한 1~5)
지시 형식(사내연락망 team_bus 메시지 본문):
  [부스트모드] keyring_4:3 지금
  [부스트모드] keyring_4:2 30분
  [부스트모드] 전체:2
  [부스트모드 종료] keyring_4      [부스트모드 종료] 전체
  [부스트모드 상태]

원칙
- 1인 최대 5슬롯(본체 1 + 사이드 4), 전체 사이드 최대 20 — 하드 상한.
- load_gate 가 차단(load>=6.5 또는 D>=3) 중이면 실제 유효 상한은 1로 내려간다(확장 보류).
- 부스터 OFF/차단이면 유효 상한 1 — 1인 1티켓 복귀.
- 261227 fail-closed(BOOSTER_FAIL_CLOSED_V1, 기본 1): 부하·PSI·밴드(load_state.json) 조회 예외는
  UNKNOWN → 추가 부스터 슬롯만 HOLD(기본 1슬롯 유지). manual 모드도 밴드 상한을 통과한다.
  BOOSTER_3SLOT_V1=0 은 제한 해제가 아니라 "추가 슬롯 0, 기본 1슬롯만 허용"(안전 OFF)이다.
  롤백: BOOSTER_FAIL_CLOSED_V1=0 → 예전 fail-open 동작.
- 261220 조건부 자동 부스터(auto_tick):
  ON  = load_gate 통과 & load1<=2.0 & d_state<=1 & 비겹침 실행가능 대기 그룹>=20 → 전체:2
  OFF = 그룹<=10(히스테리시스) 또는 load1>=3.5 또는 d_state>=2 또는 load_gate 차단 → 전체:1
  상태가 실제로 바뀔 때만 #부스터 info 1줄 기록. 수동 설정(mode=manual)은 덮어쓰지 않는다.
  수동 [부스트모드 종료] 후 2시간은 자동 재점화를 쿨다운한다.

쓰는 법
  booster_control.py status|on|off|plan|effective|auto|apply "<지시문>" [--by 이름] [--slots 3]
"""
import json, os, re, sys, datetime, pathlib, time

SHARED = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
STATE = pathlib.Path(os.environ.get("BOOSTER_STATE_FILE") or (SHARED / "지표" / "부스터상태.json"))
WINDOW = "21:00-24:00"
MAX_PER_WORKER = 5          # 1인 하드 상한(본체+사이드) — 2026-12-24 지우님 지시 5병렬
MAX_TOTAL_SIDES = 20        # 키링1~5 전체 사이드 상한(각 4개 × 5)
BASES = ["keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5"]
# 261221-N100-SVC-BOOSTER: 3슬롯 밴드 감속 + 45초 시차.
# 261227: BOOSTER_3SLOT_V1=0 은 "제한 해제"가 아니라 안전 OFF — 추가 슬롯 0, 기본 1슬롯만 허용.
BOOSTER_3SLOT_V1 = int(os.environ.get("BOOSTER_3SLOT_V1", "1") or 1)
STAGGER_SEC = 45
BAND_SLOTS = {"NORMAL": 5, "HIGH": 3, "SURGE": 1, "NIGHT_IO": 2}
STAGGER_FILE = pathlib.Path(os.path.expanduser("~/.hermes/state/booster_stagger.json"))
STAGGER_LOCK = STAGGER_FILE.with_name(STAGGER_FILE.name + ".lock")
# 261227 fail-closed: 부하/PSI 조회 실패 → UNKNOWN → 추가 슬롯만 HOLD(기본 1슬롯 유지).
GATE_UNKNOWN = "UNKNOWN"
SLOT_HOLD = "HOLD"


def fail_closed_enabled():
    """부하·PSI·밴드 조회 예외를 UNKNOWN/HOLD로 막을지. BOOSTER_FAIL_CLOSED_V1=0 이면 롤백(fail-open)."""
    return str(os.environ.get("BOOSTER_FAIL_CLOSED_V1", "1")).strip() != "0"
# 261220 조건부 자동 부스터 문턱값
AUTO_ON_GROUPS = 20
AUTO_OFF_GROUPS = 10
# 261225 LEGACY-RELIC: 부하 임계값 정본(load5) — 구 load1 눈금(2.0/3.5) 폐기
try:
    import load_thresholds as _LT_RELIC
except Exception:
    class _LT_RELIC:
        WAKE_HIGH, WAKE_LOW = 22.0, 5.0
AUTO_LOAD_ON = _LT_RELIC.WAKE_LOW
AUTO_LOAD_OFF = _LT_RELIC.WAKE_HIGH
AUTO_D_ON = 1
AUTO_D_OFF = 2
AUTO_ON_SLOTS = 2
MANUAL_OFF_COOLDOWN_SEC = 2 * 3600
_ALIAS = {"keyring_1": "keyring", "keyring1": "keyring", "keyring2": "keyring_2",
          "keyring3": "keyring_3", "keyring4": "keyring_4", "keyring5": "keyring_5",
          "키링": "keyring", "키링1": "keyring", "키링2": "keyring_2", "키링3": "keyring_3",
          "키링4": "keyring_4", "키링5": "keyring_5"}
_SIDE_RE = re.compile(r"^(keyring(?:_[1-5])?)[_-]([1-5])$")


def _now():
    return datetime.datetime.now()


def _now_ts():
    return time.time()


def _fmt_ts(ts):
    try:
        return datetime.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _default():
    return {"on": False, "window": WINDOW, "limits": {b: 1 for b in BASES},
            "max_per_worker": MAX_PER_WORKER, "max_total_sides": MAX_TOTAL_SIDES,
            "slots": ["keyring1-1", "keyring1-2", "keyring1-3", "keyring1-4"],
            "mode": "manual", "manual_off_until": "", "manual_off_until_ts": 0.0,
            "manual_until": "", "manual_until_ts": 0.0, "auto_last": {},
            "history": []}


def load():
    s = _default()
    if STATE.exists():
        try:
            d = json.loads(STATE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                s.update(d)
        except Exception:
            pass
    lim = s.get("limits") if isinstance(s.get("limits"), dict) else {}
    out = {}
    for b in BASES:
        try:
            v = int(lim.get(b, 1))
        except Exception:
            v = 1
        out[b] = max(1, min(MAX_PER_WORKER, v))
    s["limits"] = out
    s["on"] = any(v > 1 for v in out.values())
    s["max_per_worker"] = MAX_PER_WORKER
    s["max_total_sides"] = MAX_TOTAL_SIDES
    if not isinstance(s.get("history"), list):
        s["history"] = []
    s["mode"] = "auto" if str(s.get("mode") or "").strip().lower() == "auto" else "manual"
    for k in ("manual_off_until", "manual_until"):
        if not isinstance(s.get(k), str):
            s[k] = str(s.get(k) or "")
    for k in ("manual_off_until_ts", "manual_until_ts"):
        try:
            s[k] = float(s.get(k) or 0)
        except Exception:
            s[k] = 0.0
    if not isinstance(s.get("auto_last"), dict):
        s["auto_last"] = {}
    return s


def save(s):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(STATE) + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)
    except Exception:
        _ = None  # 261229-620: 부스터 상태 저장 실패 — 다음 회차에 다시 기록


def canonical(name):
    """본체 이름 정규화. 키링 가족이 아니면 None."""
    n = str(name or "").strip().lower().lstrip("@")
    if n in _ALIAS:
        n = _ALIAS[n]
    return n if n in BASES else None


def _split(who):
    """(canonical base, side index or 0). 키링 가족 아니면 (None, 0)."""
    w = str(who or "").strip().lower().lstrip("@")
    base = canonical(w)
    if base:
        return base, 0
    m = _SIDE_RE.match(w)
    if m:
        base = canonical(m.group(1))
        if base:
            return base, int(m.group(2))
    return None, 0


def is_booster_worker(who):
    return _split(who)[0] is not None


def is_derived_slot(who):
    return _split(who)[1] > 0


def family(who):
    return _split(who)[0]


def slot_index(who):
    return _split(who)[1]


def slot_folders(who):
    """본체+사이드 후보 진행중 폴더 이름들."""
    base, _ = _split(who)
    if not base:
        return [str(who)]
    if base == "keyring":
        return ["keyring"] + [f"keyring_1_{i}" for i in (1, 2, 3, 4)]
    return [base] + [f"{base}_{i}" for i in (1, 2, 3, 4)]


def free_slot_name(who):
    """본체가 차 있으면 쓸 빈 사이드 슬롯 이름(없으면 None)."""
    base, _ = _split(who)
    if not base:
        return None
    for nm in slot_folders(who)[1:]:
        d = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐/진행중") / nm
        try:
            if not any(p for p in d.glob("*.md") if ".bak" not in p.name and not p.name.startswith(".")):
                return nm
        except Exception:
            continue
    return None


def _load_gate_allowed(who=None):
    """(allowed, gate_dict).
    261227 fail-closed: load_gate/임계값 조회 예외는 UNKNOWN → False(추가 슬롯 HOLD, 기본 1슬롯 유지).
    BOOSTER_FAIL_CLOSED_V1=0 이면 예전처럼 예외 시 True로 통과(롤백)."""
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        if who:
            try:
                import load_thresholds as _lt
                if _lt.is_exempt_worker(who):
                    return True, {"exempt": True, "worker": who, "allowed": True, "state": "KNOWN"}
            except Exception:
                pass
        import load_gate as _lg
        g = _lg.check(persist=False)
        if not isinstance(g, dict) or "allowed" not in g:
            raise ValueError("load_gate 응답에 allowed 없음")
        return bool(g.get("allowed")), g
    except Exception as _fc_exc:
        if fail_closed_enabled():
            return False, {"allowed": False, "blocked": True, "state": GATE_UNKNOWN,
                           "reason": "UNKNOWN:load_gate 조회 실패(%s)" % type(_fc_exc).__name__}
        return True, {}


def _unknown_info(reason):
    return {"allowed": False, "load1": None, "d_state": None, "state": GATE_UNKNOWN,
            "additional_slots": SLOT_HOLD, "band": GATE_UNKNOWN, "band_cap": 1,
            "band_state": GATE_UNKNOWN, "reason": str(reason or "UNKNOWN:부하 조회 실패")}


def band_info():
    """load_state.json 밴드 스냅샷 {band, cap, state, hold, reason}.
    - BOOSTER_3SLOT_V1=0: 안전 OFF — 추가 슬롯 0, 기본 1슬롯 고정(cap=1).
    - fail-closed: 파일 조회 예외·미상 밴드 → UNKNOWN, 추가 슬롯 HOLD(cap=1).
    - BOOSTER_FAIL_CLOSED_V1=0: 예전처럼 예외 시 NORMAL 취급."""
    if not BOOSTER_3SLOT_V1:
        return {"band": "OFF", "cap": 1, "state": "KNOWN", "hold": True,
                "reason": "BOOSTER_3SLOT_V1=0: 추가 슬롯 0(기본 1슬롯 고정)"}
    try:
        d = json.loads(pathlib.Path(os.path.expanduser("~/.hermes/state/load_state.json")).read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("load_state 형식 오류")
        band = str(d.get("band") or "").strip().upper()
        if band not in BAND_SLOTS:
            raise ValueError("unknown band %r" % band)
    except Exception as _band_exc:
        if fail_closed_enabled():
            return {"band": GATE_UNKNOWN, "cap": 1, "state": GATE_UNKNOWN, "hold": True,
                    "reason": "UNKNOWN:load_state 조회 실패(%s)" % type(_band_exc).__name__}
        band = "NORMAL"
    cap = max(1, min(MAX_PER_WORKER, int(BAND_SLOTS.get(band, 3))))
    return {"band": band, "cap": cap, "state": "KNOWN", "hold": cap <= 1, "reason": ""}


def band_slot_cap():
    """load_state.json 밴드에 따른 지금 가동 가능 슬롯 상한(1~5). 실패 시 fail-closed → 1."""
    return int(band_info()["cap"])


def _load_info():
    """현재 부하·게이트 실측값(load1, d_state, allowed, state).
    fail-closed: 조회 예외 → state=UNKNOWN, allowed=False, load1/d_state=None (추가 슬롯 HOLD)."""
    allowed, g = _load_gate_allowed()
    g = g if isinstance(g, dict) else {}
    if fail_closed_enabled() and str(g.get("state") or "").upper() == GATE_UNKNOWN:
        return _unknown_info(g.get("reason"))
    bi = band_info()
    if fail_closed_enabled() and bi.get("state") == GATE_UNKNOWN:
        return _unknown_info(bi.get("reason"))
    load1 = g.get("load1")
    if load1 is None:
        try:
            import load_gate as _lg_bc
            _r = _lg_bc.check(persist=False)  # 261227 load_gate 정본
            load1 = float(_r.get("load1"))
        except Exception as _e1:
            if fail_closed_enabled():
                return _unknown_info("UNKNOWN:부하 조회 실패(%s)" % type(_e1).__name__)
            load1 = 0.0
    d_state = g.get("d_state")
    if d_state is None:
        try:
            import load_gate as _lg
            d_state = _lg.d_state_count()
        except Exception as _e2:
            if fail_closed_enabled():
                out = _unknown_info("UNKNOWN:d_state 조회 실패(%s)" % type(_e2).__name__)
                if load1 is not None:
                    try:
                        out["load1"] = round(float(load1), 2)
                    except Exception:
                        pass
                return out
            d_state = 0
    if fail_closed_enabled() and (load1 is None or d_state is None):
        return _unknown_info("UNKNOWN:부하 값 없음")
    try:
        l1 = round(float(load1), 2)
        ds = int(d_state)
    except Exception as _e3:
        if fail_closed_enabled():
            return _unknown_info("UNKNOWN:부하 값 형식 오류(%s)" % type(_e3).__name__)
        l1, ds = 0.0, 0
    return {"allowed": bool(allowed), "load1": l1, "d_state": ds,
            "state": "KNOWN", "additional_slots": "OPEN" if allowed else SLOT_HOLD,
            "band": bi.get("band"), "band_cap": bi.get("cap"), "band_state": bi.get("state"),
            "reason": str(g.get("reason") or "")}


def _read_stagger():
    """booster_stagger.json 읽기 — 동시 쓰기로 깨진 파일이어도 첫 JSON 객체만 안전하게 읽는다."""
    try:
        raw = STAGGER_FILE.read_text(encoding="utf-8").lstrip()
        d, _ = json.JSONDecoder().raw_decode(raw)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def stagger_delay(who, now_ts=None):
    """같은 가족이 방금 깨어났으면 45초 간격을 맞추는 데 남은 초."""
    if not BOOSTER_3SLOT_V1:
        return 0
    base, _ = _split(who)
    if not base:
        return 0
    d = _read_stagger()
    try:
        last = float(d.get(base) or 0)
    except Exception:
        last = 0.0
    t = time.time() if now_ts is None else now_ts
    if last and (t - last) < STAGGER_SEC:
        return int(STAGGER_SEC - (t - last)) + 1
    return 0


def stagger_mark(who, now_ts=None):
    """stagger 기록 — flock + 원자 교체(tmp→os.replace)로 동시 쓰기 깨짐을 막는다."""
    base, _ = _split(who)
    if not base:
        return
    try:
        import fcntl
        STAGGER_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(STAGGER_LOCK, "a+") as _lf:
            try:
                fcntl.flock(_lf.fileno(), fcntl.LOCK_EX)
            except Exception:
                pass
            d = _read_stagger()
            d[base] = time.time() if now_ts is None else now_ts
            tmp = "%s.tmp.%d" % (STAGGER_FILE, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, STAGGER_FILE)
            try:
                fcntl.flock(_lf.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
    except Exception:
        _ = None  # 261229-620: 부스터 stagger 시각 기록 실패 — 다음 회차에 다시 기록


def effective_slot_limit(who=None, force=None):
    """지금 이 일꾼의 실제 병렬 슬롯 상한(1~5).
    부스터 OFF · 키링 가족 아님 · load_gate 차단/UNKNOWN → 1(기본 1슬롯 유지).
    manual/auto 모두 밴드 상한(band_slot_cap)을 통과한다.
    BOOSTER_3SLOT_V1=0(안전 OFF)·UNKNOWN은 추가 슬롯 0(HOLD) → 1."""
    s = load()
    if who is None:
        base = None
    else:
        base, _ = _split(who)
        if not base:
            return 1
    if not s.get("on"):
        return 1
    if force is None:
        allowed, _g = _load_gate_allowed(base)
        if fail_closed_enabled() and isinstance(_g, dict) and str(_g.get("state") or "").upper() == GATE_UNKNOWN:
            allowed = False
    else:
        allowed = bool(force)
    if not allowed:
        return 1
    if base is None:
        lim = max([1] + [int(v) for v in s["limits"].values()])
    else:
        lim = max(1, min(MAX_PER_WORKER, int(s.get("limits", {}).get(base, 1))))
    # 261227: manual 이어도 밴드 상한 통과. UNKNOWN·안전 OFF(BOOSTER_3SLOT_V1=0)는 cap=1 → HOLD.
    lim = min(lim, band_slot_cap())
    return max(1, lim)


def set_limits(targets, slots, by="", note="", mode="manual", manual_off=False, until_ts=None):
    """targets: list of canonical bases or ['*']; slots: 1..3.

    mode="manual"(기본) 이면 mode=manual 로 표시해 자동 부스터가 덮어쓰지 않는다.
    manual_off=True 이면 2시간 수동 종료 쿨다운을 건다.
    until_ts(epoch) 가 있으면 그 시각에 수동 설정을 만료한다.
    """
    s = load()
    k = max(1, min(MAX_PER_WORKER, int(slots)))
    changed = []
    for b in (BASES if "*" in targets else targets):
        b = canonical(b) or b
        if b not in BASES:
            continue
        if int(s["limits"].get(b, 1)) != k:
            changed.append(f"{b}:{s['limits'].get(b,1)}->{k}")
        s["limits"][b] = k
    s["on"] = any(v > 1 for v in s["limits"].values())
    is_auto = str(mode or "").strip().lower() == "auto"
    s["mode"] = "auto" if is_auto else "manual"
    now_ts = time.time()
    if is_auto:
        s["manual_off_until_ts"] = 0.0
        s["manual_off_until"] = ""
        s["manual_until_ts"] = 0.0
        s["manual_until"] = ""
    else:
        if manual_off:
            end = now_ts + MANUAL_OFF_COOLDOWN_SEC
            s["manual_off_until_ts"] = end
            s["manual_off_until"] = _fmt_ts(end)
        elif k > 1:
            s["manual_off_until_ts"] = 0.0
            s["manual_off_until"] = ""
        if until_ts:
            s["manual_until_ts"] = float(until_ts)
            s["manual_until"] = _fmt_ts(float(until_ts))
        elif k > 1:
            s["manual_until_ts"] = 0.0
            s["manual_until"] = ""
    s["updated_at"] = _now().strftime("%Y-%m-%d %H:%M:%S")
    s["updated_by"] = by or ""
    h = "%s %s limits=%s (%s)" % (
        _now().strftime("%Y-%m-%d %H:%M"), by or "?",
        ",".join("%s:%d" % (b, s["limits"][b]) for b in BASES), note or "")
    s["history"].append(h)
    s["history"] = s["history"][-50:]
    save(s)
    return {"ok": True, "changed": changed, "on": s["on"], "limits": s["limits"],
            "mode": s["mode"], "effective": {b: effective_slot_limit(b) for b in BASES}}


def _parse_targets(tok):
    t = str(tok or "").strip()
    if t in ("전체", "모두", "all", "*", "실행팀", "키링전체", "키링"):
        return ["*"]
    out = []
    for part in re.split(r"[,/\s]+", t):
        c = canonical(part)
        if c:
            out.append(c)
    return out


def _parse_duration_sec(rest):
    """지시문 꼬리의 '60분'·'1시간' 같은 기간 토큰을 초로. 없으면 0."""
    s = str(rest or "")
    m = re.search(r"(\d+)\s*(?:시간|hours?|hrs?|h)(?![A-Za-z])", s, re.I)
    if m:
        return int(m.group(1)) * 3600
    m = re.search(r"(\d+)\s*(?:분|minutes?|mins?|m)(?![A-Za-z])", s, re.I)
    if m:
        return int(m.group(1)) * 60
    return 0


def apply_message(text, by=""):
    """팀 버스 메시지 본문의 [부스트모드 ...] 지시를 해석·반영."""
    msg = str(text or "").strip()
    if "[부스트모드" not in msg:
        return None
    m = re.search(r"\[부스트모드\s*(종료|상태)?\]\s*(.*)", msg)
    if not m:
        return {"ok": False, "detail": "형식 오류"}
    cmd = (m.group(1) or "").strip()
    rest = (m.group(2) or "").strip()
    if cmd == "상태":
        s = load()
        eff = {b: effective_slot_limit(b) for b in BASES}
        allowed, g = _load_gate_allowed()
        bi = band_info()
        unk = (str((g or {}).get("state") or "").upper() == GATE_UNKNOWN
               or bi.get("state") == GATE_UNKNOWN) if fail_closed_enabled() else False
        return {"ok": True, "action": "status", "on": s["on"], "limits": s["limits"],
                "effective": eff, "load_gate_allowed": bool(allowed),
                "state": GATE_UNKNOWN if unk else "KNOWN",
                "band": bi.get("band"), "band_cap": bi.get("cap"),
                "additional_slots": "OPEN" if max(eff.values()) > 1 else SLOT_HOLD,
                "targets": [], "detail": _status_line(s, eff)}
    if cmd == "종료":
        tgs = _parse_targets(rest.split()[0] if rest else "전체")
        if not tgs:
            tgs = ["*"]
        r = set_limits(tgs, 1, by=by, note="종료 " + rest, mode="manual", manual_off=True)
        r["action"] = "off"
        r["targets"] = (BASES if "*" in tgs else tgs)
        return r
    pairs = re.findall(r"([가-힣A-Za-z0-9_]+)\s*:\s*(\d+)", rest)
    tgs = []
    for tok, kk in pairs:
        for t in _parse_targets(tok):
            tgs.append((t, int(kk)))
    if not tgs:
        return {"ok": False, "detail": "대상:슬롯 형식이 없습니다 예) [부스트모드] keyring_4:3 지금"}
    dur = _parse_duration_sec(rest)
    until_ts = (time.time() + dur) if dur > 0 else None
    res = None
    for tok, kk in tgs:
        r = set_limits(["*"] if tok == "*" else [tok], kk, by=by, note="켬 " + rest,
                       mode="manual", until_ts=until_ts)
        res = r if res is None else {**r, "changed": res.get("changed", []) + r.get("changed", [])}
    res["action"] = "on"
    res["targets"] = sorted({x for tok, _ in tgs for x in (BASES if tok == "*" else [tok])})
    return res


def _status_line(s, eff=None):
    if eff is None:
        eff = {b: effective_slot_limit(b) for b in BASES}
    allowed, g = _load_gate_allowed()
    bi = band_info()
    gstate = str((g or {}).get("state") or "").upper() if isinstance(g, dict) else ""
    if allowed:
        gate_txt = "통과"
    elif fail_closed_enabled() and (gstate == GATE_UNKNOWN or bi.get("state") == GATE_UNKNOWN):
        gate_txt = "UNKNOWN→HOLD"
    else:
        gate_txt = "차단→1"
    if fail_closed_enabled() and bi.get("state") == GATE_UNKNOWN:
        band_txt = "UNKNOWN/HOLD"
    elif not BOOSTER_3SLOT_V1:
        band_txt = "OFF(1슬롯)"
    else:
        band_txt = "%s(cap=%s)" % (bi.get("band") or "?", bi.get("cap"))
    return "부스터 %s | 설정 %s | 유효(load_gate %s, band %s) %s" % (
        "켬" if s["on"] else "끔",
        " ".join("%s=%d" % (b, s["limits"][b]) for b in BASES),
        gate_txt, band_txt,
        " ".join("%s=%d" % (b, eff[b]) for b in BASES))


def _bus_info(msg):
    """#부스터 토픽에 info 1줄(깨우지 않음). 실패해도 부스터 동작은 막지 않는다."""
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import team_bus as _tb
        r = _tb.send("#부스터", msg, source="booster_auto", kind="info")
        return bool(r and r.get("ok"))
    except Exception:
        return False


# 261227 BOOSTER_FAST_GROUP_V1: 대기 티켓 파싱 (mtime_ns,size) 영속 캐시 + 파일→티켓 역색인으로
# count_executable_groups 의 O(n²) _clash_files 전수 루프를 후보 쌍만 검사하도록 줄인다.
# BOOSTER_FAST_GROUP_V1=0 이면 예전 경로(매번 전체 파싱 + 전 쌍 _clash_files)로 롤백.
GROUP_CACHE_FILE = pathlib.Path(os.environ.get("BOOSTER_GROUP_CACHE_FILE")
                                or os.path.expanduser("~/.hermes/state/booster_groups_cache_v1.json"))


def _fast_group_enabled():
    return str(os.environ.get("BOOSTER_FAST_GROUP_V1", "1")).strip() != "0"


def _group_cache_load(path):
    """영속 파싱 캐시 읽기. 형식이 깨졌거나 없으면 None(이번 회차는 새로 만든다)."""
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("roots"), dict):
            return d
    except Exception:
        pass
    return None


def _group_cache_save(path, cache):
    try:
        p = pathlib.Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = "%s.tmp.%d" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, p)
        return True
    except Exception:
        return False


def _parse_cached_fast(qb, p, root_key, cache):
    """qb.parse(p) 결과를 (path, mtime_ns, size) 서명으로 캐시한다. 바뀐 파일만 다시 읽는다.
    qb.parse 의 프로세스 내 _PARSE_CACHE 와 같은 무효화 규칙(mtime_ns, size)."""
    roots = cache.setdefault("roots", {})
    rmap = roots.get(root_key)
    if not isinstance(rmap, dict):
        rmap = {}
        roots[root_key] = rmap
    key = str(p)
    try:
        st = os.stat(key)
        sig_m, sig_s = int(st.st_mtime_ns), int(st.st_size)
    except Exception:
        meta, body = qb.parse(p)
        return meta, body, False
    hit = rmap.get(key)
    if isinstance(hit, list) and len(hit) == 4 and hit[0] == sig_m and hit[1] == sig_s:
        meta, body = hit[2], hit[3]
        # 같은 회차에 _claim_gate_block·core_file_queue 가 부르는 qb.parse 도 파일을 다시 읽지 않게
        # 프로세스 내 _PARSE_CACHE 에 같은 서명으로 채워 둔다(서명이 다르면 qb.parse 가 알아서 재읽기).
        try:
            pc = getattr(qb, "_PARSE_CACHE", None)
            if isinstance(pc, dict):
                pc[key] = ((sig_m, sig_s), meta, body)
        except Exception:
            pass
        return meta, body, False
    meta, body = qb.parse(p)
    rmap[key] = [sig_m, sig_s, meta, body]
    return meta, body, True


def _fast_clash_candidates(qb, items):
    """겹칠 수 있는 쌍 (i,j)(i<j) 만 뽑는다 — qb._clash_files/_same_file 판정을 하나도 놓치지
    않는 후보 상위집합. 파일→티켓 역색인 키:
      N: 정규화 경로(_norm_file) / B: basename / P: 디렉터리 포함관계 / M: music 특례.
    실제 겹침 여부는 호출부가 후보 쌍에 한해 qb._clash_files 로 그대로 판정한다."""
    tcache = {}
    info_by_item = []
    dir_paths = set()
    for _tid, fs in items:
        lst = []
        for t in sorted(fs):
            ci = tcache.get(t)
            if ci is None:
                s = t
                try:
                    nf = qb._norm_file(s) or ""
                except Exception:
                    nf = ""
                try:
                    dl = bool(nf) and bool(qb._is_dir_like(s, nf))
                except Exception:
                    dl = False
                try:
                    nfs = s.replace("\\", "/")
                    hot = bool(nfs == "music.html" or nfs.endswith("/music.html")
                               or qb._is_music_mod(nfs) or qb._same_file(s, "music.html"))
                except Exception:
                    hot = False
                ci = (nf, (nf.rsplit("/", 1)[-1] if nf else ""), dl, hot)
                tcache[t] = ci
                if dl:
                    dir_paths.add(nf)
            lst.append(ci)
        info_by_item.append(lst)
    owners = {}
    pairs = set()

    def _add(k, i):
        prev = owners.get(k)
        if prev is None:
            owners[k] = {i}
        else:
            for q in prev:
                if q != i:
                    pairs.add((q, i) if q < i else (i, q))
            prev.add(i)

    for i, lst in enumerate(info_by_item):
        if not lst:
            continue
        keys = set()
        for nf, base, dl, hot in lst:
            if nf:
                keys.add("N\x00" + nf)
                keys.add("B\x00" + base)
                if dl:
                    keys.add("P\x00" + nf)
                for dp in dir_paths:
                    if nf == dp or nf.startswith(dp.rstrip("/") + "/"):
                        keys.add("P\x00" + dp)
            if hot:
                keys.add("M\x00HOT")
        for k in keys:
            _add(k, i)
    return sorted(pairs)


def count_executable_groups(queue_root=None, now_ts=None):
    """대기 티켓 중 지금 선점 가능하고 target_files가 서로 겹치지 않는 '고유 실행 가능 그룹' 수.

    queue_board 의 판정(_claim_gate_block·_ticket_files)을 그대로 빌려 쓴다.
    겹치는 target_files 끼리 유니온파인드로 한 그룹으로 묶고 전체 그룹 수를 센다.
    target 파일이 없는 티켓은 겹침이 없으므로 각각 별도 그룹으로 센다.
    """
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import queue_board as qb
    except Exception:
        return None
    root = pathlib.Path(queue_root) if queue_root else (SHARED / "백로그_큐")
    wait_dir = root / "대기"
    if not wait_dir.is_dir():
        return {"waiting": 0, "claimable": 0, "groups": 0}
    fast = _fast_group_enabled()
    cache = _group_cache_load(GROUP_CACHE_FILE) if fast else None
    dirty = cache is None
    if cache is None:
        cache = {"v": 1, "roots": {}}
    wait_paths = []
    waiting = 0
    items = []
    parsed = {}
    all_md = sorted(wait_dir.glob("*.md"))
    if fast and cache is not None:
        # 먼저 대기 티켓을 전부 읽어(캐시 히트면 안 읽음) qb._PARSE_CACHE 를 채워 둔다.
        # 그러면 아래 _claim_gate_block 안의 core_file_queue.scan 이 부르는 qb.parse 도 파일을 다시 안 읽는다.
        for _p in all_md:
            if ".bak" in _p.name or _p.name.startswith("."):
                continue
            wait_paths.append(str(_p))
            waiting += 1
            try:
                _m, _b, _chg = _parse_cached_fast(qb, _p, str(root), cache)
                if _chg:
                    dirty = True
                parsed[str(_p)] = (_m, _b)
            except Exception:
                continue
    for p in all_md:
        if ".bak" in p.name or p.name.startswith("."):
            continue
        if not (fast and cache is not None):
            wait_paths.append(str(p))
            waiting += 1
        try:
            if fast and cache is not None:
                if str(p) not in parsed:
                    continue
                m, body = parsed[str(p)]
            else:
                m, body = qb.parse(p)
            if qb._claim_gate_block(m, str(root), body):
                continue
            files = qb._ticket_files(m, body)
        except Exception:
            continue
        fs = set()
        for x in files or []:
            x = str(x or "").strip().strip('"').strip("'")
            if x and x.lower() not in ("none", "null", "-", "없음", "미지정"):
                fs.add(x)
        items.append((str(m.get("id") or p.stem), fs))
    n = len(items)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    cand = None
    if fast and cache is not None:
        try:
            cand = _fast_clash_candidates(qb, items)
        except Exception:
            cand = None
        # 캐시 정리: 이 root 의 지금 대기 파일만 남긴다.
        try:
            rmap = cache.get("roots", {}).get(str(root))
            if isinstance(rmap, dict):
                keep = set(wait_paths)
                gone = [k for k in rmap if k not in keep]
                for k in gone:
                    del rmap[k]
                if gone:
                    dirty = True
            if dirty:
                _group_cache_save(GROUP_CACHE_FILE, cache)
        except Exception:
            pass
    if cand is None:
        # 옛 경로(롤백·후보 생성 실패 시): 전 쌍 검사.
        for i in range(n):
            if not items[i][1]:
                continue
            for j in range(i + 1, n):
                if not items[j][1] or find(i) == find(j):
                    continue
                hit = bool(items[i][1] & items[j][1])
                if not hit:
                    try:
                        hit = bool(qb._clash_files(list(items[i][1]), list(items[j][1])))
                    except Exception:
                        hit = False
                if hit:
                    union(i, j)
    else:
        for i, j in cand:
            if find(i) == find(j):
                continue
            hit = bool(items[i][1] & items[j][1])
            if not hit:
                try:
                    hit = bool(qb._clash_files(list(items[i][1]), list(items[j][1])))
                except Exception:
                    hit = False
            if hit:
                union(i, j)
    groups = len({find(i) for i in range(n)})
    return {"waiting": waiting, "claimable": n, "groups": groups}


# ---------- 261228-18 BOOSTER_REALITY_V1: 공식 점유(임대) ↔ 실제 OS 프로세스(ps) 1:1 대조 ----------
# 실측: 공식 카운트는 활성 임대 12/12 포화인데, 실제로 그 티켓을 처리하는 OS 프로세스
#   (auto_work.py --agent X · agent_wake_run.py X)가 없고 본인 활동 신호도 끊긴 '가짜 점유'가 섞인다.
#   → 진행중 활성 임대 1건씩을 [프로세스 / 본인 신호 / 웨이크 '일함' 기록]과 대조해
#     verdict(process·signal·ghost)를 붙이고 state/worker_occupancy_reality.json 에 남긴다.
#   롤백: BOOSTER_REALITY_V1=0 → 아래 함수는 enabled=False 로 즉시 비활성.
REALITY_FILE = pathlib.Path(os.environ.get("BOOSTER_REALITY_FILE") or os.path.expanduser("~/.hermes/state/worker_occupancy_reality.json"))
REALITY_WINDOW_SEC = int(os.environ.get("BOOSTER_REALITY_WINDOW_SEC", "1200") or 1200)  # 본인 신호 20분 창
REALITY_LEASE_TTL_SEC = 1800  # lease_is_active 와 같은 임대 계약 ttl(30분) — 261231 L6-SET2 유예 기준
_PROGRESS_TS_RE = re.compile(r"(20\d\d-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?)")


def _ghost_ttl_align_on():
    """261231 L6-SET2: 임대 계약 ttl(1800s) 안이면 ghost 대신 signal 로 판정 — 1200s<1800s 불일치로
    20~30분 침목한 임대가 오탐 ghost 가 되던 것을 막는다. 기본 OFF — BOOSTER_GHOST_TTL_ALIGN_V1=1 (1초 롤백: =0)."""
    return os.environ.get("BOOSTER_GHOST_TTL_ALIGN_V1", "0").strip().lower() in ("1", "true", "on", "yes")


def reality_enabled():
    return str(os.environ.get("BOOSTER_REALITY_V1", "1")).strip() != "0"


def _ps_worker_procs():
    """지금 실제로 돌고 있는 일꾼 실행 프로세스: {agent: [pid,...]}.
    매칭: auto_work.py --agent <w> · agent_wake_run.py <w> · --agent[= ]<w>."""
    out = {}
    try:
        import subprocess
        ps = subprocess.run(["ps", "-eo", "pid,etimes,args"], capture_output=True, text=True, timeout=5).stdout or ""
    except Exception:
        return out
    pat = re.compile(r"(?:auto_work\.py\s+--agent\s+([A-Za-z0-9_]+)|agent_wake_run\.py\s+([A-Za-z0-9_]+)|--agent[= ]([A-Za-z0-9_]+))")
    me = os.getpid()
    for line in ps.splitlines()[1:]:
        if "ps -eo" in line or "grep" in line:
            continue
        m = pat.search(line)
        if not m:
            continue
        w = (m.group(1) or m.group(2) or m.group(3) or "").strip().lower()
        if not w:
            continue
        try:
            pid = int(line.split(None, 1)[0])
        except Exception:
            pid = 0
        if pid == me:
            continue
        out.setdefault(w, []).append(pid)
    return out


def _wake_work_ts():
    """agent_wake_result.log 마지막 '일함' 시각: {agent: epoch} (프로세스가 짧게 끝나도 흔적)."""
    out = {}
    p = os.path.expanduser("~/.hermes/state/agent_wake_result.log")
    try:
        lines = open(p, encoding="utf-8", errors="ignore").readlines()[-400:]
    except Exception:
        return out
    for ln in lines:
        parts = ln.rstrip("\n").split("\t")
        if len(parts) < 3 or parts[2] != "일함":
            continue
        try:
            dt = datetime.datetime.strptime(parts[0][:19], "%Y-%m-%dT%H:%M:%S")
        except Exception:
            continue
        out[parts[1].strip().lower()] = dt.timestamp()
    return out


def _own_progress_ts(txt, who):
    """티켓 본문에서 그 일꾼 이름이 붙은 진행 기록 줄의 마지막 시각(epoch)."""
    w = str(who or "").strip().lower()
    if not w:
        return 0.0
    best = 0.0
    for ln in txt.splitlines()[-800:]:
        if not ln.lstrip().startswith(("- ", "* ")):
            continue
        if w not in ln.lower():
            continue
        m = _PROGRESS_TS_RE.search(ln)
        if not m:
            continue
        s = m.group(1).replace(" ", "T")
        try:
            if len(s) == 16:
                s += ":00"
            best = max(best, datetime.datetime.fromisoformat(s).timestamp())
        except Exception:
            continue
    return best


def occupancy_reality(queue_root=None, now_ts=None, persist=True):
    """진행중 활성 임대를 OS 프로세스·본인 신호와 1:1 대조 → 요약·목록(dict)."""
    now_ts = time.time() if now_ts is None else float(now_ts)
    res = {"ok": True, "enabled": reality_enabled(), "ts": _fmt_ts(now_ts),
           "official_active": 0, "process_alive": 0, "signal_alive": 0, "ghost": [],
           "leases": [], "idle_workers": [], "verdict": "UNKNOWN"}
    if not res["enabled"]:
        return res
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from zr_modules import queue_ssot_view as _qsv
    except Exception as exc:
        res["error"] = "queue_ssot_view import: %s" % type(exc).__name__
        return res
    root = pathlib.Path(queue_root) if queue_root else pathlib.Path(os.path.expanduser("~/.hermes/local_queue/백로그_큐"))
    # 261229 OCCUPANCY_OWN_SIGNAL_V1: 유령 판정 신호도 회수 정본 own_signal_ts 하나로.
    # 선점·심박 머리말과 본인 심박 파일까지 세고, 남의 댓글·파일 mtime 은 세지 않는다.
    # 롤백 OCCUPANCY_OWN_SIGNAL_V1=0 → 옛 본문 줄+웨이크 판정.
    _qgh_occ = None
    if os.environ.get("OCCUPANCY_OWN_SIGNAL_V1", "1").strip() != "0":
        try:
            import queue_gate_helpers as _qgh_occ_mod
            _qgh_occ = _qgh_occ_mod
        except Exception:
            _qgh_occ = None
    procs = _ps_worker_procs()
    wakets = _wake_work_ts()
    for p in sorted((root / "진행중").rglob("*.md")):
        if ".bak" in p.name or p.name.startswith("."):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            head = txt[:4000]
            holder = p.parent.name if p.parent.name != "진행중" else ""
            if not _qsv.lease_is_active(head, mtime=p.stat().st_mtime, now=now_ts, ttl_sec=1800, holder=holder):
                continue

            def _g(k):
                m = re.search(r"(?m)^" + k + r":\s*(.*)$", head)
                return m.group(1).strip().strip('"') if m else ""

            who = (_g("claimed_by") or _g("leased_by") or holder).strip().lower()
            ev = 0.0
            try:
                ev = max(ev, float(_qsv._own_signal_ts(head, {who, holder.lower()}) or 0))
            except Exception:
                pass
            if _qgh_occ is not None:
                try:
                    ev = max(ev, float(_qgh_occ.own_signal_ts(txt) or 0.0), wakets.get(who, 0.0))
                except Exception:
                    ev = max(ev, wakets.get(who, 0.0))
            else:
                ev = max(ev, _own_progress_ts(txt, who), wakets.get(who, 0.0))
            if procs.get(who):
                v = "process"
            elif ev and (now_ts - ev) <= REALITY_WINDOW_SEC:
                v = "signal"
            elif _ghost_ttl_align_on() and ev and (now_ts - ev) <= REALITY_LEASE_TTL_SEC:
                v = "signal"
            else:
                v = "ghost"
            row = {"id": _g("id") or p.stem[:60], "who": who, "folder": holder or "(root)",
                   "lease_until": _g("lease_until"), "verdict": v, "process": procs.get(who, []),
                   "last_own_signal": _fmt_ts(ev) if ev else "",
                   "own_signal_age_min": round((now_ts - ev) / 60.0, 1) if ev else None,
                   "mtime_age_min": round((now_ts - p.stat().st_mtime) / 60.0, 1)}
            res["leases"].append(row)
            if v == "ghost":
                res["ghost"].append(row)
            elif v == "process":
                res["process_alive"] += 1
            else:
                res["signal_alive"] += 1
        except Exception:
            continue
    res["official_active"] = len(res["leases"])
    try:
        import worker_verdict as _wv
        held = {r["who"] for r in res["leases"]}
        wdir = pathlib.Path(os.path.expanduser("~/.hermes/worker_status"))
        for p in sorted(wdir.glob("*.json")):
            if ".bak" in p.name:
                continue
            w = p.stem
            if w in ("coord_duty", "stale_ticket_watch"):
                continue
            try:
                if _wv.judge(w).get("assignable") and w not in held and not procs.get(w):
                    res["idle_workers"].append(w)
            except Exception:
                continue
    except Exception:
        pass
    if res["official_active"] == 0:
        res["verdict"] = "FREE"
    elif res["ghost"]:
        res["verdict"] = "FAKE_SATURATION"
    else:
        res["verdict"] = "REAL"
    if persist:
        try:
            REALITY_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = "%s.tmp.%d" % (REALITY_FILE, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=1)
            os.replace(tmp, REALITY_FILE)
        except Exception:
            _ = None  # 261229-620: 현황 파일 저장 실패 — 다음 회차에 다시 기록
    return res


def _reality_line(r):
    return "실측 점유: 공식 활성 %d (프로세스 %d·신호 %d·가짜점유 %d) · 유휴 배정가능 %d · 판정 %s" % (
        int(r.get("official_active") or 0), int(r.get("process_alive") or 0), int(r.get("signal_alive") or 0),
        len(r.get("ghost") or []), len(r.get("idle_workers") or []), r.get("verdict"))


def auto_tick(queue_root=None, now=None, load_info=None, log_fn=None, dry_run=False):
    """조건부 자동 부스터 1회 판정(히스테리시스 + 수동 우선).

    ON : load_gate 통과 & load1<=2.0 & d_state<=1 & 비겹침 실행가능 그룹>=20 → 전체:2
    OFF: 그룹<=10 또는 load1>=3.5 또는 d_state>=2 또는 load_gate 차단 → 전체:1
    상태가 실제로 바뀔 때만 #부스터에 1줄 info 기록(중복 발송 금지).
    """
    now_ts = time.time() if now is None else float(now)
    s = load()
    log_msgs = []

    def _emit(msg):
        log_msgs.append(msg)
        if dry_run:
            return
        try:
            if log_fn is not None:
                log_fn(msg)
            else:
                _bus_info(msg)
        except Exception:
            pass

    # 수동 timed 설정 만료 → 전체:1 복귀
    mu = float(s.get("manual_until_ts") or 0)
    if (s.get("mode") == "manual" and mu > 0 and now_ts >= mu
            and any(v > 1 for v in s["limits"].values())):
        prev_until = s.get("manual_until") or _fmt_ts(mu)
        if not dry_run:
            set_limits(["*"], 1, by="auto_tick", note="수동 시험 만료", mode="manual")
            s2 = load()
            s2["manual_until_ts"] = 0.0
            s2["manual_until"] = ""
            save(s2)
            s = load()
        else:
            s["manual_until_ts"] = 0.0
            s["manual_until"] = ""
        _emit(f"부스터 수동 시험 만료({prev_until}) → 전체:1 복귀")

    mode = s.get("mode", "manual")
    any_on = any(v > 1 for v in s["limits"].values())
    mo_until = float(s.get("manual_off_until_ts") or 0)
    manual_until = float(s.get("manual_until_ts") or 0)

    if mode == "manual" and (any_on or manual_until > now_ts or mo_until > now_ts):
        if any_on:
            detail = "수동 설정 유지"
        elif mo_until > now_ts:
            detail = "수동 종료 쿨다운(%s까지)" % _fmt_ts(mo_until)
        else:
            detail = "수동 시험 중"
        return {"ok": True, "action": "skip_manual", "changed": False,
                "state": "manual", "detail": detail, "logs": log_msgs}

    q = count_executable_groups(queue_root=queue_root, now_ts=now_ts)
    if q is None:
        return {"ok": False, "action": "error", "changed": False, "state": "unknown",
                "detail": "queue_board 판정 불가", "logs": log_msgs}
    groups = int(q.get("groups", 0))
    info = load_info if isinstance(load_info, dict) else _load_info()
    fc = fail_closed_enabled()
    unknown = str(info.get("state") or "").upper() == GATE_UNKNOWN or (
        fc and ("allowed" not in info or info.get("load1") is None or info.get("d_state") is None))
    if unknown:
        reason_u = str(info.get("reason") or "UNKNOWN:부하/게이트 조회 실패")
        detail_u = "UNKNOWN → 추가 슬롯 HOLD(기본 1슬롯 유지; %s)" % reason_u
        if any_on:
            if not dry_run:
                set_limits(["*"], 1, by="auto_tick", note="UNKNOWN HOLD (%s)" % reason_u, mode="auto")
                s3 = load()
                s3["auto_last"] = {"at": _fmt_ts(now_ts), "action": "hold",
                                   "reason": reason_u, "metrics": detail_u}
                save(s3)
            _emit("부스터 UNKNOWN → 추가 슬롯 HOLD(전체:1) (%s)" % reason_u)
            return {"ok": True, "action": "hold", "changed": True, "state": GATE_UNKNOWN,
                    "reason": reason_u, "detail": detail_u, "logs": log_msgs}
        return {"ok": True, "action": "noop", "changed": False, "state": GATE_UNKNOWN,
                "reason": reason_u, "detail": detail_u, "logs": log_msgs}
    allowed = bool(info.get("allowed", True))
    try:
        l1 = float(info.get("load1", 0.0))
    except Exception:
        l1 = 0.0
    try:
        d = int(info.get("d_state", 0))
    except Exception:
        d = 0
    summary = "그룹 %d건·load1 %.2f·D %d·gate %s" % (
        groups, l1, d, "통과" if allowed else "차단")

    if any_on:
        off_reason = ""
        if not allowed:
            off_reason = "load_gate 차단"
        elif l1 >= AUTO_LOAD_OFF:
            off_reason = "load1 %.2f>=%.1f" % (l1, AUTO_LOAD_OFF)
        elif d >= AUTO_D_OFF:
            off_reason = "d_state %d>=%d" % (d, AUTO_D_OFF)
        elif groups <= AUTO_OFF_GROUPS:
            off_reason = "실행가능 그룹 %d건<=%d" % (groups, AUTO_OFF_GROUPS)
        if not off_reason:
            return {"ok": True, "action": "noop", "changed": False, "state": "on",
                    "detail": summary, "logs": log_msgs}
        if not dry_run:
            set_limits(["*"], 1, by="auto_tick", note="자동 OFF (%s)" % off_reason, mode="auto")
            s3 = load()
            s3["auto_last"] = {"at": _fmt_ts(now_ts), "action": "off",
                               "reason": off_reason, "metrics": summary}
            save(s3)
        _emit("부스터 자동 OFF → 전체:1 (사유: %s; %s)" % (off_reason, summary))
        return {"ok": True, "action": "off", "changed": True, "state": "off",
                "reason": off_reason, "detail": summary, "logs": log_msgs}

    need = []
    if not allowed:
        need.append("load_gate 차단")
    if l1 > AUTO_LOAD_ON:
        need.append("load1 %.2f>%.1f" % (l1, AUTO_LOAD_ON))
    if d > AUTO_D_ON:
        need.append("d_state %d>%d" % (d, AUTO_D_ON))
    if groups < AUTO_ON_GROUPS:
        need.append("그룹 %d건<%d" % (groups, AUTO_ON_GROUPS))
    if need:
        return {"ok": True, "action": "noop", "changed": False, "state": "off",
                "detail": summary + " (" + ", ".join(need) + ")", "logs": log_msgs}
    if not dry_run:
        set_limits(["*"], AUTO_ON_SLOTS, by="auto_tick", note="자동 ON (%s)" % summary, mode="auto")
        s4 = load()
        s4["auto_last"] = {"at": _fmt_ts(now_ts), "action": "on",
                           "reason": summary, "metrics": summary}
        save(s4)
    _emit("부스터 자동 ON → 전체:%d (%s)" % (AUTO_ON_SLOTS, summary))
    return {"ok": True, "action": "on", "changed": True, "state": "on",
            "detail": summary, "logs": log_msgs}


def main():
    argv = sys.argv[1:]
    cmd = argv[0] if argv else "status"

    def opt(name, default=""):
        if name in argv:
            i = argv.index(name)
            v = argv[i + 1] if i + 1 < len(argv) else ""
            del argv[i:i + 2]
            return v
        return default

    by = opt("--by", "")
    slots_s = opt("--slots", "")
    args = argv[1:]
    if cmd == "on":
        k = int(slots_s) if slots_s.isdigit() else MAX_PER_WORKER
        r = set_limits(["*"], k, by=by or "총괄팀", note="CLI on", mode="manual")
        print("부스터 켬, 상한", k, "→", r["limits"], "유효", {b: effective_slot_limit(b) for b in BASES})
    elif cmd == "off":
        set_limits(["*"], 1, by=by or "총괄팀", note="CLI off", mode="manual", manual_off=True)
        print("부스터 끔 (자동 재점화 2시간 쿨다운)")
    elif cmd == "effective":
        who = args[0] if args else ""
        eff = effective_slot_limit(who) if who else effective_slot_limit()
        print(json.dumps({"who": who or None, "effective_slot_limit": eff,
                          "load_gate_allowed": _load_gate_allowed()[0]}, ensure_ascii=False))
    elif cmd == "apply":
        text = " ".join(args)
        r = apply_message(text, by=by or "team_bus")
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r and r.get("ok") else 1
    elif cmd == "auto":
        r = auto_tick()
        print(json.dumps({k: r.get(k) for k in ("ok", "action", "changed", "state", "detail", "reason", "logs")},
                         ensure_ascii=False))
    elif cmd == "plan":
        s = load()
        q = SHARED / "백로그_큐"
        import sqlite3 as _sq
        _qdb = pathlib.Path.home() / ".hermes/state/queue.db"
        wait_cnt = 0
        if _qdb.exists():
            try:
                with _sq.connect(f"file:{_qdb}?mode=ro", uri=True, timeout=10) as _c:
                    wait_cnt = int(_c.execute("SELECT COUNT(*) FROM tickets WHERE status='대기'").fetchone()[0])
            except Exception:
                wait_cnt = 0
        busy = {d.name: len(list(d.glob("*.md"))) for d in (q / "진행중").iterdir() if d.is_dir()}
        print(_status_line(s))
        print(f"대기 {wait_cnt}건, 진행중 {sum(busy.values())}건")
        print(_reality_line(occupancy_reality(persist=False)))
    elif cmd == "reality":
        r = occupancy_reality()
        if "--json" in args:
            print(json.dumps(r, ensure_ascii=False))
        else:
            print(_reality_line(r))
            for g in r.get("ghost") or []:
                print("  가짜점유 %s | %s | lease=%s | 마지막 본인신호=%s" % (
                    g.get("id"), g.get("who"), g.get("lease_until") or "-", g.get("last_own_signal") or "없음"))
            if r.get("idle_workers"):
                print("  유휴 배정가능: " + ", ".join(r["idle_workers"]))
    else:
        s = load()
        print(_status_line(s))
        print("모드:", s.get("mode"), "| 수동종료쿨다운:", s.get("manual_off_until") or "-",
              "| 수동만료:", s.get("manual_until") or "-", "| 자동최근:", s.get("auto_last") or "-")
        print("기록:", s.get("history", [])[-3:])
        print(_reality_line(occupancy_reality(persist=False)))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
