#!/usr/bin/env python3
"""structure_xray.py — 하루 1회 자동 구조 건강검진 (261217-9904)

토큰 0원 파이썬 스캔. 지우님 승인(#36532) — 에이전트들이 눈앞의 티켓만 고치지 않고
매일 스스로 전체 구조의 허점을 먼저 찾도록, 4가지만 기계적으로 훑는다.

  ① 시간 기반 잔재      — while True 안의 sleep, 타이머 폴링(OnUnitActiveSec)
  ② bak 에만 남은 부품    — .bak 파일에만 있는 def 이름 / 살아있는 파일이 없는 고아 bak
  ③ 비대 파일·중복 타이머  — 1,000줄 초과 .py, 같은 시각·같은 ExecStart 타이머
  ④ 고우선순위 잠김 건    — 보류/ 티켓 중 priority 1~2

결과물:
  - ~/.hermes/state/structure_xray.json      (기계용, 지문·건수·후보)
  - 공유/구조_건강검진_오늘.md                (아침 브리핑이 그대로 읽는 요약)
  - 공유/백로그_큐/제안함/auto_structure_xray_YYYYMMDD.md  (하루 1건, 지문이 바뀔 때만)

--dry-run 이면 아무것도 쓰지 않는다. 새 타이머를 따로 두지 않고 zero_token_ops(03:05)에 얹는다.
사용: python3 structure_xray.py [--dry-run] [--print]
"""
import argparse
import ast
import glob
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
SCRIPTS = HERMES / "scripts"
DASH = HERMES / "services" / "runtime" / "dashboard"
STATE_DIR = HERMES / "state"
STATE = STATE_DIR / "structure_xray.json"
SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
QUEUE = SHARE / "백로그_큐"
SUMMARY = SHARE / "구조_건강검진_오늘.md"
PROP = QUEUE / "제안함"
UNIT_DIR = Path("/home/fred9303/.config/systemd/user")
MAX_LINES = 1000
CAP = 15  # 목록마다 보여 줄 최대 건수


def _lines(p):
    try:
        return sum(1 for _ in open(p, "r", encoding="utf-8", errors="replace"))
    except OSError:
        return 0


_BOUNDED_NAMES = {"deadline", "waited", "end_time", "timeout_at", "max_wait", "budget_sec"}


def _loop_has_exit(node):
    """while 본문에서 중첩 루프·함수를 건너뛰고 break/return/raise 가 있는지."""
    stack = list(node.body)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.Break, ast.Return, ast.Raise)):
            return True
        if isinstance(n, (ast.While, ast.For, ast.AsyncFor, ast.FunctionDef,
                          ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(n))
    return False


def _unbounded_sleep_loops(text):
    """종료 조건 없이 도는 while True + sleep 루프의 시작 줄 목록.

    PROP-20261218-045: 잠금 획득·타임아웃 대기처럼 break/return 이나
    상한 변수(deadline·waited 등)가 있는 '대기 루프'는 잔재가 아니다.
    파싱 실패 시에만 옛 문자열 판정으로 되돌아간다.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        if "while True" in text and "sleep" in text:
            m = re.search(r"while True.{0,800}", text, re.S)
            if m and "sleep" in m.group(0):
                return [text[:m.start()].count("\n") + 1]
        return []
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.While)
                and isinstance(node.test, ast.Constant) and node.test.value is True):
            continue
        has_sleep = any(
            isinstance(n, ast.Call) and (
                (isinstance(n.func, ast.Attribute) and n.func.attr == "sleep")
                or (isinstance(n.func, ast.Name) and n.func.id == "sleep"))
            for n in ast.walk(node))
        if not has_sleep or _loop_has_exit(node):
            continue
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        names |= {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
        if names & _BOUNDED_NAMES:
            continue
        out.append(node.lineno)
    return out


def scan_time_residue():
    """① 종료 조건 없는 while True + sleep, 타이머 폴링 설정."""
    out = []
    for p in sorted(SCRIPTS.glob("*.py")):
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lineno in _unbounded_sleep_loops(t):
            lines = t.splitlines()
            label = lines[lineno - 1].strip()[:90] if 0 < lineno <= len(lines) else "while True"
            out.append(("loop_sleep", p.name, "L%d %s" % (lineno, label)))
    # 타이머 폴링(OnUnitActiveSec) — 시간 기준으로 깨우는 잔재
    for p in sorted(UNIT_DIR.glob("*.timer")):
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "OnUnitActiveSec=" in t or "OnActiveSec=" in t:
            out.append(("timer_poll", p.name, "OnUnitActiveSec"))
    return out


def _first_line(text, needle):
    for i, ln in enumerate(text.splitlines(), 1):
        if needle in ln:
            return "L%d %s" % (i, ln.strip()[:90])
    return ""


_DEF = re.compile(r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)", re.M)


def scan_bak_parts():
    """② .bak 파일에만 있는 def / 대응 살아있는 파일이 없는 고아 bak."""
    orphans, lost = [], []
    roots = [DASH, SCRIPTS, SCRIPTS / "backlog_worker_modules", DASH / "routes"]
    seen = set()
    for root in roots:
        for p in sorted(list(root.glob("*.bak*")) + list(root.glob("*.py.bak*"))):
            # PROP-20261218-045: 일부러 모아 둔 보관소는 고아가 아니다
            if {"_legacy_bak_archive", "_archive_bak"} & set(p.parts):
                continue
            if p in seen:
                continue
            seen.add(p)
            base = p.name.split(".bak")[0]
            live = p.parent / base
            if not live.exists():
                # routes/backups 같은 폴더의 사본은 고아가 아니다 — 이름에 .py 가 있어야 코드 조각
                if base.endswith(".py") or base.endswith(".html"):
                    orphans.append(str(p.relative_to(DASH)) if str(p).startswith(str(DASH)) else p.name)
                continue
            if base.endswith(".py"):
                try:
                    b = set(_DEF.findall(p.read_text(encoding="utf-8", errors="replace")))
                    l = set(_DEF.findall(live.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    continue
                gone = sorted(b - l)
                if gone and len(gone) >= 2:
                    lost.append((p.name, len(gone), ", ".join(gone[:5])))
    return orphans, sorted(lost, key=lambda x: -x[1])[:CAP]


def bak_archive_summary():
    """보관소 bak 개수·용량 한 줄 보고용 (고아 판정에서 제외된 몫)."""
    total_n, total_b = 0, 0
    for d in (HERMES / "_legacy_bak_archive", SCRIPTS / "_archive_bak"):
        if not d.exists():
            continue
        for p in d.rglob("*"):
            if p.is_file():
                total_n += 1
                try:
                    total_b += p.stat().st_size
                except OSError:
                    pass
    return total_n, total_b


def scan_bloat_and_timers():
    """③ 1,000줄 초과 .py, 같은 시각/같은 ExecStart 타이머."""
    big = []
    for p in sorted(list(SCRIPTS.glob("*.py")) + list(DASH.glob("*.py")) + list(DASH.glob("routes/*.py"))):
        n = _lines(p)
        if n > MAX_LINES:
            big.append((n, str(p.relative_to(HERMES)) if str(p).startswith(str(HERMES)) else p.name))
    big.sort(reverse=True)
    cal = Counter()
    execs = {}
    for p in sorted(UNIT_DIR.glob("*.timer")):
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"^OnCalendar=(.+)$", t, re.M)
        if m:
            cal[m.group(1).strip()] += 1
        svc = p.with_suffix(".service")
        if svc.exists():
            s = svc.read_text(encoding="utf-8", errors="replace")
            em = re.search(r"^ExecStart=(.+)$", s, re.M)
            if em:
                execs.setdefault(em.group(1).strip(), []).append(svc.name)
    dup_cal = [(k, v) for k, v in cal.items() if v > 1]
    dup_exec = [(k[:90], v) for k, v in execs.items() if len(v) > 1]
    return (big[:CAP], dup_cal[:CAP], dup_exec[:CAP])


def scan_hold_priority():
    """④ 보류/ 티켓 중 priority 1~2 (미적용 고우선)."""
    out = []
    hp = QUEUE / "보류"
    for p in sorted(hp.glob("*.md")):
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:700]
        except OSError:
            continue
        m = re.search(r"^(?:priority|prio):\s*\"?([12P])", head, re.M)
        if m:
            t = re.search(r"^title:\s*(.+)$", head, re.M)
            out.append((p.name[:70], (t.group(1).strip().strip('"')[:60]) if t else ""))
    return out[:CAP]


def fingerprint(parts):
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def render(counts, cands, now):
    """요약 파일(구조_건강검진_오늘.md) 본문."""
    L = [
        "# 구조 건강검진 오늘 (%s)" % now.strftime("%Y-%m-%d %H:%M"),
        "",
        "매일 03:05 `zero_token_ops.py` 에 얹혀 도는 `structure_xray.py` 가 무토큰으로 훑은 자동 스캔 요약. 총괄팀은 이 중 가장 효과 큰 1~2건을 골라 `제안함/` 에 5-Why 와 함께 올린다.",
        "",
        "| 항목 | 건수 |",
        "|---|---|",
        "| ① 시간 기반 잔재 (while+sleep · 타이머 폴링) | %d |" % counts["t1"],
        "| ② bak 에만 남은 부품 (고아 bak · 살아있는 파일에서 사라진 def) | %d |" % counts["t2"],
        "| ② 보관소 bak (고아 아님, 참고) | %d개 · %.0fMB |" % (
            counts.get("bak_archive_n", 0), counts.get("bak_archive_mb", 0)),
        "| ③ 1,000줄 초과 파일 | %d |" % counts["big"],
        "| ③ 중복 타이머 (같은 시각 %d쌍 · 같은 읽기 %d쌍) | %d |" % (counts["dup_cal"], counts["dup_exec"], counts["dup_cal"] + counts["dup_exec"]),
        "| ④ 보류 중 고우선(priority 1~2) | %d |" % counts["hold"],
        "| ⑤ Impossible List 자동 재도전(보류→대기) | %d |" % counts.get("impossible_retried", 0),
        "",
    ]
    def blk(title, rows):
        L.append("## " + title)
        if not rows:
            L.append("- 없음")
        else:
            for r in rows[:8]:
                L.append("- " + " · ".join(str(x) for x in (r if isinstance(r, (list, tuple)) else [r])))
        L.append("")
    blk("① 시간 기반 잔재", cands.get("time") or [])
    blk("② bak 에만 남은 부품", cands.get("bak") or [])
    blk("③ 비대 파일", cands.get("big") or [])
    blk("③ 중복 타이머", cands.get("dup") or [])
    blk("④ 보류 고우선", cands.get("hold") or [])
    L.append("자세한 값: `~/.hermes/state/structure_xray.json` · 전체 후보는 이 파일과 같은 날짜의 `제안함/auto_structure_xray_*.md`.")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--print", action="store_true")
    a = ap.parse_args(argv)
    now = time.localtime()
    from datetime import datetime
    now_dt = datetime.fromtimestamp(time.time())

    time_c = scan_time_residue()
    orphans, lost = scan_bak_parts()
    big, dup_cal, dup_ex = scan_bloat_and_timers()
    hold = scan_hold_priority()
    imp_res = {"tag": {"tagged": []}, "retry": {"retried": []}}
    try:
        import impossible_list_retry as _ilr
        _snap = _ilr.collect_capability_snapshot()
        _prev = _ilr.load_state()
        if _ilr.HOLD_DIR.exists():
            _tag_r = _ilr.tag_hold_tickets(_ilr.HOLD_DIR, apply=not a.dry_run, cap_fp=_snap["combined_fp"])
            _ret_r = _ilr.check_and_retry(_ilr.HOLD_DIR, _ilr.WAIT_DIR, _snap, _prev, apply=not a.dry_run)
            if not a.dry_run:
                _ilr.save_state(_snap, _tag_r, _ret_r)
            imp_res = {"tag": _tag_r, "retry": _ret_r}
    except Exception:
        pass

    cands = {
        "time": time_c[:CAP],
        "bak": ([("고아 bak", x) for x in orphans[:CAP]] + [("사라진 def", x) for x in lost]),
        "big": big,
        "dup": ([("같은 시각", x) for x in dup_cal] + [("같은 실행", x) for x in dup_ex]),
        "hold": hold,
    }
    _arch_n, _arch_b = bak_archive_summary()
    counts = {"t1": len(time_c), "t2": len(orphans) + len(lost), "big": len(big),
              "bak_archive_n": _arch_n, "bak_archive_mb": round(_arch_b / 1048576),
              "dup_cal": len(dup_cal), "dup_exec": len(dup_ex), "hold": len(hold),
              "impossible_retried": len(imp_res["retry"].get("retried", []))}
    fp = fingerprint([counts, cands])
    total = counts["t1"] + counts["t2"] + counts["big"] + counts["dup_cal"] + counts["dup_exec"] + counts["hold"]
    body = render(counts, cands, now_dt)
    if a.print:
        print(body)

    prev = {}
    try:
        prev = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        pass
    today = now_dt.strftime("%Y%m%d")
    prop_out = PROP / ("auto_structure_xray_%s.md" % today)
    wrote = []
    if not a.dry_run:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"ts": now_dt.isoformat(timespec="seconds"), "fingerprint": fp,
                                     "counts": counts, "candidates": cands},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
        if SHARE.exists():
            SUMMARY.write_text(body, encoding="utf-8")
            wrote.append(str(SUMMARY))
        # 제안함: 하루 1건, 지문이 바뀐 날만 — 기존 doc_lint 와 같은 규칙
        if total > 0 and not prop_out.exists() and prev.get("fingerprint") != fp:
            prop_out.write_text(_proposal(counts, cands, now_dt, fp, body), encoding="utf-8")
            wrote.append(str(prop_out))
    print("XRAY total=%d %s fingerprint=%s wrote=%d %s" % (
        total, json.dumps(counts, ensure_ascii=False), fp, len(wrote),
        (" ".join(os.path.basename(w) for w in wrote)) if wrote else ("(dry-run)" if a.dry_run else "nochange")))
    return 0


def _proposal(counts, cands, now_dt, fp, body):
    return "\n".join([
        "---",
        'title: "[구조건강검진] %d건 — 비대 파일 %d · 시간 잔재 %d · bak 잔부품 %d · 보류 고우선 %d"' % (
            counts["t1"] + counts["t2"] + counts["big"] + counts["dup_cal"] + counts["dup_exec"] + counts["hold"],
            counts["big"], counts["t1"], counts["t2"], counts["hold"]),
        "author: structure_xray.py (자동)",
        'created: "%s"' % now_dt.isoformat(timespec="seconds"),
        'category: "구조개선"',
        'status: "제안"',
        "fingerprint: \"%s\"" % fp,
        "---",
        "",
        body,
        "",
        "## 총괄팀이 할 일",
        "가장 효과 큰 1~2건을 골라 5-Why 근거·쉬운 비유와 함께 `제안함/` 에 정식 제안으로 올린다.",
    ])


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
