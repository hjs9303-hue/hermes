#!/usr/bin/env python3
"""오늘 배운 것 카드용 데이터(/today-learned.json)를 만든다.

대시보드 홈 탭의 '오늘 배운 것' 카드는 /today-learned.json 을 읽는다.
여기서는 hq_today.py 의 하루치 JSON 에 규칙 한 줄만 얹어 그 자리에 쓴다.
(2026-12-13, 티켓 261212-270 조각3 — 피클4)
"""
from __future__ import annotations

import glob
import json
import pathlib
import re
import subprocess
import sys

HQ_TODAY = "/home/fred9303/.hermes/scripts/hq_today.py"
OUT = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard/today-learned.json")
SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"


def first_rule() -> str:
    files = sorted(glob.glob(f"{SHARE}/규칙집_자동생성_*.md"), reverse=True)
    for f in files:
        try:
            text = pathlib.Path(f).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.splitlines():
            m = re.match(r"^\s*(?:[-*]|\d+[.)])\s+(.{10,140})$", line)
            if m and not m.group(1).startswith(("|", "#")):
                return m.group(1).replace("**", "").strip()
    return ""


def main() -> int:
    try:
        raw = subprocess.run([sys.executable, HQ_TODAY], capture_output=True, text=True, timeout=120).stdout
        d = json.loads(raw)
    except Exception as exc:
        print(f"오늘 배운 것: hq_today 읽기 실패 — {exc}", flush=True)
        return 0  # 화면 갱신 실패가 근무를 막지 않는다
    d["ok"] = True
    rule = first_rule()
    d["rules"] = [rule] if rule else []
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT)
    print(f"오늘 배운 것: 완료 {d.get('done_count', 0)}건 · 막힘 {len(d.get('blocked') or [])}건 · 규칙 {len(d['rules'])}개", flush=True)
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
