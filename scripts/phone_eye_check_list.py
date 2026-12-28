#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""phone_eye_check_list.py — 앱 폰 눈확인 대기 목록 한곳에 모으기 (261228-PHONE-QA1)

하는 일:
  1) ~/.hermes/state/nightly_6app_qa.json (앱별 자동 화면 검수) 을 읽는다.
  2) 앱마다 3단계를 매긴다.
     - 작업완료 : HTTP 200 · 콘솔 에러 0 · 가로 넘침 0 · 빈 화면 아님
     - 적용완료 : 작업완료 + 폰 검사 통과(버튼 눌림 반응 · 다크모드 대비 4.5:1 이상)
     - 폰확인 대기 : 지우님 폰 눈확인 표시가 아직 없다 = 항상 남는다
  3) 공유/앱_폰눈확인_목록_YYYYMMDD.md 에 AUTO 구역을 끼워 넣는다(AUTO 구역만 다시 쓴다).
  4) **지우님 최종 확인(phone_eye_check 표시) 전에는 누가 뭐라 해도 '최종완료'를 찍지 않는다.**
     최종완료는 이 스크립트가 판정하지 않는다(사람이 phone_eye_check_done.json 에 남긴다).
사용: python3 phone_eye_check_list.py [--write]   (--write 없으면 출력만)
롤백: 파일은 AUTO 구역만 바꾼다. 백업 .bak_phone_eye_<시각>.
"""
from __future__ import annotations
import json, os, sys, shutil, time
from datetime import datetime
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".hermes" / "state"
QA = STATE / "nightly_6app_qa.json"
DONE = STATE / "phone_eye_check_done.json"   # 사람이 남기는 최종확인 표시(있으면 그 앱은 최종완료)
SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
MARK_S, MARK_E = "<!-- AUTO:phone-eye-list -->", "<!-- /AUTO:phone-eye-list -->"


def _stage(app_key: str, a: dict, done: dict) -> dict:
    phone = a.get("phone_check") or {}
    ok_work = bool(a.get("http") == 200 and int(a.get("error_count") or 0) == 0
                   and int(a.get("overflow_px") or 0) <= 2 and not phone.get("blank"))
    mc = phone.get("dark_min_contrast")
    tap = phone.get("tap_ok")
    # 폰 검사가 실제로 돌았을 때만 적용완료(폰 검사 값이 없으면 작업완료에서 멈춘다)
    checked = bool(phone) and phone.get("blank") is not None and isinstance(mc, (int, float))
    ok_apply = ok_work and checked and (tap is not False) and mc >= 4.5
    is_done = bool(done.get(app_key) or done.get(a.get("name") or ""))
    if is_done:
        st = "최종완료"
    elif ok_apply:
        st = "적용완료"
    elif ok_work:
        st = "작업완료"
    else:
        st = "작업시작전"
    gaps = []
    if not ok_work:
        gaps.append("자동 화면 검수 실패(http=%s, err=%s, 넘침=%s, 빈화면=%s)" % (
            a.get("http"), a.get("error_count"), a.get("overflow_px"), phone.get("blank")))
    if tap is False:
        gaps.append("버튼을 눌러도 반응 없음")
    if isinstance(mc, (int, float)) and mc < 4.5:
        gaps.append("다크모드 글자 대비 %.2f (4.5 미만)" % mc)
    if not checked and ok_work:
        gaps.append("폰 검사(빈 화면·버튼·다크 대비) 아직 안 돌았음")
    if st != "최종완료":
        gaps.append("폰 눈확인 대기")
    return {"key": app_key, "name": a.get("name") or app_key, "path": a.get("path") or "",
            "stage": st, "gaps": gaps, "phone_check": phone, "warns": a.get("warns") or []}


def build():
    if not QA.exists():
        return {"ok": False, "reason": "nightly_6app_qa.json 없음"}
    d = json.loads(QA.read_text(encoding="utf-8"))
    done = {}
    if DONE.exists():
        try:
            done = json.loads(DONE.read_text(encoding="utf-8")) or {}
        except Exception:
            done = {}
    rows = [_stage(k, v, done) for k, v in (d.get("apps") or {}).items()]
    order = {"작업시작전": 0, "작업완료": 1, "적용완료": 2, "최종완료": 3}
    rows.sort(key=lambda r: (order.get(r["stage"], 0), r["key"]))
    return {"ok": True, "ts": d.get("ts"), "rows": rows,
            "counts": {s: sum(1 for r in rows if r["stage"] == s) for s in order}}


def render(res: dict) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [MARK_S, "## 자동 집계 (%s 기준, 앱별 3단계)" % (res.get("ts") or "?"),
             "- 단계: 작업시작전 → 작업완료(자동 화면 검수 통과) → 적용완료(폰 검사 통과) → 폰확인 대기 → 최종완료(지우님 눈확인 후에만)",
             "- 지금: " + " · ".join("%s %d" % (k, v) for k, v in res["counts"].items()),
             "", "| 앱 | 단계 | 남은 것 |", "|---|---|---|"]
    for r in res["rows"]:
        lines.append("| %s (%s) | %s | %s |" % (r["name"], r["path"], r["stage"], "; ".join(r["gaps"]) or "-"))
    lines += ["", "(자동 갱신: phone_eye_check_list.py · %s)" % now, MARK_E, ""]
    return "\n".join(lines)


def write_md(block: str):
    SHARE.mkdir(parents=True, exist_ok=True)
    day = datetime.now().strftime("%Y%m%d")
    f = SHARE / ("앱_폰눈확인_목록_%s.md" % day)
    t = f.read_text(encoding="utf-8") if f.exists() else "# 앱 폰 눈확인 목록 (%s)\n\n" % day
    if MARK_S in t and MARK_E in t:
        s = t.index(MARK_S)
        e = t.index(MARK_E) + len(MARK_E)
        t2 = t[:s] + block.strip() + t[e:]
    else:
        t2 = t.rstrip() + "\n\n" + block
    try:
        shutil.copy2(f, str(f) + ".bak_phone_eye_%s" % datetime.now().strftime("%H%M%S"))
    except Exception:
        pass
    f.write_text(t2, encoding="utf-8")
    return str(f)


def main():
    res = build()
    if not res.get("ok"):
        print(res.get("reason"))
        return 2
    block = render(res)
    print(block)
    if "--write" in sys.argv:
        print("written:", write_md(block))
    return 0


if __name__ == "__main__":
    sys.exit(main())
