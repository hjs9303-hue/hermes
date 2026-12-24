#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shift_3day_snapshot.py — 향후 3일 교번 스냅샷 (#31-7, 0토큰).

교번 아침 정본(dashboard/data/shift_morning.json)에서 오늘~모레 3일치를 뽑아
3줄 요약과 컨디션 권고를 만든다.

  • 쓰는 것
      1) state/shift_3day_brief.json                        … 기계 판독 정본
      2) services/runtime/dashboard/data/shift_3day_brief.md … 사람용 3줄 요약
      3) services/runtime/dashboard/shift_3day_brief.json   … health.html 이 읽는 서빙 거울
  • 읽는 것
      services/runtime/dashboard/data/shift_morning.json (읽기 전용)
  • 하지 않는 것
      교번 데이터·shift.html 수정 0건, 새 데몬 0개, 외부 호출 0건.
      역 이름·개인 이름·사번·DIA 번호는 넣지 않는다.

롤백: SHIFT_3DAY_V1=0 이면 아무 파일도 쓰지 않는다.

쓰는 법
  python3 shift_3day_snapshot.py                    # 오늘 기준 갱신
  python3 shift_3day_snapshot.py --now 2026-12-29T11:00:00+09:00
  python3 shift_3day_snapshot.py --dry-run
  python3 shift_3day_snapshot.py --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
HERMES = HOME / ".hermes"
DASHBOARD = HERMES / "services" / "runtime" / "dashboard"
SHIFT_JSON = DASHBOARD / "data" / "shift_morning.json"
STATE_PATH = HERMES / "state" / "shift_3day_brief.json"
MD_PATH = DASHBOARD / "data" / "shift_3day_brief.md"
WEB_MIRROR_PATH = DASHBOARD / "shift_3day_brief.json"
FLAG_ENV = "SHIFT_3DAY_V1"
PREFERRED_OFFICE = "gwangan"   # shift_rhythm_guard 와 같은 기본값
SCHEMA = "shift_3day_brief.v1"
DOWS = ("월", "화", "수", "목", "금", "토", "일")
RELS = ("오늘", "내일", "모레")

# type(+badge) → (mode, score, title, advice). health.html 의 같은 표와 짝을 이룬다.
MODES = {
    "recovery": (25, "야간 후 회복 모드", "수면과 스트레칭 우선 · 본운동은 내일로"),
    "prepare": (50, "야간 근무 전", "가벼운 스트레칭 5분 + 카페인 조절 · 고강도는 피하세요"),
    "maintain": (60, "주간 근무일", "출근 전 5분 교정 루틴 + 퇴근 후 가벼운 유산소"),
    "light": (65, "대기·여유일", "가벼운 유산소·코어 20분으로 컨디션 예열"),
    "high": (90, "휴무 고강도 추천", "근력 본운동 40~50분 도전하기 좋은 날"),
    "moderate": (75, "휴무 유산소 추천", "중강도 유산소 30분 + 스트레칭"),
}


def _flag_on() -> bool:
    return str(os.environ.get(FLAG_ENV, "1")).strip() != "0"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _load_shift(path) -> dict | None:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _choose_office(shift_data: dict):
    offices = shift_data.get("offices") if isinstance(shift_data, dict) else None
    if not isinstance(offices, dict) or not offices:
        return None, None
    if PREFERRED_OFFICE in offices:
        return PREFERRED_OFFICE, offices[PREFERRED_OFFICE]
    k = next(iter(offices))
    return k, offices[k]


def classify(entry: dict | None) -> str:
    """교번 항목 → 컨디션 모드 키."""
    if not isinstance(entry, dict):
        return "light"
    t = str(entry.get("type") or "")
    b = str(entry.get("badge") or "")
    if t == "rest":
        return "recovery"
    if t == "night":
        return "prepare"
    if t == "day":
        return "maintain"
    if t in ("standby", "d1", "d2"):
        return "light"
    if t == "off":
        return "moderate" if b == "휴2" else "high"
    return "light"


def type_label(entry: dict | None) -> str:
    """화면에 보여 줄 짧은 근무 이름(역 이름·DIA 번호 없음)."""
    if not isinstance(entry, dict):
        return "-"
    t = str(entry.get("type") or "")
    b = str(entry.get("badge") or "")
    if t == "rest":
        return "비번"
    if t == "night":
        return "야간"
    if t == "day":
        return "주간2" if b == "주2" else "주간"
    if t == "standby":
        return "대기"
    if t == "off":
        return "휴무2" if b == "휴2" else "휴무1"
    if t in ("d1", "d2"):
        return "대기"
    return str(entry.get("label") or "근무")


def build_brief(shift_data: dict, now_dt: datetime) -> dict:
    now_dt = now_dt.astimezone(KST)
    today = now_dt.date()
    office_key, office = _choose_office(shift_data)
    office = office if isinstance(office, dict) else {}
    days = office.get("days") if isinstance(office.get("days"), dict) else {}

    out_days = []
    lines = []
    for i in range(3):
        d = today + timedelta(days=i)
        ds = d.isoformat()
        e = days.get(ds)
        if not isinstance(e, dict):
            e = {}
        label = type_label(e)
        mode_key = classify(e)
        score, title, advice = MODES[mode_key]
        dow = DOWS[d.weekday()]
        rel = RELS[i]
        if e:
            summary = f"{rel}({dow} {d.month:02d}/{d.day:02d}) · {label} — 컨디션 {score}점 · {title}"
        else:
            summary = f"{rel}({dow} {d.month:02d}/{d.day:02d}) · 교번 정보 없음"
        lines.append(summary)
        out_days.append({
            "date": ds,
            "dow": dow,
            "rel": rel,
            "type": e.get("type"),
            "badge": e.get("badge"),
            "type_label": label,
            "start": e.get("start"),
            "end": e.get("end"),
            "leave_home": e.get("leave_home"),
            "mode": mode_key,
            "score": score,
            "title": title,
            "advice": advice,
            "summary": summary,
        })

    cond_day = out_days[0]
    condition = {
        "mode": cond_day["mode"],
        "score": cond_day["score"],
        "title": cond_day["title"],
        "advice": cond_day["advice"],
    }
    return {
        "schema": SCHEMA,
        "flag": FLAG_ENV,
        "generated_at": now_dt.isoformat(timespec="seconds"),
        "today": today.isoformat(),
        "source": str(SHIFT_JSON),
        "source_generated_at": shift_data.get("generated_at") if isinstance(shift_data, dict) else None,
        "office": office_key,
        "office_ok": bool(out_days and out_days[0].get("type")),
        "days": out_days,
        "lines": lines,
        "condition": condition,
    }


def render_md(brief: dict) -> str:
    md = [
        "# 향후 3일 교번 스냅샷",
        "",
        f"- 생성: {brief.get('generated_at')} (원본 {brief.get('source_generated_at')})",
    ]
    for ln in brief.get("lines") or []:
        md.append(f"- {ln}")
    md.append("")
    md.append("> 교번 리듬 권고이며 진단이 아닙니다. 몸이 피곤하면 강도를 낮추세요.")
    return "\n".join(md) + "\n"


def refresh(now_dt=None, shift_json=SHIFT_JSON, state_path=STATE_PATH,
            md_path=MD_PATH, web_mirror_path=WEB_MIRROR_PATH, dry_run: bool = False):
    now_dt = (now_dt or datetime.now(KST)).astimezone(KST)
    shift_data = _load_shift(shift_json)
    if not isinstance(shift_data, dict):
        out = {
            "schema": SCHEMA, "flag": FLAG_ENV,
            "generated_at": now_dt.isoformat(timespec="seconds"),
            "today": now_dt.date().isoformat(), "source": str(shift_json),
            "source_ok": False, "office_ok": False, "days": [], "lines": [],
            "condition": {"mode": "light", "score": MODES["light"][0],
                          "title": "교번 정보 없음", "advice": "교번 데이터를 불러오지 못했어요."},
        }
    else:
        out = build_brief(shift_data, now_dt)
        out["source_ok"] = True
    if not dry_run:
        payload = json.dumps(out, ensure_ascii=False, indent=2)
        _atomic_write(Path(state_path), payload)
        _atomic_write(Path(md_path), render_md(out))
        if web_mirror_path:
            _atomic_write(Path(web_mirror_path), payload)
    return out


def selftest() -> int:
    ok = True
    fake = {
        "generated_at": "2026-12-29T05:00:00+09:00",
        "offices": {"gwangan": {"name": "광안", "days": {
            "2026-12-29": {"date": "2026-12-29", "type": "rest", "badge": "비번", "end": "09:31"},
            "2026-12-30": {"date": "2026-12-30", "type": "off", "badge": "휴1"},
            "2026-12-31": {"date": "2026-12-31", "type": "standby", "badge": "S"},
        }}},
    }
    with tempfile.TemporaryDirectory(prefix="shift3_selftest_") as td:
        td = Path(td)
        sj = td / "shift_morning.json"
        sj.write_text(json.dumps(fake, ensure_ascii=False), encoding="utf-8")
        out = refresh(datetime(2026, 12, 29, 11, 0, tzinfo=KST), shift_json=sj,
                      state_path=td / "state.json", md_path=td / "brief.md",
                      web_mirror_path=td / "mirror.json")
        if len(out["lines"]) != 3 or out["condition"]["mode"] != "recovery" or out["days"][1]["mode"] != "high":
            print("FAIL build", out["condition"], [d["mode"] for d in out["days"]])
            ok = False
        if any(w in json.dumps(out, ensure_ascii=False) for w in ("광안", "호포", "DIA")):
            print("FAIL privacy: office name/DIA leaked")
            ok = False
        if not (td / "brief.md").is_file() or len((td / "brief.md").read_text(encoding="utf-8").splitlines()) < 5:
            print("FAIL md output")
            ok = False
        # 야간 날(2026-12-31 이 야간이라고 바꿔) → prepare
        fake["offices"]["gwangan"]["days"]["2026-12-31"] = {"type": "night", "badge": "야간"}
        sj.write_text(json.dumps(fake, ensure_ascii=False), encoding="utf-8")
        out2 = refresh(datetime(2026, 12, 31, 11, 0, tzinfo=KST), shift_json=sj,
                       state_path=td / "state.json", md_path=td / "brief.md",
                       web_mirror_path=td / "mirror.json")
        if out2["condition"]["mode"] != "prepare":
            print("FAIL night classification", out2["condition"])
            ok = False
        os.environ[FLAG_ENV] = "0"
        try:
            if _flag_on():
                print("FAIL rollback flag")
                ok = False
        finally:
            os.environ.pop(FLAG_ENV, None)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="향후 3일 교번 스냅샷 (#31-7)")
    ap.add_argument("--now", default=None, help="기준 시각 ISO8601 (기본: 지금 KST)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if not _flag_on():
        print(f"SKIP {FLAG_ENV}=0 (rollback)")
        return 0
    now_dt = datetime.fromisoformat(args.now).astimezone(KST) if args.now else datetime.now(KST)
    out = refresh(now_dt, dry_run=args.dry_run)
    print(f"SHIFT_3DAY office={out.get('office')} today={out.get('today')} "
          f"source_ok={out.get('source_ok')} office_ok={out.get('office_ok')} "
          f"mode={out['condition']['mode']} score={out['condition']['score']}")
    for ln in out.get("lines") or []:
        print(" -", ln)
    return 0


if __name__ == "__main__":
    sys.exit(main())
