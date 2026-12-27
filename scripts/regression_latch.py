#!/usr/bin/env python3
"""regression_latch.py — 261227-455 Regression Latch (최소 연동 · 0토큰 · 읽기 전용 검사).

한 번 실패해 고친 핵심 버그를 ~/.hermes/state/regression_latch.json 에 영구 목록으로 두고,
`check` 로 다시 어겨지지 않았는지 확인한다(새 데몬 0 · 새 타이머 0).
재발(guard FAIL)하면 기존 오답노트 래치 zr_modules/qa_ratchet_guards.latch_regression →
~/.hermes/state/regression_cases.json 에 자동 편입한다(새 저장소 0 · 같은 사례는 hits 만 증가).

롤백: REGRESSION_LATCH_V1=0 → 검증·편입 생략(rc 0, skipped).
환경: REGRESSION_LATCH_PATH — 목록 경로 재정의(시험용)

사용:
  python3 regression_latch.py check [--json] [--no-enroll]
  python3 regression_latch.py list  [--json]
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

SCHEMA = "regression_latch_v1"


def _on() -> bool:
    v = os.environ.get("REGRESSION_LATCH_V1", "1")
    return str(v).strip().lower() not in ("0", "false", "off", "no", "")


def latch_path() -> Path:
    p = os.environ.get("REGRESSION_LATCH_PATH")
    if p:
        return Path(p)
    return Path.home() / ".hermes" / "state" / "regression_latch.json"


def load_latch(path: Path | None = None) -> dict:
    p = Path(path) if path else latch_path()
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), list):
        raise ValueError("regression_latch.json 형식 오류(cases 배열 없음)")
    return raw


def check_guard(guard: dict) -> tuple[bool, str]:
    """guard 를 읽기 전용으로 확인한다. 종류: forbidden_regex / required_regex."""
    if not isinstance(guard, dict):
        return False, "guard 없음"
    kind = str(guard.get("kind") or "")
    pattern = str(guard.get("pattern") or "")
    files = guard.get("files") or []
    if isinstance(files, str):
        files = [files]
    if not files or not pattern:
        return False, "guard 불완전(파일/패턴 누락)"
    try:
        rx = re.compile(pattern, re.M)
    except re.error as ex:
        return False, "정규식 오류: %s" % ex
    missing, hits = [], []
    for fp in files:
        p = Path(os.path.expanduser(str(fp)))
        if not p.is_file():
            missing.append(str(fp))
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError as ex:
            return False, "읽기 실패 %s: %s" % (fp, ex)
        if rx.search(txt):
            hits.append(str(fp))
    if kind == "forbidden_regex":
        if missing:
            return False, "파일 없음: " + ", ".join(missing)
        if hits:
            return False, "금지 패턴 재등장: " + ", ".join(hits)
        return True, "금지 패턴 0 (%d파일)" % len(files)
    if kind == "required_regex":
        if missing:
            return False, "파일 없음: " + ", ".join(missing)
        if len(hits) == len(files):
            return True, "필수 패턴 확인 (%d파일)" % len(files)
        lost = [f for f in files if f not in hits]
        return False, "필수 패턴 사라짐: " + ", ".join(lost)
    return False, "알 수 없는 guard kind: %r" % kind


def _enroll(case: dict, why: str) -> dict:
    """재발 사례 1건을 기존 오답노트 래치(regression_cases.json)로 편입한다."""
    scripts = Path.home() / ".hermes" / "scripts"
    for d in (str(scripts), str(scripts / "zr_modules")):
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        import qa_ratchet_guards as qrg  # type: ignore
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "detail": "qa_ratchet_guards import 실패: %s" % ex}
    cid = str(case.get("id") or "")
    payload = {
        "ticket_id": str(case.get("ticket") or ""),
        "source": "regression_latch",
        "guard": cid,
        "reason": "regression_latch_recurred",
        "detail": ("%s 재발: %s" % (case.get("title") or cid, why))[:480],
        "replay": str(case.get("replay") or "")[:280],
        "verdict": "fail",
    }
    try:
        r = qrg.latch_regression(payload, source="regression_latch")
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "detail": "%s: %s" % (type(ex).__name__, ex)}
    return {"ok": bool(r.get("ok")), "id": r.get("id"), "added": r.get("added"),
            "hits": r.get("hits"), "detail": r.get("detail") or r.get("bypassed") or ""}


def check_all(path: Path | None = None, enroll: bool = True) -> dict:
    out = {
        "schema": "regression_latch_check_v1",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "latch_file": str(path or latch_path()),
        "checked": 0, "passed": 0, "failed": 0, "enrolled": 0,
        "results": [],
    }
    try:
        data = load_latch(path)
    except FileNotFoundError:
        out["status"] = "no_latch"
        return out
    except Exception as ex:  # noqa: BLE001
        out["status"] = "error"
        out["error"] = "%s: %s" % (type(ex).__name__, ex)
        return out
    for case in data.get("cases") or []:
        if not isinstance(case, dict):
            continue
        cid = str(case.get("id") or "")
        ok, detail = check_guard(case.get("guard") or {})
        res = {"id": cid, "title": str(case.get("title") or ""), "ok": ok, "detail": detail}
        out["checked"] += 1
        if ok:
            out["passed"] += 1
        else:
            out["failed"] += 1
            if enroll:
                e = _enroll(case, detail)
                res["enrolled"] = e
                if e.get("ok"):
                    out["enrolled"] += 1
        out["results"].append(res)
    out["status"] = "ok" if out["failed"] == 0 else "fail"
    return out


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args and not args[0].startswith("-") else "check"
    as_json = "--json" in args

    if not _on():
        if as_json:
            print(json.dumps({"status": "skipped", "bypassed": "REGRESSION_LATCH_V1=0"}, ensure_ascii=False))
        else:
            print("REGRESSION_LATCH status=skipped bypassed=REGRESSION_LATCH_V1=0")
        return 0

    if cmd == "list":
        try:
            data = load_latch()
        except Exception as ex:  # noqa: BLE001
            print("REGRESSION_LATCH error=%s: %s" % (type(ex).__name__, ex))
            return 2
        cases = [c for c in (data.get("cases") or []) if isinstance(c, dict)]
        if as_json:
            print(json.dumps(cases, ensure_ascii=False, indent=1))
        else:
            for c in cases:
                print("%s  %s" % (c.get("id"), c.get("title") or ""))
            print("REGRESSION_LATCH total=%d" % len(cases))
        return 0

    r = check_all(enroll="--no-enroll" not in args)
    if as_json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        for x in r.get("results") or []:
            print(("PASS " if x["ok"] else "FAIL ") + str(x.get("id")) + " — " + str(x.get("detail")))
        if r.get("status") == "error":
            print("REGRESSION_LATCH status=error error=%s" % r.get("error"))
        else:
            print("REGRESSION_LATCH status=%s checked=%d passed=%d failed=%d enrolled=%d"
                  % (r.get("status"), r.get("checked", 0), r.get("passed", 0),
                     r.get("failed", 0), r.get("enrolled", 0)))
    if r.get("status") == "error":
        return 2
    return 0 if r.get("failed", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
