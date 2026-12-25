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
# 261221-N100-SVC-BOOSTER: 3슬롯 밴드 감속 + 45초 시차 (0 이면 즉시 OFF)
BOOSTER_3SLOT_V1 = int(os.environ.get("BOOSTER_3SLOT_V1", "1") or 1)
STAGGER_SEC = 45
BAND_SLOTS = {"NORMAL": 5, "HIGH": 3, "SURGE": 1, "NIGHT_IO": 2}
STAGGER_FILE = pathlib.Path(os.path.expanduser("~/.hermes/state/booster_stagger.json"))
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
        pass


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
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        if who:
            try:
                import load_thresholds as _lt
                if _lt.is_exempt_worker(who):
                    return True, {"exempt": True, "worker": who}
            except Exception:
                pass
        import load_gate as _lg
        g = _lg.check(persist=False)
        return bool(g.get("allowed", True)), g
    except Exception:
        return True, {}


def _load_info():
    """현재 부하·게이트 실측값(load1, d_state, allowed)."""
    allowed, g = _load_gate_allowed()
    g = g if isinstance(g, dict) else {}
    load1 = g.get("load1")
    if load1 is None:
        try:
            load1 = float(os.getloadavg()[1])  # 261224 GATEFIX: load5
        except Exception:
            load1 = 0.0
    d_state = g.get("d_state")
    if d_state is None:
        try:
            import load_gate as _lg
            d_state = _lg.d_state_count()
        except Exception:
            d_state = 0
    return {"allowed": bool(allowed), "load1": round(float(load1), 2),
            "d_state": int(d_state), "reason": str(g.get("reason") or "")}


def band_slot_cap():
    """load_state.json 밴드에 따른 지금 가동 가능 슬롯 수 (NORMAL 3 / HIGH 2 / SURGE 1)."""
    if not BOOSTER_3SLOT_V1:
        return MAX_PER_WORKER
    try:
        d = json.loads(pathlib.Path(os.path.expanduser("~/.hermes/state/load_state.json")).read_text(encoding="utf-8"))
        band = str(d.get("band") or "NORMAL").upper()
    except Exception:
        band = "NORMAL"
    return max(1, min(MAX_PER_WORKER, int(BAND_SLOTS.get(band, 3))))


def stagger_delay(who, now_ts=None):
    """같은 가족이 방금 깨어났으면 45초 간격을 맞추는 데 남은 초."""
    if not BOOSTER_3SLOT_V1:
        return 0
    base, _ = _split(who)
    if not base:
        return 0
    try:
        d = json.loads(STAGGER_FILE.read_text(encoding="utf-8")) if STAGGER_FILE.exists() else {}
    except Exception:
        d = {}
    last = float(d.get(base) or 0)
    t = time.time() if now_ts is None else now_ts
    if last and (t - last) < STAGGER_SEC:
        return int(STAGGER_SEC - (t - last)) + 1
    return 0


def stagger_mark(who, now_ts=None):
    base, _ = _split(who)
    if not base:
        return
    try:
        d = json.loads(STAGGER_FILE.read_text(encoding="utf-8")) if STAGGER_FILE.exists() else {}
        d[base] = time.time() if now_ts is None else now_ts
        STAGGER_FILE.parent.mkdir(parents=True, exist_ok=True)
        STAGGER_FILE.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


def effective_slot_limit(who=None, force=None):
    """지금 이 일꾼의 실제 병렬 슬롯 상한(1~5).
    부스터 OFF · 키링 가족 아님 · load_gate 차단 → 1."""
    s = load()
    if who is None:
        base = None
    else:
        base, _ = _split(who)
        if not base:
            return 1
    if not s.get("on"):
        return 1
    allowed = True
    if force is None:
        allowed, _g = _load_gate_allowed(base)
    else:
        allowed = bool(force)
    if not allowed:
        return 1
    if base is None:
        return max([1] + [int(v) for v in s["limits"].values()])
    lim = max(1, min(MAX_PER_WORKER, int(s.get("limits", {}).get(base, 1))))
    if BOOSTER_3SLOT_V1 and str(s.get("mode") or "").lower() != "manual":
        lim = min(lim, band_slot_cap())
    return lim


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
        return {"ok": True, "action": "status", "on": s["on"], "limits": s["limits"],
                "effective": {b: effective_slot_limit(b) for b in BASES},
                "load_gate_allowed": _load_gate_allowed()[0],
                "targets": [], "detail": _status_line(s)}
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


def _status_line(s):
    eff = {b: effective_slot_limit(b) for b in BASES}
    lg = _load_gate_allowed()[0]
    return "부스터 %s | 설정 %s | 유효(load_gate %s) %s" % (
        "켬" if s["on"] else "끔",
        " ".join("%s=%d" % (b, s["limits"][b]) for b in BASES),
        "통과" if lg else "차단→1",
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
    waiting = 0
    items = []
    for p in sorted(wait_dir.glob("*.md")):
        if ".bak" in p.name or p.name.startswith("."):
            continue
        waiting += 1
        try:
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
    groups = len({find(i) for i in range(n)})
    return {"waiting": waiting, "claimable": n, "groups": groups}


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
    else:
        s = load()
        print(_status_line(s))
        print("모드:", s.get("mode"), "| 수동종료쿨다운:", s.get("manual_off_until") or "-",
              "| 수동만료:", s.get("manual_until") or "-", "| 자동최근:", s.get("auto_last") or "-")
        print("기록:", s.get("history", [])[-3:])
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
