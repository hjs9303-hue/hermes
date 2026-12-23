import os

KB = "/home/fred9303/.hermes/governance/knowledge"
OUT = os.path.join(KB, "INDEX.md")

cats = sorted([d for d in os.listdir(KB)
               if os.path.isdir(os.path.join(KB, d)) and d != "_migration_backup"])

order = ["LESSON", "DECISION", "MISJUDGMENT", "VERIFY", "INCIDENT",
         "OBSERVATION", "DESIGN", "ARCHITECTURE"]
cats_sorted = sorted(cats, key=lambda c: order.index(c) if c in order else 99)

lines = []
lines.append("# 공용 지식 보관소 (Knowledge Base) — INDEX")
lines.append("")
lines.append("> 자동 생성 목차. 모든 봇이 세션 시작 시 이 목차를 공유 지식으로 읽음.")
lines.append("> 실제 파일은 `governance/knowledge/<분류>/` 에 있음. 필요 시 검색해서 읽을 것.")
lines.append("")

total_files = 0
total_bytes = 0
for cat in cats_sorted:
    cpath = os.path.join(KB, cat)
    files = []
    for r, ds, fs in os.walk(cpath):
        for f in fs:
            if f.endswith(".md"):
                p = os.path.join(r, f)
                try:
                    sz = os.path.getsize(p)
                except OSError:
                    sz = 0
                files.append((f, sz, os.path.getmtime(p)))
                total_files += 1
                total_bytes += sz
    files.sort(key=lambda x: -x[2])
    lines.append(f"## {cat} ({len(files)}개 / {total_bytes//1024}KB)")
    for f, sz, _ in files[:5]:
        lines.append(f"  - {f} ({sz//1024}KB)")
    if len(files) > 5:
        lines.append(f"  - ... 외 {len(files)-5}개")
    lines.append("")

content = "\n".join(lines)
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write(content)
print(f"[FAIL][WARN]D[ERROR]X 생성: {[ERROR][TIMEOUT][ALERT]} ({len(content)} bytes, {total_files}개 파일 / {total_bytes//1024}[PASS]B)")
