#!/usr/bin/env python3
"""261222-68 표시이름 표 전수 점검 검사기 (keyring_3).
- 정본: 공유/team_registry.json names_kr (18명) + ~/.hermes/registry/teams.json retired_display_names (2개)
- 스캔: ~/.hermes/scripts, dashboard (py/js/html), 하드코딩 표(2개 이상 이름쌍) 전수
- 판정: 표 개수·파일 수·충돌 키 목록·한곳 파생(퇴역이름 reader 수)
"""
import os, re, json, sys

REG = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/team_registry.json"
TEAMS = os.path.expanduser("~/.hermes/registry/teams.json")
ROOTS = [os.path.expanduser("~/.hermes/scripts"),
         os.path.expanduser("~/.hermes/services/runtime/dashboard")]
PAIR = re.compile(r"""['"]?([a-z][a-z0-9_]{2,20})['"]?\s*:\s*['"]([가-힣][가-힣0-9A-Za-z ]*)['"]""")
KR = ("키링", "피클", "뮤즈", "헤르메스", "큐잉", "제미나이")

reg = json.load(open(REG, encoding="utf-8"))
canon = reg.get("names_kr", {})
teams = json.load(open(TEAMS, encoding="utf-8"))
retired = teams.get("retired_display_names", {})
known = dict(canon); known.update(retired)

tables = []
for root in ROOTS:
    for dp, dn, fn in os.walk(root):
        if any(x in dp for x in ("__pycache__", "_staging", "/backup", "backup_evidence", "/tests")):
            continue
        for f in fn:
            if not f.endswith((".py", ".js", ".html")):
                continue
            p = os.path.join(dp, f)
            try:
                t = open(p, encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            m = {}
            for line in t.splitlines():
                for k, v in PAIR.findall(line):
                    if (k in known or k in canon) and any(x in v for x in KR):
                        m.setdefault(k, v)
            if len(m) >= 4:
                tables.append((p, m))

conf = {}
for p, m in tables:
    for k, v in m.items():
        exp = known.get(k)
        if exp and v.replace(" ", "") != exp.replace(" ", ""):
            conf.setdefault(k, []).append((os.path.basename(p), v))

# 한곳 파생: retired_display_names 를 읽는 자리
readers = []
for root in ROOTS:
    for dp, dn, fn in os.walk(root):
        if "__pycache__" in dp or "_staging" in dp:
            continue
        for f in fn:
            if not f.endswith(".py"):
                continue
            p = os.path.join(dp, f)
            try:
                t = open(p, encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            if "retired_display_names" in t:
                readers.append(p)

out = {
    "canon_names": len(canon),
    "retired_names": retired,
    "tables": len(tables),
    "table_files": len({p for p, _ in tables}),
    "conflict_keys": {k: len(v) for k, v in sorted(conf.items())},
    "conflict_detail": {k: sorted(set(v)) for k, v in sorted(conf.items())},
    "retired_readers": readers,
    "ok": len(readers) >= 2 and len(tables) >= 1,
}
print(json.dumps(out, ensure_ascii=False, indent=1))
sys.exit(0 if out["ok"] else 1)
