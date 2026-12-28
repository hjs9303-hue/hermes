#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_261228_PHONE_QA1_ok.py — 261228-PHONE-QA1 완료 확인 껍데기 (통과할 때만 rc 0)."""
import json
import py_compile
import sys
from pathlib import Path

S = Path("/home/fred9303/.hermes/scripts")
ok = True


def chk(name, cond, detail=""):
    global ok
    print(("OK  " if cond else "FAIL") + " " + name + (" — " + detail if detail else ""))
    if not cond:
        ok = False


for f in ("nightly_6app_qa.py", "phone_eye_check_list.py"):
    try:
        py_compile.compile(str(S / f), doraise=True)
        chk("py_compile:" + f, True)
    except Exception as e:
        chk("py_compile:" + f, False, str(e)[:120])

t = (S / "nightly_6app_qa.py").read_text(encoding="utf-8")
chk("phone_checks 함수", "def phone_checks(" in t)
chk("빈 화면 검사", "blank" in t and "chars" in t)
chk("다크모드 대비 검사", "DARK_CONTRAST_JS" in t)
chk("버튼 눌림 검사", "TAP_SETUP_JS" in t)

q = Path("/home/fred9303/.hermes/state/nightly_6app_qa.json")
d = json.loads(q.read_text(encoding="utf-8")) if q.exists() else {}
apps = d.get("apps") or {}
chk("nightly 결과 6앱", len(apps) >= 6, str(len(apps)))
chk("phone_check 기록 있음", any("phone_check" in v for v in apps.values()))
chk("야간 검수 ok", bool(d.get("ok")), "passed=%s/%s" % (d.get("passed"), d.get("total")))

md = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/앱_폰눈확인_목록_20261228.md")
mt = md.read_text(encoding="utf-8") if md.exists() else ""
chk("공유 목록 AUTO 구역", "AUTO:phone-eye-list" in mt and "단계" in mt)
chk("최종완료 표시 금지 규칙 문구", "최종완료" in mt and "지우님" in mt)

print("PHONE_QA1_VERIFY_OK" if ok else "PHONE_QA1_VERIFY_FAIL")
sys.exit(0 if ok else 1)
