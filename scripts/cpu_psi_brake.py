#!/usr/bin/env python3
"""cpu_psi_brake.py — N100 CPU PSI 자동 브레이크 (읽기 전용 권고 · kill 0 · 0토큰)

목적
  - N100(3코어)이 바쁠 때 무거운 배치(백업·전수 스캔·대형 색인·전체 시험 등)를
    "지금은 미루세요"로 권고해 CPU PSI 폭주를 막는다.
  - 이 모듈은 아무 프로세스도 죽이지 않는다. 신호(signal)·os.kill·subprocess 호출 0.
    호출부가 should_defer() / evaluate() 결과를 보고 스스로 다음 틱으로 건너뛴다.

기본 꺼짐(롤백)
  - CPU_PSI_BRAKE_V1 미설정/0 → 브레이크 비활성(항상 allow, rc=0).
  - CPU_PSI_BRAKE_V1=1 일 때만 동작.

임계·지표 — 히스테리시스(261229-438)
  - /proc/pressure/cpu 의 some 줄에서 avg300(3분 평균)을 읽는다.
  - 진입: avg300 >= CPU_PSI_BRAKE_ENTER (기본 45.0%) 이면 defer_heavy.
  - 해제: avg300 <= CPU_PSI_BRAKE_RELEASE (기본 25.0%) 이고 브레이크를 켠 뒤
    CPU_PSI_BRAKE_HOLD_SEC (기본 600초=10분) 이상 지났을 때만 푼다.
    25 < avg300 < 45 구간(히스테리시스 밴드)에서는 켜져 있으면 그대로 유지한다.
  - CPU_PSI_BRAKE_THRESHOLD 는 옛 이름 — CPU_PSI_BRAKE_ENTER 가 없을 때 진입 임계로 쓴다.
  - CPU_PSI_BRAKE_AVG=avg10|avg60|avg300 로 지표 변경 가능(기본 avg300).
  - 경량 작업(heavy=False)은 절대 연기하지 않는다.
  - 다음 확인 간격은 Full Jitter(AWS): sleep = random(0, min(cap, base * 2**attempt)).
    브레이크 중 연속 확인 횟수(brake_ticks)를 상태 파일에 남기고 jitter_sec 를 돌려준다.
    CPU_PSI_BRAKE_JITTER_BASE(기본 300초) · CPU_PSI_BRAKE_JITTER_CAP(기본 1800초).

사용
  CLI
    python3 ~/.hermes/scripts/cpu_psi_brake.py --status [--json]   # 현재 PSI·판정(스위치 꺼져도 표시)
    python3 ~/.hermes/scripts/cpu_psi_brake.py --check  [--json]   # rc 0=진행 가능, rc 3=무거운 배치 연기 권고
    python3 ~/.hermes/scripts/cpu_psi_brake.py --selftest          # 합성 PSI 자체시험
  라이브러리
    import cpu_psi_brake as b
    defer, why = b.should_defer(heavy=True)   # (True, "CPU_PSI_BRAKE avg300=46.2>=45.0 ...") → 다음 틱으로
    info = b.evaluate()
    time.sleep(info["jitter_sec"])            # 브레이크 중이면 Full Jitter 간격으로 다시 확인

상태 기록(선택)
  - 스위치가 켜져 있고 판정을 했을 때 ~/.hermes/state/cpu_psi_brake_last.json 1곳에만
    마지막 판정(히스테리시스 기억: brake_since·brake_ticks 포함)을 원자적으로 남긴다.
    (CPU_PSI_BRAKE_STATE 로 경로 변경, CPU_PSI_BRAKE_NOSTATE=1 끄기)
"""
from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path

PSI_PATH = "/proc/pressure/cpu"
ENV_SWITCH = "CPU_PSI_BRAKE_V1"
ENV_THRESHOLD = "CPU_PSI_BRAKE_THRESHOLD"  # 옛 이름 — 진입 임계
ENV_ENTER = "CPU_PSI_BRAKE_ENTER"
ENV_RELEASE = "CPU_PSI_BRAKE_RELEASE"
ENV_HOLD = "CPU_PSI_BRAKE_HOLD_SEC"
ENV_JITTER_BASE = "CPU_PSI_BRAKE_JITTER_BASE"
ENV_JITTER_CAP = "CPU_PSI_BRAKE_JITTER_CAP"
ENV_AVG = "CPU_PSI_BRAKE_AVG"
DEFAULT_ENTER = 45.0
DEFAULT_RELEASE = 25.0
DEFAULT_HOLD_SEC = 600.0
DEFAULT_JITTER_BASE = 300.0
DEFAULT_JITTER_CAP = 1800.0
DEFAULT_THRESHOLD = DEFAULT_ENTER  # 옛 이름 호환
DEFAULT_AVG = "avg300"
STATE_DEFAULT = "~/.hermes/state/cpu_psi_brake_last.json"


def _env_float(name: str, default: float) -> float:
    try:
        raw = os.environ.get(name)
        if raw is None or str(raw).strip() == "":
            return float(default)
        return float(raw)
    except (TypeError, ValueError):
        return float(default)


def enabled() -> bool:
    """스위치: 기본 꺼짐(0). CPU_PSI_BRAKE_V1=1 일 때만 브레이크 동작."""
    return os.environ.get(ENV_SWITCH, "0").strip().lower() in ("1", "true", "on", "yes")


def enter_threshold() -> float:
    """진입 임계: CPU_PSI_BRAKE_ENTER → (없으면) 옛 CPU_PSI_BRAKE_THRESHOLD → 45.0."""
    for name in (ENV_ENTER, ENV_THRESHOLD):
        raw = os.environ.get(name)
        if raw is not None and str(raw).strip() != "":
            try:
                return float(raw)
            except (TypeError, ValueError):
                return DEFAULT_ENTER
    return DEFAULT_ENTER


def threshold() -> float:
    """옛 이름 — 진입 임계와 같다."""
    return enter_threshold()


def release_threshold() -> float:
    """해제 임계: 이 값 이하가 되고 최소 유지 시간이 지나야 브레이크를 푼다."""
    return _env_float(ENV_RELEASE, DEFAULT_RELEASE)


def hold_seconds() -> float:
    """브레이크 최소 유지 시간(초). 기본 600 = 10분."""
    return max(0.0, _env_float(ENV_HOLD, DEFAULT_HOLD_SEC))


def jitter_base() -> float:
    return max(0.0, _env_float(ENV_JITTER_BASE, DEFAULT_JITTER_BASE))


def jitter_cap() -> float:
    return max(0.0, _env_float(ENV_JITTER_CAP, DEFAULT_JITTER_CAP))


def full_jitter_delay(attempt: int = 0, *, base: float | None = None,
                      cap: float | None = None, rng=None) -> float:
    """AWS Full Jitter: sleep = random(0, min(cap, base * 2**attempt)) 초."""
    b = jitter_base() if base is None else float(base)
    c = jitter_cap() if cap is None else float(cap)
    try:
        a = max(0, int(attempt))
    except (TypeError, ValueError):
        a = 0
    hi = min(max(0.0, c), max(0.0, b) * (2 ** min(a, 30)))
    if hi <= 0:
        return 0.0
    return (rng or random).uniform(0.0, hi)


def metric_name() -> str:
    m = (os.environ.get(ENV_AVG, DEFAULT_AVG) or DEFAULT_AVG).strip()
    return m if m in ("avg10", "avg60", "avg300") else DEFAULT_AVG


def parse_psi(text: str) -> dict:
    """'/proc/pressure/cpu' 텍스트 → {'some': {'avg10':..,'avg60':..,'avg300':..,'total':..}, 'full': {...}}.
    값이 없거나 깨진 항목은 건너뛴다(예외 없음)."""
    out: dict = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if not parts or parts[0] not in ("some", "full"):
            continue
        row: dict = {}
        for tok in parts[1:]:
            if "=" not in tok:
                continue
            k, _, v = tok.partition("=")
            try:
                row[k] = float(v) if k != "total" else int(float(v))
            except ValueError:
                continue
        out[parts[0]] = row
    return out


def read_cpu_psi(path: str = PSI_PATH) -> dict | None:
    """현재 CPU PSI 파싱 결과. 파일이 없거나 못 읽으면 None(실패는 열린 쪽=진행 가능)."""
    try:
        with open(path, encoding="utf-8") as fh:
            d = parse_psi(fh.read())
        return d if d else None
    except OSError:
        return None


def _state_path() -> str:
    if os.environ.get("CPU_PSI_BRAKE_NOSTATE", "0").strip() == "1":
        return ""
    return os.path.expanduser(os.environ.get("CPU_PSI_BRAKE_STATE", STATE_DEFAULT))


def _read_state() -> dict:
    """직전 판정(히스테리시스 기억). 없거나 깨졌으면 빈 dict — 예외 없음."""
    p = _state_path()
    if not p:
        return {}
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _record(res: dict) -> None:
    """마지막 판정 1줄 원자 저장(실패 무해 · 상태 파일 1곳뿐)."""
    p = _state_path()
    if not p:
        return
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = "%s.tmp.%d" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(res, fh, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        pass


def evaluate(psi: dict | None = None, *, switch: bool | None = None,
             thr: float | None = None, metric: str | None = None,
             path: str = PSI_PATH,
             enter: float | None = None, release: float | None = None,
             hold_sec: float | None = None, now: float | None = None,
             prev: dict | None = None, rng=None) -> dict:
    """브레이크 판정(순수 계산 + 선택적 상태 기록).

    반환: {"switch","metric","value","threshold","enter","release","hold_sec","known",
           "brake","action","heavy_allowed","recommend","brake_since","brake_ticks",
           "jitter_sec","kill","ts"}
      action: "off"(스위치 꺼짐) · "unknown"(PSI 못 읽음→열린 쪽) · "defer_heavy" · "allow"

    히스테리시스(261229-438):
      - 꺼진 상태에서 avg >= enter(45) 이면 켠다(brake_since=now).
      - 켜진 상태에서는 avg <= release(25) 이고 brake_since 로부터 hold_sec(600초) 이상
        지났을 때만 푼다. 그 밖(25 < avg < 45 밴드, 또는 최소 유지 시간 미경과)은 유지.
      - prev 를 주면 상태 파일 대신 그 판정을 직전 상태로 쓴다(자체시험용).
      - thr 는 enter 의 옛 이름(둘 다 주면 enter 우선).
    """
    sw = enabled() if switch is None else bool(switch)
    ent_v = enter_threshold() if enter is None else float(enter)
    if enter is None and thr is not None:
        ent_v = float(thr)
    rel_v = release_threshold() if release is None else float(release)
    hold_v = hold_seconds() if hold_sec is None else max(0.0, float(hold_sec))
    met = metric_name() if metric is None else metric
    now_t = time.time() if now is None else float(now)
    if psi is None:
        psi = read_cpu_psi(path)
    val = None
    known = False
    if isinstance(psi, dict):
        some = psi.get("some") if isinstance(psi.get("some"), dict) else {}
        if met in some:
            try:
                val = float(some[met])
                known = True
            except (TypeError, ValueError):
                known = False
    res = {
        "switch": sw, "metric": met, "value": val, "threshold": ent_v,
        "enter": ent_v, "release": rel_v, "hold_sec": hold_v, "known": known,
        "brake": False, "action": "off", "heavy_allowed": True,
        "recommend": "브레이크 꺼짐(CPU_PSI_BRAKE_V1=0)",
        "brake_since": None, "brake_ticks": 0, "jitter_sec": 0.0,
        "kill": 0, "ts": int(now_t),
    }
    if not sw:
        return res
    if not known:
        res["action"] = "unknown"
        res["recommend"] = "CPU PSI 못 읽음(%s) — 열린 쪽으로 진행" % path
        _record(res)
        return res

    if prev is None:
        prev = _read_state()
    prev_active = bool(prev.get("brake")) and prev.get("switch") is not False
    since = prev.get("brake_since")
    try:
        since = float(since) if since is not None else None
    except (TypeError, ValueError):
        since = None
    try:
        ticks = int(prev.get("brake_ticks") or 0)
    except (TypeError, ValueError):
        ticks = 0
    if prev_active and since is None:
        since = now_t

    if prev_active:
        held = max(0.0, now_t - since)
        if val <= rel_v and held >= hold_v:
            res["action"] = "allow"
            res["recommend"] = (
                "CPU_PSI_BRAKE %s=%.2f<=%.1f · 유지 %.0f초>=%.0f초 — 브레이크 해제, 진행 가능"
                % (met, val, rel_v, held, hold_v))
        else:
            res["brake"] = True
            res["action"] = "defer_heavy"
            res["heavy_allowed"] = False
            res["brake_since"] = since
            ticks = ticks + 1
            res["brake_ticks"] = ticks
            res["jitter_sec"] = round(full_jitter_delay(ticks - 1, rng=rng), 3)
            if val <= rel_v:
                why = "최소 유지 %.0f초 중(%.0f초 경과) — 해제 보류" % (hold_v, held)
            else:
                why = "해제 임계 %.1f 초과(히스테리시스 밴드)" % rel_v
            res["recommend"] = (
                "CPU_PSI_BRAKE %s=%.2f — 유지: %s · 다음 확인 %.0f초 뒤(Full Jitter, 시도 %d)"
                % (met, val, why, res["jitter_sec"], ticks))
    else:
        if val >= ent_v:
            res["brake"] = True
            res["action"] = "defer_heavy"
            res["heavy_allowed"] = False
            res["brake_since"] = now_t
            res["brake_ticks"] = 1
            res["jitter_sec"] = round(full_jitter_delay(0, rng=rng), 3)
            res["recommend"] = (
                "CPU_PSI_BRAKE %s=%.2f>=%.1f — 무거운 배치는 다음 틱으로 연기 권고(경량 작업은 진행, kill 0)"
                % (met, val, ent_v))
        else:
            res["action"] = "allow"
            res["recommend"] = "CPU_PSI_BRAKE %s=%.2f<%.1f — 진행 가능" % (met, val, ent_v)
    _record(res)
    return res


def should_defer(heavy: bool = True, psi: dict | None = None, *, path: str = PSI_PATH) -> tuple[bool, str]:
    """호출부 1줄 가드: (연기할까?, 이유). 무거운 배치일 때만 연기한다.
    스위치 꺼짐·PSI 못 읽음 → (False, ...) 로 열린 쪽(작업이 멈추지 않게)."""
    if not heavy:
        return False, "경량 작업 — 브레이크 대상 아님"
    info = evaluate(psi, path=path)
    if info.get("brake"):
        return True, info.get("recommend") or "CPU_PSI_BRAKE"
    return False, info.get("recommend") or "allow"


def _selftest() -> int:
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and bool(cond)

    sample = ("some avg10=70.55 avg60=39.34 avg300=44.17 total=179696147793\n"
              "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n")
    p = parse_psi(sample)
    check("PSI some avg300=44.17 파싱", abs(p["some"]["avg300"] - 44.17) < 1e-6)
    check("PSI some avg10=70.55 파싱", abs(p["some"]["avg10"] - 70.55) < 1e-6)
    check("PSI full 줄 파싱", p["full"]["avg300"] == 0.0)
    check("깨진/빈 입력도 예외 0", parse_psi("garbage\nsome avg300=oops\n") == {"some": {}})
    check("빈 문자열 파싱 = {}", parse_psi("") == {})

    # 테스트 중 실제 상태 파일은 건드리지 않는다.
    os.environ["CPU_PSI_BRAKE_NOSTATE"] = "1"
    env_keys = (ENV_SWITCH, ENV_THRESHOLD, ENV_AVG, ENV_ENTER, ENV_RELEASE,
                ENV_HOLD, ENV_JITTER_BASE, ENV_JITTER_CAP)
    old_env = {k: os.environ.get(k) for k in env_keys}
    try:
        for k in env_keys:
            os.environ.pop(k, None)

        # 0) 기본값: 진입 45 · 해제 25 · 최소 유지 600초
        check("기본 진입 임계 45.0", enter_threshold() == 45.0)
        check("기본 해제 임계 25.0", release_threshold() == 25.0)
        check("기본 최소 유지 600초", hold_seconds() == 600.0)
        check("기본 스위치 꺼짐", enabled() is False)
        r0 = evaluate(p)
        check("스위치 꺼짐 → brake False·action off", r0["brake"] is False and r0["action"] == "off")
        check("스위치 꺼짐 → should_defer False", should_defer(heavy=True)[0] is False)

        # 1) 진입 45: 44.17(<45)은 이제 연기 아님, 45.0 이상만 연기
        os.environ[ENV_SWITCH] = "1"
        r1 = evaluate(p)
        check("avg300 44.17<45 → allow(진입 전)", r1["brake"] is False and r1["action"] == "allow")
        r1b = evaluate({"some": {"avg300": 45.0}})
        check("경계 45.0 → brake True(>=)", r1b["brake"] is True and r1b["action"] == "defer_heavy")
        check("진입 시 brake_since 기록", isinstance(r1b.get("brake_since"), float))
        check("진입 시 brake_ticks 1", r1b.get("brake_ticks") == 1)
        check("avg300 46.0 → brake True", evaluate({"some": {"avg300": 46.0}})["brake"] is True)
        check("무거운 작업 should_defer True(46)", should_defer(heavy=True, psi={"some": {"avg300": 46.0}})[0] is True)
        check("경량 작업(heavy=False)은 연기 안 함", should_defer(heavy=False, psi={"some": {"avg300": 46.0}})[0] is False)
        check("kill 0 표시", r1b.get("kill") == 0)

        # 2) 히스테리시스: 켜진 뒤 25<avg<45 밴드는 유지, <=25 도 10분 전엔 유지
        t0 = 1_000_000.0
        ra = evaluate({"some": {"avg300": 46.0}}, enter=45.0, release=25.0, hold_sec=600.0,
                      now=t0, prev={})
        check("진입: 46 → brake·brake_since=t0", ra["brake"] is True and ra["brake_since"] == t0)
        rb = evaluate({"some": {"avg300": 30.0}}, enter=45.0, release=25.0, hold_sec=600.0,
                      now=t0 + 700.0, prev=ra)
        check("밴드 30(25<30<45)·10분 지남 → 유지(brake True)", rb["brake"] is True and rb["action"] == "defer_heavy")
        check("유지 중 brake_since 그대로", rb["brake_since"] == t0)
        check("유지 중 brake_ticks 2", rb["brake_ticks"] == 2)
        rc = evaluate({"some": {"avg300": 24.0}}, enter=45.0, release=25.0, hold_sec=600.0,
                      now=t0 + 700.0, prev=rb)
        check("해제: 24<=25·10분 경과 → allow", rc["brake"] is False and rc["action"] == "allow")
        check("해제 뒤 brake_since 없음·ticks 0", rc["brake_since"] is None and rc["brake_ticks"] == 0)
        rd = evaluate({"some": {"avg300": 20.0}}, enter=45.0, release=25.0, hold_sec=600.0,
                      now=t0 + 300.0, prev=ra)
        check("최소 유지: <=25 여도 5분 경과 → 유지", rd["brake"] is True)
        re_ = evaluate({"some": {"avg300": 20.0}}, enter=45.0, release=25.0, hold_sec=600.0,
                       now=t0 + 600.0, prev=ra)
        check("최소 유지 600초 경과 + <=25 → 해제", re_["brake"] is False)
        rf = evaluate({"some": {"avg300": 44.9}}, enter=45.0, release=25.0, hold_sec=600.0,
                      now=t0 + 900.0, prev=rc)
        check("해제 뒤 44.9(<45) → 재진입 안 함(allow)", rf["brake"] is False)
        rg = evaluate({"some": {"avg300": 45.0}}, enter=45.0, release=25.0, hold_sec=600.0,
                      now=t0 + 900.0, prev=rc)
        check("해제 뒤 45.0 → 다시 진입", rg["brake"] is True and rg["brake_since"] == t0 + 900.0)
        # 최소 유지 0 이면 <=25 에서 바로 해제
        rh = evaluate({"some": {"avg300": 24.0}}, enter=45.0, release=25.0, hold_sec=0.0,
                      now=t0 + 1.0, prev=ra)
        check("최소 유지 0 → <=25 즉시 해제", rh["brake"] is False)

        # 3) Full Jitter: 0 <= delay <= min(cap, base*2**attempt), 상한은 지수로 커진다
        class _Rng:
            def __init__(self, v):
                self.v = v
            def uniform(self, a, b):
                self._hi = b
                return b if self.v is None else min(b, self.v)
        j0 = full_jitter_delay(0, base=300.0, cap=1800.0, rng=_Rng(None))
        j1 = full_jitter_delay(1, base=300.0, cap=1800.0, rng=_Rng(None))
        j3 = full_jitter_delay(3, base=300.0, cap=1800.0, rng=_Rng(None))
        check("jitter attempt0 상한 300", j0 == 300.0)
        check("jitter attempt1 상한 600", j1 == 600.0)
        check("jitter attempt3 상한 cap 1800", j3 == 1800.0)
        jr = full_jitter_delay(2, base=300.0, cap=1800.0, rng=_Rng(10.0))
        check("jitter 값은 0..상한 안", 0.0 <= jr <= 1200.0)
        check("jitter 상한 0 → 0", full_jitter_delay(0, base=0.0, cap=0.0) == 0.0)
        js = [full_jitter_delay(2, base=300.0, cap=1800.0) for _ in range(50)]
        check("jitter 무작위(0..1200, 모두 범위 안)", all(0.0 <= x <= 1200.0 for x in js) and len(set(js)) > 1)
        check("브레이크 판정에 jitter_sec 실림(0<=j<=300)", 0.0 <= ra.get("jitter_sec", -1) <= 300.0)
        check("유지 2번째 jitter 상한 600", 0.0 <= rb.get("jitter_sec", -1) <= 600.0)
        check("해제·허용 판정은 jitter_sec 0", rc.get("jitter_sec") == 0.0 and rf.get("jitter_sec") == 0.0)

        # 4) 지표·임계 override (옛 이름 포함)
        r3 = evaluate({"some": {"avg300": 20.0, "avg10": 55.0, "avg60": 30.0}}, thr=40.0, metric="avg10")
        check("metric=avg10 오버라이드 → 55>=40 brake True", r3["brake"] is True and r3["metric"] == "avg10")
        os.environ[ENV_THRESHOLD] = "25"
        r4 = evaluate({"some": {"avg300": 30.0}})
        check("옛 THRESHOLD=25 → 30>=25 brake True", r4["brake"] is True)
        os.environ[ENV_ENTER] = "50"
        r4b = evaluate({"some": {"avg300": 46.0}})
        check("ENTER=50 이 THRESHOLD=25 보다 우선 → 46<50 allow", r4b["brake"] is False)
        os.environ.pop(ENV_ENTER, None)
        os.environ.pop(ENV_THRESHOLD, None)
        os.environ[ENV_RELEASE] = "20"
        check("RELEASE=20 override", release_threshold() == 20.0)
        os.environ.pop(ENV_RELEASE, None)
        os.environ[ENV_HOLD] = "60"
        check("HOLD=60 override", hold_seconds() == 60.0)
        os.environ.pop(ENV_HOLD, None)

        # 5) 읽기 실패/미지원 → 열린 쪽(브레이크 아님)
        r5 = evaluate({"bad": 1})
        check("PSI 미지원 → brake False·action unknown", r5["brake"] is False and r5["action"] == "unknown")
        check("PSI 미지원 → should_defer False", evaluate({"bad": 1})["brake"] is False)
        # 6) 롤백 ENV=0
        os.environ[ENV_SWITCH] = "0"
        check("롤백 CPU_PSI_BRAKE_V1=0 → brake False", evaluate({"some": {"avg300": 99.0}})["brake"] is False)
        os.environ[ENV_SWITCH] = "1"
        # 7) read_cpu_psi 실제 경로(환경에 파일이 있으면 파싱, 없으면 None 무해)
        rp = read_cpu_psi()
        check("read_cpu_psi() None 또는 some 포함", rp is None or "some" in rp)
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        os.environ.pop("CPU_PSI_BRAKE_NOSTATE", None)

    # 8) kill 0 정적 확인(AST): 이 파일은 signal·os.kill·subprocess 를 실제로 쓰지 않는다.
    try:
        import ast as _ast
        src = Path(__file__).read_text(encoding="utf-8")
        tree = _ast.parse(src)
        bad_imports, bad_calls = [], []
        for n in _ast.walk(tree):
            if isinstance(n, _ast.Import):
                for a in n.names:
                    if a.name.split(".")[0] in ("signal", "subprocess"):
                        bad_imports.append(a.name)
            elif isinstance(n, _ast.ImportFrom) and (n.module or "").split(".")[0] in ("signal", "subprocess"):
                bad_imports.append(n.module)
            elif isinstance(n, _ast.Attribute) and n.attr in ("kill", "killpg") and isinstance(n.value, _ast.Name) and n.value.id == "os":
                bad_calls.append("os." + n.attr)
        check("소스에 os.kill 없음(kill 0)", not bad_calls)
        check("소스에 subprocess import 없음", "subprocess" not in [b.split(".")[0] for b in bad_imports])
        check("소스에 signal import 없음", "signal" not in [b.split(".")[0] for b in bad_imports])
    except SyntaxError:
        check("소스 파싱 가능", False)

    print("CPU_PSI_BRAKE_SELFTEST " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="CPU PSI 자동 브레이크(읽기 전용 권고 · kill 0)")
    ap.add_argument("--status", action="store_true", help="현재 PSI·판정 표시(스위치와 무관하게 읽음)")
    ap.add_argument("--check", action="store_true", help="브레이크 판정: rc 0=진행, rc 3=무거운 배치 연기 권고")
    ap.add_argument("--selftest", action="store_true", help="합성 PSI 자체시험")
    ap.add_argument("--json", action="store_true", help="한 줄 JSON 출력")
    args = ap.parse_args()
    if args.selftest:
        return _selftest()
    if args.status or args.check:
        info = evaluate()
        if args.json:
            print(json.dumps(info, ensure_ascii=False, separators=(",", ":")))
        else:
            print(info["recommend"])
        if args.check and info.get("brake"):
            return 3
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
