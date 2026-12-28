#!/usr/bin/env python3
"""261227-16·17 SCAN_TO_COMMENT_V1 — '새 스캔만 알림' + '검사→기존 티켓 댓글' (0토큰 소비자 측).

왜: zr_queue 의 ALERT_BUS 는 scan_meta_report.json 에 캐시된 옛 결과까지 매번 다시 읽어
    경보를 만들고, 알림 서명이 바뀔 때마다 같은 캐시 경고를 다시 보냈다(16).
    검사에서 나온 진단은 새 티켓을 또 만들지 않고(중복 발행 0) 관련 기존 티켓에 근거 1줄만
    queue_board 공식 comment 로 붙여야 했다(17).

무엇을 하나:
  - scan_meta_report.json 의 결과별 ts 를 기억(state/scan_alert_bridge_state.json)해
    '이번에 새로 돌아온 스캔'(fresh)만 본다. 캐시된 옛 결과는 다시 알리지 않는다.
  - 같은 경보 키(scanner:kind)는 한 번만 #경고 로 1줄 보낸다(해소되면 지워서 재발 시 다시 1번).
  - 새 경보마다 관련 기존 티켓(대기·진행중·보류)을 찾아 queue_board.py comment 로 근거 1건만 단다.
    관련 기존 티켓이 없으면 새 티켓을 만들지 않고 조용히 기록만 남긴다.
  - 첫 실행은 현재 상태를 기준선으로만 기록한다(알림 폭주 0).

부르는 곳: state/scan_registry.json 의 scan-alert-bridge 스캐너 항목(기존 scan_meta_loop 이
  15분마다 호출, 새 타이머 0). 출력은 조용히 JSON 1줄, 실패해도 rc=0(다른 경보를 만들지 않게).
롤백: SCAN_TO_COMMENT_V1=0 → 아무것도 하지 않음.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
STATE = Path(os.environ.get("HERMES_STATE_DIR") or (HOME / ".hermes/state"))
QUEUE = Path(os.environ.get("HERMES_QUEUE_DIR") or (HOME / ".hermes/local_queue/백로그_큐"))
SCRIPTS = Path(os.environ.get("HERMES_SCRIPTS_DIR") or (HOME / ".hermes/scripts"))

BRIDGE_ID = "scan-alert-bridge"
STATE_PATH = STATE / "scan_alert_bridge_state.json"
REPORT_PATH = STATE / "scan_meta_report.json"
ALERTS_PATH = STATE / "scan_meta_alerts.json"
REGISTRY_PATH = STATE / "scan_registry.json"

NON_SCANNER_ALERT_SOURCES = ("ratchet", "complexity_cap", "stale_daemon")
ACTIVE_DIRS = (("진행중", 0), ("대기", 1), ("보류", 2))


def env_on(name="SCAN_TO_COMMENT_V1"):
    return str(os.environ.get(name, "1")).strip() != "0"


def _load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_state(state):
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_name(STATE_PATH.name + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, STATE_PATH)
    except OSError:
        pass


def _scanner_script_name(scanner, registry):
    """scan_registry.json 에서 그 스캐너 명령의 스크립트 파일명(예: ast_bug_scan.py)을 찾는다."""
    for sc in (registry.get("scanners") or []):
        if sc.get("id") != scanner:
            continue
        cmd = sc.get("cmd") or []
        for part in reversed(cmd):
            s = str(part)
            if s.endswith(".py") or s.endswith(".sh"):
                return os.path.basename(s)
    return ""


def _iter_active_tickets():
    """(status_priority, path, text) — 대기·진행중·보류 티켓만."""
    for dname, prio in ACTIVE_DIRS:
        root = QUEUE / dname
        if not root.is_dir():
            continue
        try:
            files = sorted(root.rglob("*.md"))
        except OSError:
            continue
        for p in files:
            n = p.name
            if ".bak" in n or n.startswith(".") or n.startswith("PJ"):
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")[:12000]
            except OSError:
                continue
            yield prio, p, txt


def find_related_ticket(alert, registry, tickets):
    """새 경보와 관련된 기존 티켓 1개를 고른다. 없으면 None."""
    scanner = str(alert.get("scanner") or "")
    kind = str(alert.get("kind") or "")
    script = _scanner_script_name(scanner, registry) if scanner not in NON_SCANNER_ALERT_SOURCES else ""
    best = None
    for prio, p, txt in tickets:
        score = 0
        if scanner and scanner not in NON_SCANNER_ALERT_SOURCES and scanner in txt:
            score += 5
        if script and script in txt:
            score += 4
        if kind and kind in txt:
            score += 3
        if "scan_meta_alerts" in txt:
            score += 2
        if scanner == "ratchet" and "ratchet" in txt:
            score += 3
        if score <= 0:
            continue
        cand = (-score, prio, str(p))
        if best is None or cand < best[0]:
            best = (cand, p)
    if best is None:
        return None
    meta = _ticket_meta(best[1])
    return meta or best[1].stem


def _ticket_meta(p):
    """티켓 .md frontmatter 의 id (없으면 파일명 앞부분)."""
    try:
        head = p.read_text(encoding="utf-8", errors="ignore")[:1500]
    except OSError:
        return ""
    if head.startswith("---"):
        end = head.find("\n---", 3)
        if end != -1:
            for ln in head[3:end].splitlines():
                if ln.strip().startswith("id:"):
                    v = ln.split(":", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v
    return p.stem


def _run(cmd, timeout=20):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return type("R", (), {"returncode": 127, "stdout": "", "stderr": str(exc)[:200]})()


def _alert_line(a):
    scanner = a.get("scanner")
    kind = a.get("kind")
    extra = ""
    if a.get("count") is not None:
        extra = f" ({a.get('count')})"
    elif a.get("detail"):
        extra = f" ({str(a.get('detail'))[:60]})"
    return f"{scanner}:{kind}{extra}"


def main():
    if not env_on("SCAN_TO_COMMENT_V1"):
        print(json.dumps({"ok": True, "skipped": "env_off"}, ensure_ascii=False))
        return 0
    if not REPORT_PATH.exists():
        print(json.dumps({"ok": True, "skipped": "no_report"}, ensure_ascii=False))
        return 0

    now = time.time()
    report = _load_json(REPORT_PATH, {})
    results = report.get("results") if isinstance(report, dict) else {}
    results = results if isinstance(results, dict) else {}
    registry = _load_json(REGISTRY_PATH, {})

    state = _load_json(STATE_PATH, {})
    first_run = not STATE_PATH.exists() or not isinstance(state, dict) or not state.get("seen_scan_ts")
    seen = dict(state.get("seen_scan_ts") or {}) if isinstance(state, dict) else {}
    notified = dict(state.get("notified") or {}) if isinstance(state, dict) else {}
    commented = dict(state.get("commented") or {}) if isinstance(state, dict) else {}

    fresh = set()
    for sid, rec in results.items():
        if sid == BRIDGE_ID or not isinstance(rec, dict):
            continue
        try:
            ts = float(rec.get("ts") or 0)
        except (TypeError, ValueError):
            continue
        if ts <= 0:
            continue
        if ts > float(seen.get(sid) or 0) + 1e-6:
            fresh.add(sid)
        if ts > float(seen.get(sid) or 0):
            seen[sid] = ts

    alerts_doc = _load_json(ALERTS_PATH, {"alerts": []})
    alerts = alerts_doc.get("alerts") if isinstance(alerts_doc, dict) else []
    alerts = [a for a in (alerts or []) if isinstance(a, dict)]
    current = {}
    for a in alerts:
        key = f"{a.get('scanner')}__{a.get('kind')}"
        current[key] = a

    if first_run:
        # 기준선만 기록 — 지금 떠 있는 옛 경보로 알림 폭주를 만들지 않는다.
        out = {"ok": True, "baseline": True, "scanners": len(results), "alerts": len(current)}
        _save_state({"version": 1, "updated_ts": now, "seen_scan_ts": seen,
                     "notified": {k: {"at": now, "baseline": True} for k in current},
                     "commented": {}, "last": out})
        print(json.dumps(out, ensure_ascii=False))
        return 0

    # 해소된 경보 키는 지운다(같은 경보가 다시 나오면 그때 새 진단으로 1번 더 알린다).
    notified = {k: v for k, v in notified.items() if k in current}
    commented = {k: v for k, v in commented.items() if k in current}

    new_alerts = []
    for key, a in current.items():
        scanner = a.get("scanner")
        if scanner not in fresh and scanner not in NON_SCANNER_ALERT_SOURCES:
            continue  # 캐시된 옛 결과 — 반복 알림 0
        if key in notified:
            continue
        new_alerts.append((key, a))

    sent_ok = None
    if new_alerts:
        kinds = ", ".join(_alert_line(a) for _, a in new_alerts[:4])
        msg = f"[새 스캔 경보 {len(new_alerts)}건] {kinds}"
        if os.environ.get("ALERT_ROOT_GROUPER_V1", "1").strip() != "0":  # 261228 PROJ1: 잠자는 부품 1호 alert_root_grouper 부활 · 롤백: ALERT_ROOT_GROUPER_V1=0
            try:
                if str(SCRIPTS) not in sys.path:
                    sys.path.insert(0, str(SCRIPTS))
                from alert_root_grouper import group_alert_lines, format_summary
                _g = group_alert_lines([_alert_line(a) for _, a in new_alerts])
                _gsum = format_summary(_g)[:900]
                if _g.get("enabled") and _gsum:
                    msg = f"[새 스캔 경보 {len(new_alerts)}건] {_gsum}"
            except Exception:
                pass
        tb = SCRIPTS / "team_bus.py"
        if tb.exists():
            r = _run([sys.executable, str(tb), "send", "#경고", msg], timeout=15)
            sent_ok = (r.returncode == 0)
        for key, a in new_alerts:
            notified[key] = {"at": now, "kind": a.get("kind"), "scanner": a.get("scanner"),
                             "sent": bool(sent_ok)}

    # 17) 새 진단 1건 → 관련 기존 티켓에 근거 1줄 (새 티켓 발행 0)
    tickets = list(_iter_active_tickets()) if new_alerts else []
    commented_now, no_ticket, comment_fail = [], [], []
    qb = SCRIPTS / "queue_board.py"
    for key, a in new_alerts:
        if key in commented:
            continue
        tid = find_related_ticket(a, registry, tickets)
        if not tid:
            no_ticket.append(key)
            continue
        txt = (f"[자동검사 근거] {_alert_line(a)} — scan_meta_alerts.json 자동 감지"
               f" ({time.strftime('%Y-%m-%d %H:%M')})")
        if not qb.exists():
            comment_fail.append(key)
            continue
        r = _run([sys.executable, str(qb), "comment", "--id", tid, "--who", "scan_alert_bridge", txt], timeout=25)
        if r.returncode == 0:
            commented[key] = {"ticket": tid, "at": now}
            commented_now.append({"key": key, "ticket": tid})
        else:
            comment_fail.append(key)

    out = {"ok": True, "fresh_scanners": sorted(fresh), "new_alerts": len(new_alerts),
           "sent": sent_ok, "commented": len(commented_now), "no_ticket": len(no_ticket),
           "comment_fail": len(comment_fail)}
    _save_state({"version": 1, "updated_ts": now, "seen_scan_ts": seen, "notified": notified,
                 "commented": commented, "last": out,
                 "last_new_alerts": [k for k, _ in new_alerts][:20]})
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception as exc:  # noqa: BLE001 — 우리 때문에 남의 경보(rc_fail)를 만들지 않는다
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, ensure_ascii=False))
        rc = 0
    sys.exit(rc)
