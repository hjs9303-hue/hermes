#!/usr/bin/env python3
"""run_21st_design_check.py — 0원 로컬 디자인 검사 1명령 래퍼 (경고 전용 · rc=0)

사용:
  python3 ~/.hermes/scripts/run_21st_design_check.py
  python3 ~/.hermes/scripts/run_21st_design_check.py <html 파일...>
  python3 ~/.hermes/scripts/run_21st_design_check.py --json [<html 파일...>]

하는 일:
  1) 21st check --json <html> 을 실행해 errors/warnings/suggestions·점수·룰별 건수를 요약
  2) ~/.hermes/shared/design_modules/taste_system_21st/design-bug-bot-rules.json 의
     임계값(룰 10개: 버튼 12px·터치 40px·대비 4.5 등)을 함께 출력
  3) 경고 전용: 어떤 결과가 나와도 종료 코드는 항상 0 (--json 출력 포함)

기본 대상: /home/fred9303/.hermes/services/runtime/dashboard/taste-viewer/index.html
되돌리기: 이 파일 하나 삭제.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path("/home/fred9303/.hermes/shared/design_modules/taste_system_21st")
RULES_FILE = BASE_DIR / "design-bug-bot-rules.json"
DEFAULT_TARGET = Path("/home/fred9303/.hermes/services/runtime/dashboard/taste-viewer/index.html")
VIEWER_URL = "http://127.0.0.1:8082/taste-viewer/"


def find_21st() -> str | None:
    env = os.environ.get("TWENTY_FIRST_BIN", "").strip()
    for cand in (env, shutil.which("21st"),
                 str(Path.home() / ".local/lib/node/bin/21st"),
                 "/home/fred9303/.local/lib/node/bin/21st"):
        if cand and Path(cand).exists():
            return cand
    return None


def load_rules() -> dict:
    try:
        return json.loads(RULES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def parse_json_output(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass
    a, b = text.find("{"), text.rfind("}")
    if a != -1 and b > a:
        try:
            return json.loads(text[a:b + 1])
        except Exception:
            return None
    return None


def run_check(binary: str, target: Path, timeout_s: int = 90) -> dict:
    started = time.monotonic()
    out: dict = {
        "target": str(target), "ok": False, "duration_s": 0.0,
        "errors": 0, "warnings": 0, "suggestions": 0,
        "filesReviewed": 0, "findings": [], "groups": [],
        "raw_error": None, "cli_rc": None,
    }
    try:
        proc = subprocess.run(
            [binary, "check", "--json", target.name],
            cwd=str(target.parent), capture_output=True, text=True, timeout=timeout_s,
        )
        out["cli_rc"] = proc.returncode
        data = parse_json_output(proc.stdout) or parse_json_output(proc.stderr)
        if not data:
            out["raw_error"] = ((proc.stderr or proc.stdout or "").strip()[:400] or "빈 출력")
            return out
        summary = data.get("summary") or {}
        out["errors"] = int(summary.get("errors") or 0)
        out["warnings"] = int(summary.get("warnings") or 0)
        out["suggestions"] = int(summary.get("suggestions") or 0)
        out["filesReviewed"] = int(data.get("filesReviewed") or 0)
        findings = data.get("findings") or []
        out["findings"] = findings
        grouped: dict[tuple[str, str], dict] = {}
        for f in findings:
            rid = str(f.get("ruleId") or "unknown")
            sev = str(f.get("severity") or "info")
            g = grouped.setdefault((sev, rid), {"severity": sev, "ruleId": rid, "count": 0, "lines": [], "message": str(f.get("message") or "")})
            g["count"] += 1
            if f.get("line") is not None and len(g["lines"]) < 8:
                g["lines"].append(int(f.get("line")))
        order = {"error": 0, "warning": 1, "suggestion": 2, "info": 3}
        out["groups"] = sorted(grouped.values(), key=lambda g: (order.get(g["severity"], 9), -g["count"], g["ruleId"]))
        out["ok"] = True
    except subprocess.TimeoutExpired:
        out["raw_error"] = f"21st check 시간초과({timeout_s}초)"
    except Exception as exc:  # noqa: BLE001
        out["raw_error"] = f"{type(exc).__name__}: {exc}"
    finally:
        out["duration_s"] = round(time.monotonic() - started, 2)
    return out


def score_of(rules: dict, errors: int, warnings: int, suggestions: int) -> int:
    # design-bug-bot-rules.json scoring.formula: max(0, 100 - errors*15 - warnings*5 - suggestions*1)
    return max(0, 100 - errors * 15 - warnings * 5 - suggestions * 1)


def threshold_text(rule: dict) -> str:
    th = rule.get("threshold") or {}
    if not isinstance(th, dict) or not th:
        return "-"
    unit = str(th.get("unit", "") or "")
    val = th.get("value", "?")
    if unit in ("ratio", "rgb"):
        return f"{th.get('metric', '?')} {th.get('op', '?')} {val} ({unit})"
    return f"{th.get('metric', '?')} {th.get('op', '?')} {val}{unit}"


def render_text(rules: dict, results: list[dict], elapsed: float) -> str:
    scoring = rules.get("scoring") or {}
    pass_grade = scoring.get("pass_grade", 90)
    lines: list[str] = []
    lines.append("=== 21st 디자인 검사 요약 (경고 전용 · rc=0) ===")
    lines.append(f"룰셋: {RULES_FILE}  (mode={rules.get('mode', 'warn_only')} · blocking={rules.get('blocking', False)})")
    lines.append("")
    for r in results:
        tgt = r["target"]
        lines.append(f"[대상] {tgt}")
        if not r["ok"]:
            lines.append(f"  21st check 실행 실패/해석 불가: {r['raw_error']}  ({r['duration_s']}초)")
            lines.append("")
            continue
        sc = score_of(rules, r["errors"], r["warnings"], r["suggestions"])
        grade = "통과" if sc >= pass_grade else f"기준({pass_grade}) 미만 · 경고 전용"
        lines.append(f"  21st check: 파일 {r['filesReviewed']}개 · errors {r['errors']} · warnings {r['warnings']} · suggestions {r['suggestions']} · 점수 {sc}/100 ({grade}) · {r['duration_s']}초")
        if r["groups"]:
            for g in r["groups"]:
                ln = (" · 줄 " + ",".join(str(x) for x in g["lines"])) if g["lines"] else ""
                lines.append(f"    - [{g['severity']}] {g['ruleId']} × {g['count']}{ln}")
        else:
            lines.append("    - finding 0건")
        lines.append("")
    lines.append(f"[design-bug-bot-rules.json 임계값] 룰 {len(rules.get('rules') or [])}개 · 점수식 {scoring.get('formula', '-')} · 합격선 {pass_grade}")
    for rule in (rules.get("rules") or []):
        ak = rule.get("audit_key") or "-"
        auto = "auto" if rule.get("auto") else "manual"
        lines.append(f"  - {rule.get('ruleId', '?')} | {rule.get('severity', '?')} | {threshold_text(rule)} | audit_key={ak} | {auto}")
    lines.append("")
    lines.append(f"뷰어: {VIEWER_URL}  ·  총 {elapsed:.2f}초  ·  종료코드 0 (경고 전용)")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    t0 = time.monotonic()
    as_json = "--json" in argv
    args = [a for a in argv if not a.startswith("--")]
    targets = [Path(a).expanduser().resolve() for a in args] if args else [DEFAULT_TARGET]
    rules = load_rules()
    binary = find_21st()
    results: list[dict] = []
    if not binary:
        for t in targets:
            results.append({"target": str(t), "ok": False, "duration_s": 0.0,
                            "errors": 0, "warnings": 0, "suggestions": 0,
                            "filesReviewed": 0, "findings": [], "groups": [],
                            "raw_error": "21st CLI 없음(경로 확인: ~/.local/lib/node/bin/21st)", "cli_rc": None})
    else:
        for t in targets:
            if not t.is_file():
                results.append({"target": str(t), "ok": False, "duration_s": 0.0,
                                "errors": 0, "warnings": 0, "suggestions": 0,
                                "filesReviewed": 0, "findings": [], "groups": [],
                                "raw_error": "대상 파일 없음", "cli_rc": None})
                continue
            results.append(run_check(binary, t))
    elapsed = time.monotonic() - t0
    if as_json:
        print(json.dumps({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "elapsed_s": round(elapsed, 2),
            "rules_file": str(RULES_FILE),
            "rules_count": len(rules.get("rules") or []),
            "results": results,
            "warn_only": True,
            "rc": 0,
        }, ensure_ascii=False, indent=2))
    else:
        print(render_text(rules, results, elapsed))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — 경고 전용: 어떤 오류에도 rc=0
        print(f"[run_21st_design_check] 경고: {type(exc).__name__}: {exc} (경고 전용 rc=0)", file=sys.stderr)
        raise SystemExit(0)
