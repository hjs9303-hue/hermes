#!/usr/bin/env python3
"""Unified 0-token skill & document hygiene scanner (shared standard: skills/skill-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/skill_bug_scan.py
  python3 ~/.hermes/scripts/skill_bug_scan.py --json
"""
import collections
import json
import os
import pathlib
import re
import sys
import time


def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/skills").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"


H = _resolve_hermes_home()
NAS_SHARED = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/00_공용스킬_통합.md")
RETIRED_PAT = re.compile(r"\b(muse_3|gemini_2|gemini_3)\b|아카이브/")
REQUIRED_5_RULES = (
    "지우님 체감 보고 규칙",
    "3단계 구조개혁 대원칙",
    "팀 릴레이 & 불만함 규약",
    "UI 6대 절대 검수 & 데이터 가드",
    "공부앱·투자앱 도메인 원칙",
)


def run_scan() -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)

    # 1) Retired names residual in active skills & core docs
    targets = [H / "CORE.md", H / "skills/INDEX.md"]
    skills_dir = H / "skills"
    if skills_dir.exists():
        for sp in sorted(skills_dir.glob("*/SKILL.md")):
            if any(x in str(sp) for x in (".archive", "archive", "스킬_원본보관")):
                continue
            targets.append(sp)

    skill_names = collections.defaultdict(list)
    link_pat = re.compile(r"\]\((/[^)#\s]+)\)")
    name_pat = re.compile(r"^name:\s*([^\s]+)", re.MULTILINE)

    seen = sum(1 for tp in targets if tp.exists())
    for tp in targets:
        if not tp.exists():
            continue
        try:
            txt = tp.read_text(encoding="utf-8", errors="ignore")
            rel = str(tp.relative_to(H)) if str(tp).startswith(str(H)) else str(tp)
            m = RETIRED_PAT.search(txt)
            if m:
                hits["retired_names_residual"].append(f"{rel}:{m.group(0)}")
            if tp.name == "SKILL.md":
                nm = name_pat.search(txt[:400])
                if nm:
                    skill_names[nm.group(1).strip()].append(rel)
                for lm in link_pat.finditer(txt):
                    lpath = pathlib.Path(lm.group(1))
                    if not lpath.exists():
                        hits["broken_skill_link"].append(f"{rel}:{lm.group(1)}")
        except OSError:
            pass

    for sname, paths in skill_names.items():
        if len(paths) > 1:
            hits["duplicate_skill_name"].append(f"{sname}:{'|'.join(paths[:3])}")

    # 2) Shared skill 5 rules consistency check
    if not NAS_SHARED.exists():
        hits["shared_skill_5rules_mismatch"].append("missing:00_공용스킬_통합.md")
    else:
        try:
            stxt = NAS_SHARED.read_text(encoding="utf-8", errors="ignore")
            for rule in REQUIRED_5_RULES:
                if rule not in stxt:
                    hits["shared_skill_5rules_mismatch"].append(f"missing_rule:{rule}")
            if NAS_SHARED.stat().st_size > 6000:
                hits["shared_skill_5rules_mismatch"].append(f"size_over_6000B:{NAS_SHARED.stat().st_size}")
        except OSError as e:
            hits["shared_skill_5rules_mismatch"].append(f"read_err:{str(e)[:40]}")

    keys = ("retired_names_residual", "duplicate_skill_name", "broken_skill_link", "shared_skill_5rules_mismatch")
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    # 261231-786 체크2: 적발이 있어도 ok=True/rc0 거짓통과 금지.
    #   빈입력(seen=0)=못봤다(NOT_SEEN). 롤백 SKILL_BUG_SCAN_HONEST_V1=0 (구 ok=True/rc0).
    honest = str(os.environ.get("SKILL_BUG_SCAN_HONEST_V1", "1")).strip().lower() not in ("0", "false", "off", "no")
    total_hits = sum(len(hits[k]) for k in keys)
    ok = (total_hits == 0 and seen > 0) if honest else True
    return {
        "ok": ok,
        "seen": seen,
        "total_hits": total_hits,
        "not_seen": bool(honest and seen == 0),
        "honest": honest,
        "elapsed_ms": elapsed_ms,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    as_json = "--json" in sys.argv[1:]
    res = run_scan()
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"SKILL_BUG_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    if not res.get("honest", True):
        return 0
    if res.get("not_seen"):
        return 2
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
