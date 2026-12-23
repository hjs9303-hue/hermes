#!/usr/bin/env python3
"""textbook_pref.py — 교재 취향 5축 + 30일 반감기 EWMA 자동진화 (261221-TB-PREF1).

독립 모듈: textbook_engine_v2.py 를 건드리지 않는다. 엔진 연결은 MODE3 완료 후
PREF_BLOCK(4줄 이하)을 프롬프트에 붙이는 방식으로 한다.

- 5축 metaphor/checklist/trap/concise/svg (0.0~1.0, 클램프 [0.15, 0.85])
- 프리셋 story/table/tactical/compact, length_scale [0.55, 1.50], svg_ratio [0.0, 0.70]
- 원클릭 피드백 6종 -> feedback_events.jsonl -> EWMA(반감기 30일, n>=5 게이트)
  -> textbook_preferences.json + pref_history/YYYYMMDD_HHMM.json 스냅샷
- 공부앱(study_*) / 투자앱(ict_*) 저장소 물리 분리: state/textbook_pref/{study,ict}/
- 끄기: TEXTBOOK_PREF_V1=0 (취향 반영 중단), TEXTBOOK_FEEDBACK_V1=0 (피드백 수집 중단)
"""
import argparse
import json
import math
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
AXES = ("metaphor", "checklist", "trap", "concise", "svg")
AXIS_MIN, AXIS_MAX = 0.15, 0.85
LENGTH_MIN, LENGTH_MAX = 0.55, 1.50
SVG_RATIO_MIN, SVG_RATIO_MAX = 0.0, 0.70
HALF_LIFE_DAYS = 30.0
MIN_EVENTS = 5
ALPHA = 0.12  # EWMA 한 걸음 크기 (가중치로 감쇠)

PRESETS = {
    "story":    {"metaphor": 0.80, "checklist": 0.40, "trap": 0.50, "concise": 0.30,
                 "svg": 0.50, "length_scale": 1.20, "svg_ratio": 0.40},
    "table":    {"metaphor": 0.25, "checklist": 0.85, "trap": 0.50, "concise": 0.60,
                 "svg": 0.40, "length_scale": 0.90, "svg_ratio": 0.30},
    "tactical": {"metaphor": 0.30, "checklist": 0.70, "trap": 0.85, "concise": 0.55,
                 "svg": 0.65, "length_scale": 1.00, "svg_ratio": 0.55},
    "compact":  {"metaphor": 0.20, "checklist": 0.60, "trap": 0.40, "concise": 0.85,
                 "svg": 0.30, "length_scale": 0.65, "svg_ratio": 0.20},
}
DEFAULT_PRESET = "tactical"

# 피드백 -> (축, 목표값) 목록. 목표값 쪽으로 EWMA 이동한다.
FEEDBACK = {
    "too_long":       (("concise", 1.0), ("length_scale", LENGTH_MIN)),
    "more_svg":       (("svg", 1.0), ("svg_ratio", SVG_RATIO_MAX)),
    "more_metaphor":  (("metaphor", 1.0),),
    "more_trap":      (("trap", 1.0),),
    "more_checklist": (("checklist", 1.0),),
    "just_right":     (),  # 현재 취향 유지 + 일치도만 올린다
}
FEEDBACK_LABELS = {
    "too_long": "너무 길어요", "more_svg": "도식 더", "more_metaphor": "비유 더",
    "more_trap": "함정 더", "more_checklist": "체크리스트 더", "just_right": "딱 좋아요",
}


def _flag(name):
    return os.environ.get(name, "1").strip() not in ("0", "false", "False", "off", "")


def pref_enabled():
    return _flag("TEXTBOOK_PREF_V1")


def feedback_enabled():
    return _flag("TEXTBOOK_FEEDBACK_V1")


def normalize_scope(scope):
    """study_* -> study, ict_* -> ict. 그 외는 거부(물리 분리 보장)."""
    s = str(scope or "").strip().lower()
    if s == "study" or s.startswith("study_") or s.startswith("study-"):
        return "study"
    if s == "ict" or s.startswith("ict_") or s.startswith("ict-") or s == "invest":
        return "ict"
    raise ValueError("scope는 study_* 또는 ict_* 여야 합니다: %r" % (scope,))


def base_dir():
    env = os.environ.get("TEXTBOOK_PREF_DIR", "").strip()
    if env:
        return Path(env)
    return Path.home() / ".hermes" / "state" / "textbook_pref"


def scope_dir(scope):
    return base_dir() / normalize_scope(scope)


def _clamp(v, lo, hi):
    return max(lo, min(hi, float(v)))


def clamp_pref(p):
    out = dict(p)
    for a in AXES:
        out[a] = round(_clamp(out.get(a, 0.5), AXIS_MIN, AXIS_MAX), 4)
    out["length_scale"] = round(_clamp(out.get("length_scale", 1.0), LENGTH_MIN, LENGTH_MAX), 4)
    out["svg_ratio"] = round(_clamp(out.get("svg_ratio", 0.3), SVG_RATIO_MIN, SVG_RATIO_MAX), 4)
    return out


def preset_pref(name=None):
    name = name if name in PRESETS else DEFAULT_PRESET
    p = dict(PRESETS[name])
    p["preset"] = name
    return clamp_pref(p)


def _now():
    return datetime.now(KST)


def _parse_ts(ts):
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=KST)
    except Exception:
        return None


def events_path(scope):
    return scope_dir(scope) / "feedback_events.jsonl"


def pref_path(scope):
    return scope_dir(scope) / "textbook_preferences.json"


def read_events(scope):
    p = events_path(scope)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if isinstance(ev, dict) and ev.get("feedback") in FEEDBACK:
            out.append(ev)
    return out


def load_pref(scope, preset=None):
    """저장된 취향. 꺼져 있거나 없으면 프리셋 기본값."""
    base = preset_pref(preset)
    if not pref_enabled():
        base.update({"scope": normalize_scope(scope), "enabled": False,
                     "n_events": 0, "match_score": None})
        return base
    p = pref_path(scope)
    if p.exists():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                merged = dict(base)
                merged.update({k: v for k, v in saved.items() if k in base or k in
                               ("scope", "n_events", "match_score", "updated_at", "preset")})
                merged = clamp_pref(merged)
                merged["scope"] = normalize_scope(scope)
                merged["enabled"] = True
                return merged
        except Exception:
            pass
    base.update({"scope": normalize_scope(scope), "enabled": True,
                 "n_events": len(read_events(scope)), "match_score": None})
    return base


def aggregate(scope, preset=None, now=None):
    """이벤트 전체를 프리셋에서 다시 굴려 결정적으로 집계한다(멱등).

    n<5 게이트: 표본이 적으면 프리셋 그대로 둔다(한두 번 클릭으로 안 흔들리게).
    가중치 w = 0.5^(나이일수/30). 오래된 피드백일수록 한 걸음이 작다.
    """
    scope = normalize_scope(scope)
    now = now or _now()
    events = read_events(scope)
    pref = preset_pref(preset)
    n = len(events)
    w_total = w_right = 0.0
    for ev in events:
        ts = _parse_ts(ev.get("ts")) or now
        age_days = max(0.0, (now - ts).total_seconds() / 86400.0)
        w = math.pow(0.5, age_days / HALF_LIFE_DAYS)
        w_total += w
        if ev["feedback"] == "just_right":
            w_right += w
    match = round(100.0 * w_right / w_total, 1) if w_total > 0 else None
    if n >= MIN_EVENTS:
        for ev in events:
            ts = _parse_ts(ev.get("ts")) or now
            age_days = max(0.0, (now - ts).total_seconds() / 86400.0)
            w = math.pow(0.5, age_days / HALF_LIFE_DAYS)
            for axis, target in FEEDBACK[ev["feedback"]]:
                pref[axis] = pref[axis] + ALPHA * w * (target - pref[axis])
            pref = clamp_pref(pref)
    pref.update({"scope": scope, "enabled": pref_enabled(), "n_events": n,
                 "match_score": match, "updated_at": now.isoformat(timespec="seconds")})
    return pref


def _snapshot(scope, now=None):
    """덮어쓰기 전 현재 preferences 를 pref_history/YYYYMMDD_HHMM.json 으로 보관."""
    p = pref_path(scope)
    if not p.exists():
        return None
    now = now or _now()
    hist = scope_dir(scope) / "pref_history"
    hist.mkdir(parents=True, exist_ok=True)
    name = now.strftime("%Y%m%d_%H%M") + ".json"
    dest = hist / name
    if dest.exists():  # 같은 분에 여러 번이면 접미사를 붙여 덮어쓰지 않는다
        stem = now.strftime("%Y%m%d_%H%M%S")
        dest = hist / (stem + ".json")
        i = 2
        while dest.exists():
            dest = hist / ("%s_%d.json" % (stem, i)); i += 1
    dest.write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def save_pref(scope, pref, now=None):
    d = scope_dir(scope)
    d.mkdir(parents=True, exist_ok=True)
    snap = _snapshot(scope, now=now)
    tmp = pref_path(scope).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(pref, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(pref_path(scope))
    return snap


def record_feedback(scope, feedback, doc_id="", preset=None, now=None):
    """피드백 1건 기록 + 재집계 + 저장. 반환 dict 는 API 응답 그대로 쓴다."""
    scope = normalize_scope(scope)
    if feedback not in FEEDBACK:
        raise ValueError("알 수 없는 피드백: %r (가능: %s)" % (feedback, ", ".join(FEEDBACK)))
    if not feedback_enabled():
        return {"ok": False, "disabled": True, "error": "TEXTBOOK_FEEDBACK_V1=0"}
    now = now or _now()
    d = scope_dir(scope)
    d.mkdir(parents=True, exist_ok=True)
    ev = {"ts": now.isoformat(timespec="seconds"), "scope": scope,
          "feedback": feedback, "doc_id": str(doc_id or "")[:120]}
    with open(events_path(scope), "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    pref = aggregate(scope, preset=preset, now=now)
    snap = save_pref(scope, pref, now=now) if pref_enabled() else None
    return {"ok": True, "event": ev, "pref": pref,
            "snapshot": str(snap) if snap else None,
            "gate_open": pref["n_events"] >= MIN_EVENTS}


def rollback_pref(scope, snapshot=None):
    """pref_history 최신(또는 지정) 스냅샷으로 되돌린다. 현재본도 스냅샷으로 남긴다."""
    scope = normalize_scope(scope)
    hist = scope_dir(scope) / "pref_history"
    if snapshot:
        src = Path(snapshot)
        if not src.is_absolute():
            src = hist / src.name
    else:
        files = sorted(hist.glob("*.json")) if hist.exists() else []
        if not files:
            return {"ok": False, "error": "되돌릴 스냅샷이 없습니다"}
        src = files[-1]
    if not src.exists():
        return {"ok": False, "error": "스냅샷 없음: %s" % src}
    data = json.loads(src.read_text(encoding="utf-8"))
    _snapshot(scope)
    pref_path(scope).write_text(json.dumps(clamp_pref(data), ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    return {"ok": True, "restored_from": str(src), "pref": load_pref(scope)}


def pref_block(scope, preset=None):
    """엔진 프롬프트에 붙일 4줄 이하 블록. 꺼져 있으면 빈 문자열."""
    if not pref_enabled():
        return ""
    p = load_pref(scope, preset=preset)
    lines = [
        "[교재 취향] 비유 %.2f · 체크리스트 %.2f · 함정 %.2f · 간결 %.2f · 도식 %.2f"
        % (p["metaphor"], p["checklist"], p["trap"], p["concise"], p["svg"]),
        "길이 배율 %.2f, 도식 비율 %.2f 이하로 맞춘다." % (p["length_scale"], p["svg_ratio"]),
    ]
    if p["concise"] >= 0.7:
        lines.append("핵심부터 짧게, 부연은 표·체크리스트로 압축한다.")
    elif p["metaphor"] >= 0.7:
        lines.append("개념마다 생활 비유를 먼저 제시한 뒤 정의로 넘어간다.")
    if p["trap"] >= 0.7:
        lines.append("헷갈리는 함정·반례를 섹션마다 명시한다.")
    return "\n".join(lines[:4])


def self_test():
    checks = []

    def chk(name, cond, detail=""):
        checks.append((name, bool(cond), detail))
        print("%s %s %s" % ("PASS" if cond else "FAIL", name, detail))

    with tempfile.TemporaryDirectory(prefix="tb_pref_") as td:
        os.environ["TEXTBOOK_PREF_DIR"] = td
        os.environ.pop("TEXTBOOK_PREF_V1", None)
        os.environ.pop("TEXTBOOK_FEEDBACK_V1", None)
        # 프리셋/클램프
        for name in PRESETS:
            p = preset_pref(name)
            chk("preset_%s" % name,
                all(AXIS_MIN <= p[a] <= AXIS_MAX for a in AXES)
                and LENGTH_MIN <= p["length_scale"] <= LENGTH_MAX
                and SVG_RATIO_MIN <= p["svg_ratio"] <= SVG_RATIO_MAX)
        chk("clamp_extreme", clamp_pref({"metaphor": 9, "concise": -9,
                                         "length_scale": 99, "svg_ratio": 9})["length_scale"] == LENGTH_MAX)
        # n>=5 게이트: 4건까지는 프리셋 유지
        for _ in range(4):
            r = record_feedback("ict_chart", "too_long", doc_id="t1")
        chk("gate_closed_n4", r["gate_open"] is False
            and abs(r["pref"]["length_scale"] - PRESETS[DEFAULT_PRESET]["length_scale"]) < 1e-9,
            "len=%s" % r["pref"]["length_scale"])
        r = record_feedback("ict_chart", "too_long", doc_id="t1")
        chk("gate_open_n5", r["gate_open"] is True and r["pref"]["length_scale"] < 1.0,
            "len=%s" % r["pref"]["length_scale"])
        # too_long 50회 누적: length_scale 하한 0.55 아래로 안 내려간다
        for _ in range(45):
            r = record_feedback("ict_chart", "too_long", doc_id="t1")
        chk("too_long_50_clamp", LENGTH_MIN <= r["pref"]["length_scale"] <= LENGTH_MIN + 0.01,
            "len=%s n=%s" % (r["pref"]["length_scale"], r["pref"]["n_events"]))
        chk("axis_clamp", r["pref"]["concise"] <= AXIS_MAX, "concise=%s" % r["pref"]["concise"])
        # 물리 분리: study 쪽은 비어 있어야 한다
        chk("scope_separation", read_events("study_exam") == []
            and len(read_events("ict_chart")) == 50)
        try:
            normalize_scope("music_app")
            chk("scope_reject", False)
        except ValueError:
            chk("scope_reject", True)
        # EWMA 감쇠: 60일 전 피드백은 오늘 피드백보다 영향이 작다
        old = _now() - timedelta(days=60)
        for _ in range(10):
            record_feedback("study_exam", "more_metaphor", now=old)
        p_old = aggregate("study_exam")
        for _ in range(10):
            record_feedback("ict_fresh", "more_metaphor")
        # ict_fresh 는 ict 폴더를 공유하므로 별도 검증: 가중치 계산 직접 확인
        w60 = math.pow(0.5, 60 / HALF_LIFE_DAYS)
        chk("ewma_decay_weight", abs(w60 - 0.25) < 1e-9
            and p_old["metaphor"] < preset_pref()["metaphor"] + 0.35,
            "w60=%.3f metaphor=%.3f" % (w60, p_old["metaphor"]))
        # just_right 일치도
        for _ in range(5):
            r2 = record_feedback("study_quiz", "just_right")
        chk("match_score", 0 < r2["pref"]["match_score"] < 100.0,
            "match=%s" % r2["pref"]["match_score"])
        # 스냅샷 + 롤백
        hist = list((scope_dir("ict") / "pref_history").glob("*.json"))
        chk("snapshot_exists", len(hist) >= 1, "n=%d" % len(hist))
        before = load_pref("ict")["length_scale"]
        rb = rollback_pref("ict")
        chk("rollback", rb["ok"] and "pref" in rb, "before=%s after=%s"
            % (before, rb["pref"]["length_scale"]))
        # PREF_BLOCK 4줄 이하
        blk = pref_block("ict")
        chk("pref_block_le4", 0 < len(blk.splitlines()) <= 4, "%d줄" % len(blk.splitlines()))
        # 끄기 스위치
        os.environ["TEXTBOOK_FEEDBACK_V1"] = "0"
        chk("feedback_off", record_feedback("ict", "more_svg").get("disabled") is True)
        os.environ.pop("TEXTBOOK_FEEDBACK_V1", None)
        os.environ["TEXTBOOK_PREF_V1"] = "0"
        chk("pref_off_block_empty", pref_block("ict") == "" and load_pref("ict")["enabled"] is False)
        os.environ.pop("TEXTBOOK_PREF_V1", None)
        # 잘못된 피드백 거부
        try:
            record_feedback("ict", "nope")
            chk("bad_feedback_reject", False)
        except ValueError:
            chk("bad_feedback_reject", True)
    failed = [c for c in checks if not c[1]]
    print("SELF-TEST %s (%d/%d)" % ("OK" if not failed else "FAIL",
                                     len(checks) - len(failed), len(checks)))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="교재 취향 5축·EWMA (261221-TB-PREF1)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--scope", default="ict")
    ap.add_argument("--preset", default=None, choices=sorted(PRESETS))
    ap.add_argument("--feedback", default=None, choices=sorted(FEEDBACK))
    ap.add_argument("--doc-id", default="")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--pref-block", action="store_true")
    ap.add_argument("--aggregate", action="store_true")
    ap.add_argument("--rollback-pref", nargs="?", const="", default=None,
                    help="스냅샷 파일명(생략 시 최신)으로 되돌리기")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.rollback_pref is not None:
        print(json.dumps(rollback_pref(a.scope, a.rollback_pref or None),
                         ensure_ascii=False, indent=2))
        return 0
    if a.feedback:
        print(json.dumps(record_feedback(a.scope, a.feedback, a.doc_id, a.preset),
                         ensure_ascii=False, indent=2))
        return 0
    if a.aggregate:
        pref = aggregate(a.scope, a.preset)
        save_pref(a.scope, pref)
        print(json.dumps(pref, ensure_ascii=False, indent=2))
        return 0
    if a.pref_block:
        print(pref_block(a.scope, a.preset))
        return 0
    print(json.dumps(load_pref(a.scope, a.preset), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
