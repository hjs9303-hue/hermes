#!/usr/bin/env python3
"""evidence_link_audit — 조사지도 증거 주소 끊김 전수 검사 (AA080, 0토큰)
사용: python3 evidence_link_audit.py [--help]
- 조사지도 *.md에서 옛 브릿지 주소, :8082를 API로 쓴 표기, 존재하지 않는 /mnt·~/ 경유 증거 경로를 센다.
- 읽기 전용. 고치지 않는다. 종료코드: 끊김 있으면 1, 없으면 0, 잘못된 인자 2.
"""
import pathlib, re, sys
if any(a in ("-h", "--help") for a in sys.argv[1:]):
    print(__doc__); raise SystemExit(0)
if sys.argv[1:]:
    print(__doc__, file=sys.stderr); raise SystemExit(2)
BASE = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도")
old_addr = broken = api8082 = files = 0
examples = []
for p in sorted(BASE.glob("*.md")):
    files += 1
    t = p.read_text(errors="ignore")
    old_addr += t.count("jiwoo-server")
    api8082 += len(re.findall(r":8082/(?:exec|events|queue|tickets)", t))
    for m in re.finditer(r"(/mnt/nas_10tb/[^\s`\"'()\[\]<>]+|~/\.hermes/[^\s`\"'()\[\]<>]+)", t):
        raw = m.group(1).rstrip(".,;:")
        raw = raw.split(":")[0] if raw.rsplit(":",1)[-1].isdigit() else raw
        path = pathlib.Path(raw.replace("~", str(pathlib.Path.home()), 1)) if raw.startswith("~") else pathlib.Path(raw)
        if "*" in raw or "{" in raw:
            continue
        if not path.exists():
            broken += 1
            if len(examples) < 15:
                examples.append(f"{p.name}: {raw}")
print(f"files={files} old_addr={old_addr} api8082={api8082} broken_paths={broken}")
for e in examples:
    print("BROKEN", e)
raise SystemExit(1 if broken else 0)
