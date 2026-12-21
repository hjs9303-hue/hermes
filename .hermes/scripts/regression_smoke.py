#!/usr/bin/env python3
"""회귀 스모크 (261215-68 ③ / 261215-87 연결) — 새 타이머 없이 하루 1회.

완료 티켓의 '확인 방법'에서 안전한 읽기·문법 명령(py_compile, json.load)만 골라
중복 없이 쌓고(적립), 하루 1회 실행한다. 실패하면 제안함에 티켓을 1장 올리고
증거(공유/백로그_큐/증거/regression_smoke_261215.txt)에 결과를 남긴다.

도는 자리: zero_token_ops.py(매일 03:05 zero-token-ops.timer) 회차. 새 타이머 금지.
사용: python3 regression_smoke.py            (오늘 처음이면 실행, 이미 했으면 skip)
      python3 regression_smoke.py --force    (강제 실행)
      python3 regression_smoke.py --list     (적립만 하고 목록만 보기)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVID = QUEUE / "증거" / "regression_smoke_261215.txt"
PROP = QUEUE / "제안함"
STATE = Path(os.path.expanduser("~/.hermes/state/regression_smoke_store.json"))
MAX_ITEMS = 60
PYC_RE = re.compile(r"py_compile\s+([A-Za-z0-9_./~-]+\.py)")
JSON_RE = re.compile(r"json\.load\(open\(['\"]([A-Za-z0-9_./~-]+\.json)['\"]\)\)")
SAFE = re.compile(r"^(py_compile|json_load)$")


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"items": [], "last_run": ""}


def _save(d: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STATE)
    except Exception:
        pass


def harvest(state: dict) -> int:
    """완료 티켓 본문에서 안전한 확인 명령만 모아 중복 없이 적립한다."""
    known = {(it["kind"], it["path"]) for it in state.get("items", [])}
    added = 0
    for p in (QUEUE / "완료").rglob("*.md"):
        if ".bak" in p.name:
            continue
        try:
            if time.time() - p.stat().st_mtime > 60 * 86400:
                continue
            body = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "확인 방법" not in body:
            continue
        for m in PYC_RE.finditer(body):
            key = ("py_compile", os.path.expanduser(m.group(1)))
            if key not in known and Path(key[1]).exists():
                state.setdefault("items", []).append({"kind": key[0], "path": key[1], "from": p.stem[:24]})
                known.add(key)
                added += 1
        for m in JSON_RE.finditer(body):
            key = ("json_load", os.path.expanduser(m.group(1)))
            if key not in known and Path(key[1]).exists():
                state.setdefault("items", []).append({"kind": key[0], "path": key[1], "from": p.stem[:24]})
                known.add(key)
                added += 1
        if len(state.get("items", [])) >= 400:
            break
    # 오래된 것부터 잘라 상한 유지
    items = state.get("items", [])
    if len(items) > MAX_ITEMS:
        state["items"] = items[-MAX_ITEMS:]
    return added


def run_one(it: dict, timeout=90):
    path = it["path"]
    if not Path(path).exists():
        return False, "없음(삭제·이동됨)"
    try:
        if it["kind"] == "py_compile":
            r = subprocess.run([sys.executable, "-m", "py_compile", path],
                               capture_output=True, text=True, timeout=timeout)
        else:
            r = subprocess.run([sys.executable, "-c", "import json,sys;json.load(open(sys.argv[1]))", path],
                               capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, (r.stderr or "").strip().splitlines()[-1][:160] if r.returncode else "OK"
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, str(e)[:100])


def propose(fails: list) -> str:
    """실패가 있으면 제안함에 하루 1장만 올린다(같은 내용 중복 금지)."""
    today = datetime.now().strftime("%Y%m%d")
    out = PROP / ("auto_regression_smoke_%s.md" % today)
    if out.exists():
        return "제안함 그대로(오늘 것 있음)"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    body = [
        "---",
        'title: "회귀 스모크 실패 %d건 — 예전에 통과했던 확인 명령이 지금 깨짐"' % len(fails),
        'owner: "any"',
        "prio: 2",
        'size: "작음"',
        'source: "regression_smoke.py (261215-87/68 통합분)"',
        'files: "%s"' % ", ".join(sorted({f["path"] for f in fails})[:4]),
        'status: "대기"',
        "ready: \"true\"",
        "---",
        "# 회귀 스모크 실패 — %d건 (%s)" % (len(fails), stamp),
        "",
        "## 무엇이 깨졌나 (실제 출력)",
    ]
    for f in fails[:10]:
        body.append("- `%s` — %s" % (f["path"], f["why"]))
    body += [
        "",
        "## 할 일",
        "1. 위 파일을 고친 뒤 같은 검사를 다시 돌려 통과를 확인한다.",
        "2. 다른 일로 깨진 것인지, 원래부터 안 되던 것인지 티켓에 적는다.",
        "3. 적립 목록에서 계속 실패하는 항목은 `~/.hermes/state/regression_smoke_store.json` 에서 빼도 된다.",
        "",
        "## 증거",
        "- `공유/백로그_큐/증거/regression_smoke_261215.txt` (실행 시각·PASS/FAIL 전부)",
        "",
        "> `regression_smoke.py` 가 완료 티켓의 확인 명령을 모아 하루 1회 돌린 결과로 자동 생성했습니다.",
        "",
    ]
    out.write_text("\n".join(body), encoding="utf-8")
    return "제안함 등록 %s" % out.name


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    state = _state()
    added = harvest(state)
    _save(state)
    items = state.get("items", [])
    print("모은 문법검사 항목 %d개 (오늘 신규 %d)" % (len(items), added))
    if "--list" in argv:
        for it in items[-10:]:
            print("  -", it["kind"], it["path"])
        return 0
    today = datetime.now().strftime("%Y-%m-%d")
    if "--force" not in argv and str(state.get("last_run", ""))[:10] == today:
        print("SKIP: 오늘 이미 실행함 (%s)" % state.get("last_run"))
        return 0
    fails, passes = [], 0
    for it in items:
        ok, why = run_one(it)
        if ok:
            passes += 1
        else:
            fails.append({**it, "why": why})
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = ["=== %s 실행 (항목 %d · 통과 %d · 실패 %d) ===" % (stamp, len(items), passes, len(fails))]
    for it in items:
        f = next((x for x in fails if x["path"] == it["path"]), None)
        lines.append(("FAIL %s %s" % (it["kind"], it["path"]) + (" — " + f["why"] if f else "")) if f
                     else "PASS %s %s" % (it["kind"], it["path"]))
    prop_msg = propose(fails) if fails else "실패 없음(제안함 등록 안 함)"
    lines.append("제안함: " + prop_msg)
    EVID.parent.mkdir(parents=True, exist_ok=True)
    with EVID.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    state["last_run"] = datetime.now().isoformat(timespec="seconds")
    state["last_result"] = {"pass": passes, "fail": len(fails), "proposal": prop_msg}
    _save(state)
    print("\n".join(lines[-3:]))
    print("실행 %d 항목 · 실패 %d · %s · 증거 %s" % (len(items), len(fails), prop_msg, EVID.name))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
