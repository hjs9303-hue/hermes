#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261224-5YR-APPQA5 — 앱검수 복리 고리 한곳 숫자.

기존 검사 결과(ui_bug_scan_latest, blind_loop_report, zero_32_report,
meta_loop_qa state)만 읽어 한 파일(~/.hermes/state/appqa_appqa5.json)에
탐지·막음·건너뜀 횟수와 지문을 남긴다. 새 검사·새 타이머 없음.
"""
import json
import os
import time
from pathlib import Path

H = Path(os.environ.get("HOME", "/home/fred9303")) / ".hermes"
if not (H / "state").exists():
    H = Path("/home/fred9303/.hermes")
ST = H / "state"
OUT = ST / "appqa_appqa5.json"

FLAG_KEYS = (
    "real_clipped", "clipped_text", "overlap_fixed_bar", "btn_overlap_card",
    "dead_buttons", "debug_text_leak", "hscroll", "vscroll_stuck",
    "transparent_overlay_block", "tiny_html", "dup_fold_btn", "broken_zero_svgs",
    "giant_numbers", "text_wall_500", "mobile_5tab_crowded", "console_err",
    "http_fail", "public_pii_leak", "dead_interaction", "cls_fail",
)


def _read(name, base=ST):
    p = base / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def main():
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    ui = _read("ui_bug_scan_latest.json") or {}
    blind = _read("blind_loop_report.json") or {}
    z32 = _read("zero_32_report.json") or {}
    meta = _read("state.json", H / "logs" / "meta_loop_qa") or {}

    fps = {}
    detected = 0
    apps = ui.get("apps") or {}
    for app, d in apps.items():
        if not isinstance(d, dict):
            continue
        for k in FLAG_KEYS:
            v = d.get(k)
            if isinstance(v, bool) and v:
                hit = True
            elif isinstance(v, int) and v:
                hit = True
            else:
                hit = False
            if hit:
                detected += 1
                fp = f"{app}|{k}"
                fps[fp] = {"app": app, "category": k,
                           "count": v if isinstance(v, int) else 1,
                           "seen_at": ui.get("ts")}

    blocked = 0
    blind_bad = []
    for k, v in (blind.get("checks") or {}).items():
        if isinstance(v, dict) and v.get("ok") is False:
            blocked += 1
            blind_bad.append(k)

    gate = meta.get("gate") or {}
    fp_total = sum(int(v.get("false_positives") or 0) for v in gate.values() if isinstance(v, dict))
    fp_rate = round(fp_total / len(gate), 4) if gate else None

    tickets = meta.get("tickets") or {}
    skipped = len(tickets)  # 이미 지문으로 등록된 결함 → 새 티켓 대신 누적

    out = {
        "ts": now,
        "kind": "appqa_compound5",
        "counts": {
            "detected": detected,
            "blocked": blocked,
            "skipped": skipped,
            "tickets_created": len(tickets),
            "false_positives": fp_total,
            "false_positive_rate": fp_rate,
            "apps_scanned": len(apps),
            "blind_checks": blind.get("total"),
            "blind_ok": blind.get("ok_count"),
            "zero32_fail": (z32.get("counts") or {}).get("FAIL"),
        },
        "sources": {
            "ui_bug_scan_latest": ui.get("ts"),
            "blind_loop_report": blind.get("ts"),
            "zero_32_report": z32.get("ts"),
        },
        "blocked_checks": blind_bad,
        "fingerprints": fps,
        "false_positive_gate": {k: {"mode": v.get("mode"), "false_positives": v.get("false_positives")}
                                for k, v in gate.items() if isinstance(v, dict)},
        "loop_links": {
            "LOOP3_regression": "261224-5YR-LOOP3 완료",
            "LOOP2_fingerprint": "261224-5YR-LOOP2 완료",
            "PROP877_scope": "261224-PROP877 대기",
            "BLIND1_regression": "261224-5YR-BLIND1 완료",
        },
    }
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT)
    print(json.dumps({"ok": True, "out": str(OUT), "counts": out["counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
