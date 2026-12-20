#!/usr/bin/env python3
"""261219-S02 검증: worker_verdict 의 옛 형식(핑 무응답) human 이 TTL 로 풀리고, 지우님 지시 human 은 그대로인지."""
import json, os, sys, tempfile, time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.expanduser("~/.hermes/scripts"))
import worker_verdict as wv

KST = wv.KST
now = datetime.now(KST)
fails = []
def chk(name, cond, detail=""):
    print(("OK  " if cond else "FAIL"), name, detail)
    if not cond:
        fails.append(name)

src = Path(os.path.expanduser("~/.hermes/scripts/worker_verdict.py")).read_text(encoding="utf-8")
chk("_is_ping_human 정의", "def _is_ping_human(" in src)
chk("PING_HUMAN_MARKS", "PING_HUMAN_MARKS" in src)

# 순수 함수
old_note = {"status": "human", "updated_at": (now - timedelta(hours=5)).replace(microsecond=0).isoformat(),
            "note": "생존확인 핑 무응답 — 무기록 20분 초과로 휴먼/한도 추정"}
boss_note = {"status": "human", "updated_at": (now - timedelta(hours=5)).replace(microsecond=0).isoformat(),
             "note": "지우님 지시 2026-12-19 13:52 큐잉1 휴먼"}
tw_new = {"status": "human", "source": "ticket_wake", "updated_at": (now - timedelta(minutes=10)).replace(microsecond=0).isoformat(),
          "note": "생존확인 핑 무응답"}
chk("옛 형식 핑 무응답 인식", wv._is_ping_human(old_note) is True)
chk("지우님 지시는 핑 아님", wv._is_ping_human(boss_note) is False)
chk("새 ticket_wake 인식", wv._is_ping_human(tw_new) is True)
chk("source=ticket_wake 지시 아님", wv._is_ping_human({"source": "ticket_wake", "note": "지우님 지시"}) is False)

# 임시 폴더로 상태·지시 격리
tmp = Path(tempfile.mkdtemp(prefix="s02_"))
(tmp / "w_old.json").write_text(json.dumps(old_note, ensure_ascii=False), encoding="utf-8")
(tmp / "w_boss.json").write_text(json.dumps(boss_note, ensure_ascii=False), encoding="utf-8")
(tmp / "w_new.json").write_text(json.dumps(tw_new, ensure_ascii=False), encoding="utf-8")
(tmp / "w_boss_tw.json").write_text(json.dumps({"status": "human", "source": "ticket_wake",
    "updated_at": (now - timedelta(hours=5)).replace(microsecond=0).isoformat(), "note": "지우님 지시"}, ensure_ascii=False), encoding="utf-8")
direc = tmp / "directives.json"
direc.write_text("{}", encoding="utf-8")

saved_status, saved_directives = wv.STATUS_DIR, wv.DIRECTIVES
try:
    wv.STATUS_DIR = tmp
    wv.DIRECTIVES = direc
    chk("w_old TTL 지남 → 지시 없음", wv.directive_for("w_old") == {}, str(wv.directive_for("w_old")))
    chk("w_old stale True", wv.stale_ticket_wake_human("w_old") is True)
    d_new = wv.directive_for("w_new")
    chk("w_new TTL 안 지남 → human 유지", d_new.get("kind") == "human" and bool(d_new.get("reset_at")), str(d_new)[:120])
    chk("w_new stale False", wv.stale_ticket_wake_human("w_new") is False)
    d_boss = wv.directive_for("w_boss")
    chk("지우님 지시 human 유지", d_boss.get("kind") == "human", str(d_boss)[:120])
    chk("지우님 지시 stale False", wv.stale_ticket_wake_human("w_boss") is False)
    d_bt = wv.directive_for("w_boss_tw")
    chk("지우님 지시+ticket_wake note 는 유지", d_bt.get("kind") == "human" and not d_bt.get("reset_at"), str(d_bt)[:120])
finally:
    wv.STATUS_DIR, wv.DIRECTIVES = saved_status, saved_directives
    import shutil; shutil.rmtree(tmp, ignore_errors=True)

# 운영 상태
q = wv.judge("queing")
chk("운영 queing human 유지", q["state"] == "human", q["state"] + " " + q["basis"]["why"][:60])
p = wv.judge("pickle")
chk("운영 pickle human 아님", p["state"] != "human", p["state"])

print("VERDICT", "OK" if not fails else "FAIL:" + ",".join(fails))
sys.exit(0 if not fails else 1)
