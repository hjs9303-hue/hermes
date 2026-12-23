#!/usr/bin/env python3
"""0토큰 도구 우선순위 vs 빼기후보 자동 분류·집계 (O(1) 고속)"""
import re, time
from collections import Counter
from pathlib import Path

SCR = Path.home() / ".hermes/scripts"
SYS = Path.home() / ".config/systemd/user"
OUT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/도구_활용_자동집계.md")

now = time.time()
cutoff_7d = now - 7 * 86400

tok_cnt = Counter()
systemd_refs = set()

if SYS.exists():
    for f in SYS.glob("*"):
        if f.is_file() and f.suffix in (".service", ".timer") and ".bak" not in f.name:
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
                words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", txt))
                tok_cnt.update(words)
                if f.suffix == ".service":
                    systemd_refs.update(words)
            except Exception:
                pass

if SCR.exists():
    for f in SCR.glob("*"):
        if f.is_file() and f.suffix in (".py", ".sh") and ".bak" not in f.name:
            try:
                tok_cnt.update(set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", f.read_text(encoding="utf-8", errors="ignore"))))
            except Exception:
                pass

# 참조 보호: 다른 스크립트가 import/호출하는 이름, 그리고 이 파일을 가리키는 심링크
referenced_names = set()
symlink_targets = set()
for f in list(SCR.glob("**/*")) + list((Path.home() / ".hermes/services/runtime/dashboard").glob("*.py")):
    try:
        if f.is_symlink():
            symlink_targets.add(Path(f.resolve()).name)
            continue
        if f.is_file() and f.suffix in (".py", ".sh"):
            t = f.read_text(encoding="utf-8", errors="ignore")
            referenced_names.update(re.findall(r"(?:from|import)\s+([A-Za-z_][A-Za-z0-9_]*)", t))
            referenced_names.update(re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\.py", t))
    except Exception:
        pass

core, prune = [], []
for p in sorted(SCR.glob("*.py")):
    if ".bak" in p.name:
        continue
    st = p.stat()
    stem = p.stem
    name = p.name
    in_systemd = stem in systemd_refs
    called = tok_cnt.get(stem, 0) >= 2
    recent = st.st_mtime >= cutoff_7d
    if in_systemd:
        core.append((name, "systemd참조"))
    elif stem in referenced_names or name in symlink_targets:
        core.append((name, "참조·심링크보호"))
    elif called or recent:
        core.append((name, "호출중" if called else "최근7일"))
    else:
        days = int((now - st.st_mtime) / 86400)
        prune.append((name, f"{days}일미사용·미호출"))

lines = [
    "# 도구 활용 · 빼기 후보 자동 집계 (0토큰)",
    f"- 갱신: {time.strftime('%Y-%m-%d %H:%M:%S')}",
    f"- **핵심(우선순위)**: {len(core)}개 · **빼기 후보**: {len(prune)}개",
    "",
    "## 빼기 후보 (어디서도 안 부르고 7일 이상 지난 스크립트)",
]
for n, r in prune[:40]:
    lines.append(f"- `{n}` ({r})")
if not prune:
    lines.append("- 없음")

lines += ["", "## 핵심 사용 중 (상위 25개)"]
for n, r in core[:25]:
    lines.append(f"- `{n}` ({r})")

OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"TOOL_AUDIT core={len(core)} prune={len(prune)} systemd_protected={sum(1 for _, r in core if r=='systemd참조')}")
