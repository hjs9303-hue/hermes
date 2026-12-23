#!/usr/bin/env python3
"""야간 총력전(night_burner.py) — 매일 21:00~23:55 KST 당일 한도 100% 소진 배분.

설계 정본: ~/.hermes/data/gemini_replies/
  REPLY_ASK_2026-12-22_N100_기가팩토리_전면표준화_무중단컨베이어_심층자문.md §3-(2)
티켓: CORE-003 (project 협업관제_큐구조)

역할
- 21:00~23:54 : 남은 한도 안에서 고가치(투자·공부·품질) 티켓부터 부스터 슬롯 배분.
- 23:55~23:59 : 안전 정산 — 신규 투입 중단, 진행중만 마무리.
- 그 밖 시간    : 아무것도 하지 않음(빈 목록).

안전장치
- `NIGHT_BURNER_V1=0` 이면 전 기능 즉시 무력화(롤백 스위치).
- `load1 >= NIGHT_LOAD_MAX`(기본 7.5) 이면 신규 투입 0건 — 과부하 방지.
- 배분은 `remaining_quota`(남은 호출 한도)를 넘지 않는다.
- 이 모듈은 큐를 직접 건드리지 않는다. 배분안(list)만 돌려주고 실제 선점은
  기존 `queue_board.py claim` / `booster_control.py` 가 한다.

쓰는 법
  python3 night_burner.py --check                 # 지금 창/부하 상태 JSON
  python3 night_burner.py --tick --quota=40       # 대기 폴더 훑어 배분안 저장
  python3 night_burner.py --rank --quota=40 < cands.json
  python3 night_burner.py --selftest              # 합성 3건 검증
"""
import datetime
import glob
import json
import os
import re
import sys
import time

# N100 서버는 UTC 로 돈다. 설계 정본이 KST(21:00~23:55) 기준이므로
# 시스템 TZ 와 무관하게 KST 로 계산한다.
KST = datetime.timezone(datetime.timedelta(hours=9))

VALUE_WEIGHT = {
    "invest": 3.0,
    "study": 3.0,
    "quality": 2.5,
    "music": 2.0,
    "shift": 2.0,
    "core": 2.0,
    "misc": 1.0,
}

BURN_START_HM = 2100   # 21:00
BURN_END_HM = 2354     # 23:54 (마지막 배분 시각)
SETTLE_START_HM = 2355  # 23:55 안전 정산
SETTLE_END_HM = 2359


def _enabled() -> bool:
    return os.getenv("NIGHT_BURNER_V1", "1") == "1"


def kst_now() -> datetime.datetime:
    return datetime.datetime.now(KST)


def _now_hm(now_struct=None) -> int:
    """KST 기준 HHMM. now_struct 를 주면 그 시각을 그대로 쓴다(시험용)."""
    t = now_struct if now_struct is not None else kst_now()
    return t.hour * 100 + t.minute


def is_night_window(now_struct=None) -> bool:
    """21:00~23:55(정산 포함) 창인가."""
    hm = _now_hm(now_struct)
    return BURN_START_HM <= hm <= SETTLE_END_HM


def night_phase(now_struct=None) -> str:
    """off | burn | settle."""
    if not _enabled():
        return "off"
    hm = _now_hm(now_struct)
    if BURN_START_HM <= hm <= BURN_END_HM:
        return "burn"
    if SETTLE_START_HM <= hm <= SETTLE_END_HM:
        return "settle"
    return "off"


def domain_of(item: dict) -> str:
    """티켓 dict 에서 가치 영역을 고른다(도메인 → 프로젝트 → 태그 → 제목 순)."""
    dom = str(item.get("domain") or "").strip().lower()
    if dom in VALUE_WEIGHT:
        return dom
    hay = " ".join(
        str(item.get(k) or "")
        for k in ("project", "tags", "title", "id", "target_file")
    ).lower()
    for key, words in (
        ("invest", ("invest", "투자", "chart", "차트")),
        ("study", ("study", "공부", "교재", "수험")),
        ("quality", ("qa", "quality", "검수", "품질", "andon", "안돈")),
        ("music", ("music", "음악", "musewave")),
        ("shift", ("shift", "교번", "근무")),
        ("core", ("core", "큐구조", "queue", "conveyor", "컨베이어")),
    ):
        if any(w in hay for w in words):
            return key
    return "misc"


def _score(item: dict) -> float:
    """가치 가중치 ÷ 예상 호출 수 (한도 1단위당 가치)."""
    w = VALUE_WEIGHT.get(domain_of(item), 1.0)
    est = max(1, int(item.get("est_calls", 1) or 1))
    return w / est


def rank_night_tickets(candidates, remaining_quota, load1, now_struct=None):
    """21:00~23:54 남은 한도 대비 고가치 순 배분안. 정산/창 밖이면 빈 목록."""
    if not _enabled() or night_phase(now_struct) != "burn":
        return []
    try:
        remaining_quota = int(remaining_quota)
        load1 = float(load1)
    except (TypeError, ValueError):
        return []
    load_max = float(os.getenv("NIGHT_LOAD_MAX", "7.5") or 7.5)
    if remaining_quota <= 0 or load1 >= load_max:
        return []
    ranked = sorted(candidates or [], key=_score, reverse=True)
    picked, used = [], 0
    for item in ranked:
        cost = max(1, int(item.get("est_calls", 1) or 1))
        if used + cost > remaining_quota:
            continue
        picked.append(item)
        used += cost
    return picked


def settlement(now_struct=None) -> dict:
    """23:55 안전 정산 지시. 신규 투입 금지, 진행중만 마무리."""
    phase = night_phase(now_struct)
    return {
        "phase": phase,
        "stop_new": phase == "settle",
        "action": "정산: 신규 투입 중단, 진행중 티켓만 마무리" if phase == "settle" else "없음",
        "enabled": _enabled(),
    }


def status(load1=None) -> dict:
    if load1 is None:
        try:
            load1 = round(os.getloadavg()[0], 2)
        except OSError:
            load1 = None
    return {
        "enabled": _enabled(),
        "phase": night_phase(),
        "kst_now": kst_now().strftime("%Y-%m-%d %H:%M:%S"),
        "is_night_window": is_night_window(),
        "load1": load1,
        "load_max": float(os.getenv("NIGHT_LOAD_MAX", "7.5") or 7.5),
        "window": "21:00-23:54 burn / 23:55-23:59 settle (KST)",
        "settlement": settlement(),
    }


QUEUE_ROOT = os.environ.get("QUEUE_ROOT", "/home/fred9303/.hermes/local_queue/백로그_큐")
PLAN_FILE = os.path.expanduser("~/.hermes/state/night_burner_plan.json")
_META_RE = {
    k: re.compile(r"^" + k + r":[ \t]*(.*)$", re.M)
    for k in ("id", "owner", "ready", "priority", "prio", "status", "title",
              "tags", "project", "target_file", "files", "blocked_reason",
              "no_reclaim", "resume_after", "wait_human")
}


def _read_head(path, nbytes=2500):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(nbytes)
    except OSError:
        return ""


def _meta(head):
    out = {}
    for k, rx in _META_RE.items():
        m = rx.search(head)
        if m:
            out[k] = m.group(1).strip().strip('"').strip("'")
    return out


def collect_candidates(limit=200):
    """대기/ 폴더 머리말만 읽어 후보 목록. 파일 전문·큐보드 호출 없음."""
    cands = []
    for path in sorted(glob.glob(os.path.join(QUEUE_ROOT, "대기", "*.md")))[:limit]:
        d = _meta(_read_head(path))
        if not d.get("id"):
            continue
        if str(d.get("ready", "")).lower() not in ("true", "1", "yes", "y"):
            continue
        if d.get("blocked_reason") or d.get("no_reclaim") or d.get("wait_human"):
            continue
        d["domain"] = domain_of(d)
        d["est_calls"] = 1
        d["path"] = path
        cands.append(d)
    return cands


def tick(quota=None, write=True):
    """지금 상태로 배분안을 만들고(선택) 파일에 남긴다. 큐는 건드리지 않는다."""
    st = status()
    phase = st["phase"]
    plan = {
        "at": st["kst_now"],
        "phase": phase,
        "load1": st["load1"],
        "candidates_total": 0,
        "picked": [],
        "note": "",
    }
    if phase != "burn":
        plan["note"] = "야간 창(21:00~23:54 KST) 아님 — 배분 없음"
    else:
        cands = collect_candidates()
        plan["candidates_total"] = len(cands)
        q = quota if quota is not None else int(os.getenv("NIGHT_QUOTA", "40") or 40)
        picked = rank_night_tickets(cands, q, st["load1"])
        plan["picked"] = [
            {"id": c.get("id"), "domain": c.get("domain"),
             "title": (c.get("title") or "")[:80], "prio": c.get("prio") or c.get("priority")}
            for c in picked
        ]
        plan["note"] = f"한도 {q} 기준 {len(picked)}건 배분안"
    if write:
        os.makedirs(os.path.dirname(PLAN_FILE), exist_ok=True)
        tmp = PLAN_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=1)
        os.replace(tmp, PLAN_FILE)
    return plan


class _T:
    """시험용 시각 스텁(KST 시/분)."""

    def __init__(self, hour, minute):
        self.hour, self.minute = hour, minute


def _selftest() -> int:
    cases = []

    # 1) 창 밖(14:00) → 배분 0
    cands = [{"id": "A", "domain": "invest", "est_calls": 1}]
    got = rank_night_tickets(cands, 10, 1.0, _T(14, 0))
    cases.append(("창 밖 배분 0", got == [], got))

    # 2) 야간 + 고가치 우선: invest(3.0/1) > misc(1.0/1)
    cands = [
        {"id": "M", "domain": "misc", "est_calls": 1},
        {"id": "I", "domain": "invest", "est_calls": 1},
    ]
    got = rank_night_tickets(cands, 10, 1.0, _T(22, 0))
    cases.append(("야간 고가치 우선", [x["id"] for x in got] == ["I", "M"], [x["id"] for x in got]))

    # 3) 과부하(load1 8.0) → 0건 / 정산창(23:56) → 0건·stop_new
    over = rank_night_tickets(cands, 10, 8.0, _T(22, 0))
    st = settlement(_T(23, 56))
    cases.append(
        ("과부하 차단 + 23:55 정산", over == [] and st["stop_new"] is True and st["phase"] == "settle",
         {"overload": over, "settle": st})
    )

    ok = True
    for name, passed, detail in cases:
        print(("PASS" if passed else "FAIL"), name, "->", detail)
        ok = ok and passed
    print("selftest:", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv) -> int:
    args = set(argv[1:])
    if "--selftest" in args:
        return _selftest()
    if "--check" in args:
        print(json.dumps(status(), ensure_ascii=False))
        return 0
    if "--tick" in args:
        quota = None
        for a in argv[1:]:
            if a.startswith("--quota="):
                quota = int(a.split("=", 1)[1])
        print(json.dumps(tick(quota), ensure_ascii=False))
        return 0
    if "--rank" in args:
        quota = 40
        for a in argv[1:]:
            if a.startswith("--quota="):
                quota = int(a.split("=", 1)[1])
        raw = sys.stdin.read().strip()
        cands = json.loads(raw) if raw else []
        try:
            load1 = os.getloadavg()[0]
        except OSError:
            load1 = 0.0
        print(json.dumps(rank_night_tickets(cands, quota, load1), ensure_ascii=False))
        return 0
    print(__doc__.strip().splitlines()[0])
    print("usage: night_burner.py --check | --tick [--quota=N] | --rank [--quota=N] | --selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
