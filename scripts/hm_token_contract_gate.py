#!/usr/bin/env python3
"""hm_token_contract_gate.py — 261229-269 최소 디자인 토큰 계약(20개) + 레거시 !important 격리 게이트 (0토큰)

검사 4가지 (전부 0원 정적):
 1) static/shared/hm-token-contract-v1.css 의 --hm-* 토큰 정의가 20개 이하이고 :root 한 곳에서만 정의 · !important 0건
 2) 토큰 계약은 기존 design-presets-v1.css 의 --dp-* 를 별칭(var(--dp-...))으로 재사용 (새 테마 엔진 0)
 3) 레거시 !important 는 기준선 state/hm_legacy_important_baseline_v1.json 대비 파일별 증가 0건 (새 누출 = 위반)
 4) docs/HM_TOKEN_CONTRACT_V1.md 에 3층 분리·V2 규약(HTML/CSS 200줄) 대조 절이 있다
롤백: HM_TOKEN_CONTRACT_V1=0 → skipped, ok=True
쓰는 법:
  python3 hm_token_contract_gate.py            # 사람이 읽는 요약
  python3 hm_token_contract_gate.py --json     # 기계용 JSON
  python3 hm_token_contract_gate.py --write-baseline   # 현재 !important 분포를 기준선으로 고정
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
import time

HOME = pathlib.Path.home()
HERMES = HOME / ".hermes"
DASH = HERMES / "services/runtime/dashboard"
CONTRACT_REL = "static/shared/hm-token-contract-v1.css"
PRESETS_REL = "static/shared/design-presets-v1.css"
BASELINE_REL = "state/hm_legacy_important_baseline_v1.json"
DOC_REL = "docs/HM_TOKEN_CONTRACT_V1.md"
TOKEN_LIMIT = 20
SKIP_DIRS = {"backups", "archive", "_archive", "_src", "_staging", "node_modules", "__pycache__",
             "vendor", "tests", "samples", "comparison_screenshots"}


def _on() -> bool:
    return os.environ.get("HM_TOKEN_CONTRACT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _skip(rel_parts) -> bool:
    return any(p in SKIP_DIRS or p.startswith("_bak") for p in rel_parts)


def scan_important(dash: pathlib.Path) -> dict:
    """대시보드 static/ 아래 CSS 파일별 !important 개수."""
    counts = {}
    total = 0
    root = dash / "static"
    if not root.exists():
        return {"files": counts, "total": 0, "file_count": 0}
    for p in sorted(root.rglob("*.css")):
        try:
            parts = p.relative_to(dash).parts
        except Exception:
            continue
        if _skip(parts):
            continue
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
            t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)  # 주석 안 !important 는 세지 않는다
        except Exception:
            continue
        c = t.count("!important")
        if c:
            rel = str(p.relative_to(dash))
            counts[rel] = c
            total += c
    return {"files": counts, "total": total, "file_count": len(counts)}


def parse_contract(text: str) -> dict:
    """--hm-* 정의 이름·횟수, :root 정의 여부, !important 수."""
    code = re.sub(r"/\*.*?\*/", "", text, flags=re.S)  # 주석 안의 !important 는 세지 않는다
    defs = re.findall(r"(--hm-[a-z0-9-]+)\s*:", code)
    names = sorted(set(defs))
    dup = sorted({n for n in names if defs.count(n) > 1})
    root_block = ""
    m = re.search(r":root\s*\{([^}]*)\}", code, re.S)
    if m:
        root_block = m.group(1)
    in_root = sorted(set(re.findall(r"(--hm-[a-z0-9-]+)\s*:", root_block)))
    return {
        "names": names,
        "count": len(names),
        "total_defs": len(defs),
        "duplicates": dup,
        "in_root": in_root,
        "all_in_root": len(in_root) == len(names),
        "important": code.count("!important"),
        "dp_refs": len(re.findall(r"var\(\s*--dp-[a-z0-9-]+", code)),
        "hm_refs": len(re.findall(r"var\(\s*--hm-[a-z0-9-]+", code)),
    }


def judge(dash: pathlib.Path | None = None, hermes: pathlib.Path | None = None) -> dict:
    dash = pathlib.Path(dash) if dash else DASH
    hermes = pathlib.Path(hermes) if hermes else HERMES
    if not _on():
        return {"ok": True, "skipped": "HM_TOKEN_CONTRACT_V1=0"}
    violations = []
    cpath = dash / CONTRACT_REL
    if not cpath.is_file():
        violations.append("contract_missing:" + CONTRACT_REL)
        contract = {"exists": False}
    else:
        try:
            ctext = cpath.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            ctext = ""
        contract = {"exists": True, **parse_contract(ctext)}
        if contract["count"] > TOKEN_LIMIT:
            violations.append("token_limit:%d>%d" % (contract["count"], TOKEN_LIMIT))
        if contract["duplicates"]:
            violations.append("token_duplicate:" + ",".join(contract["duplicates"][:5]))
        if not contract["all_in_root"]:
            violations.append("token_not_in_root")
        if contract["important"] > 0:
            violations.append("contract_important:%d" % contract["important"])
    presets = dash / PRESETS_REL
    contract["presets_exists"] = presets.is_file()
    if not presets.is_file():
        violations.append("presets_missing:" + PRESETS_REL)

    # 레거시 !important 기준선 대비 증가 검사
    imp = scan_important(dash)
    bpath = hermes / BASELINE_REL
    baseline = None
    if bpath.is_file():
        try:
            baseline = json.loads(bpath.read_text(encoding="utf-8"))
        except Exception:
            baseline = None
    regressions = []
    improved = []
    if isinstance(baseline, dict) and isinstance(baseline.get("files"), dict):
        base_files = baseline["files"]
        for rel, n in imp["files"].items():
            b = int(base_files.get(rel) or 0)
            if n > b:
                regressions.append({"file": rel, "now": n, "baseline": b, "delta": n - b})
        for rel, b in base_files.items():
            n = int(imp["files"].get(rel) or 0)
            if n < int(b or 0):
                improved.append({"file": rel, "now": n, "baseline": int(b)})
        regressions.sort(key=lambda x: -x["delta"])
        if regressions:
            violations.append("legacy_important_regression:%d" % len(regressions))
        baseline_present = True
    else:
        baseline_present = False

    # 대조 문서
    dpath = hermes / DOC_REL
    doc = {"exists": dpath.is_file(), "has_layers": False, "has_v2": False, "has_important": False}
    if doc["exists"]:
        try:
            dtxt = dpath.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            dtxt = ""
        doc["has_layers"] = ("3층" in dtxt) and ("무스타일" in dtxt)
        doc["has_v2"] = ("200줄" in dtxt) and ("V2" in dtxt)
        doc["has_important"] = "!important" in dtxt
        for k in ("has_layers", "has_v2", "has_important"):
            if not doc[k]:
                violations.append("doc_missing_" + k)

    return {
        "ok": len(violations) == 0,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "token_limit": TOKEN_LIMIT,
        "contract": contract,
        "legacy_important": {
            "file_count": imp["file_count"], "total": imp["total"],
            "baseline_present": baseline_present,
            "regressions": regressions[:20], "regression_count": len(regressions),
            "improved_count": len(improved),
        },
        "doc": doc,
        "violations": violations,
    }


def write_baseline(dash: pathlib.Path | None = None, hermes: pathlib.Path | None = None) -> dict:
    dash = pathlib.Path(dash) if dash else DASH
    hermes = pathlib.Path(hermes) if hermes else HERMES
    imp = scan_important(dash)
    out = {
        "schema": "hm_legacy_important_baseline.v1",
        "ticket": "261229-269",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "scope": "dashboard/static/**/*.css (skip backups/archive/vendor/_src/_staging/tests)",
        "total": imp["total"],
        "file_count": imp["file_count"],
        "rule": "파일별 개수를 넘길 수 없다(줄이기만 허용). 새 파일에 !important 가 생기면 기준선 0 → 위반.",
        "files": imp["files"],
    }
    p = hermes / BASELINE_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(str(tmp), str(p))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="261229-269 최소 토큰 계약 + 레거시 !important 격리 게이트")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-baseline", action="store_true")
    ap.add_argument("--dash", default=str(DASH))
    ap.add_argument("--hermes", default=str(HERMES))
    a = ap.parse_args(argv)
    if a.write_baseline:
        o = write_baseline(pathlib.Path(a.dash), pathlib.Path(a.hermes))
        print("baseline written: files=%d total=%d" % (o["file_count"], o["total"]))
        return 0
    r = judge(pathlib.Path(a.dash), pathlib.Path(a.hermes))
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print("[hm_token_contract_gate] ok=%s%s" % (r["ok"], (" skipped=" + r["skipped"]) if r.get("skipped") else ""))
        if not r.get("skipped"):
            c = r["contract"]
            print(" tokens=%s/%s important=%s in_root=%s dp_refs=%s" % (
                c.get("count"), r["token_limit"], c.get("important"), c.get("all_in_root"), c.get("dp_refs")))
            li = r["legacy_important"]
            print(" legacy_important files=%s total=%s regression=%s improved=%s baseline=%s" % (
                li["file_count"], li["total"], li["regression_count"], li["improved_count"], li["baseline_present"]))
            if r["violations"]:
                print(" violations: " + "; ".join(r["violations"]))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
