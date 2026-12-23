#!/usr/bin/env python3
# 261221 muse_4: 대기 티켓 조율 점검 (무토큰, 매일 1회)
# 오래된 대기·중복 제목/대상·선행 소멸·완료와 겹침·반납 고리를 탐지해
# 개입 후보 목록만 총괄팀에 보고한다. 자동 취소/수정은 하지 않는다.
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import pathlib, re, json, sys, subprocess, datetime, collections

ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
LOGD = pathlib.Path.home() / ".hermes/logs"
OLD_DAYS = 3

def meta(p):
    try:
        t = p.read_text(encoding="utf-8", errors="ignore")[:4000]
    except Exception:
        return {}
    m = {}
    for line in t.splitlines():
        mm = re.match(r'^([a-z_]+):\s*"?([^"\n]*)"?\s*$', line)
        if mm:
            m[mm.group(1)] = mm.group(2).strip()
        if line.strip() == "---" and m:
            break
    return m

def norm_title(s):
    s = re.sub(r'\[[^\]]*\]', '', s or '')
    s = re.sub(r'[^0-9a-z가-힣]', '', s.lower())
    return s

def tokens(s):
    return {w for w in re.split(r'[^0-9a-z가-힣]+', (s or '').lower()) if len(w) >= 2}

def parse_date(s):
    m = re.search(r'(20\d{2})-(\d{2})-(\d{2})', s or '')
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None

today = datetime.date.today()

# 전체 색인: id -> 폴더 집합, 완료 제목 색인(최근 60일)
index = {}
done_titles = {}   # norm_title -> (id, title)
done_token_list = []
for folder in ["대기", "진행중", "완료", "보류", "취소", "제안함"]:
    d = ROOT / folder
    if not d.exists():
        continue
    for p in d.rglob("*.md"):
        if ".bak" in p.name:
            continue
        m = meta(p)
        tid = m.get("id")
        if tid:
            index.setdefault(tid, set()).add(folder)
        if folder == "완료" and m.get("title"):
            try:
                age = (today - datetime.date.fromtimestamp(p.stat().st_mtime)).days
            except OSError:
                age = 999
            if age <= 60:
                nt = norm_title(m["title"])
                if nt:
                    done_titles.setdefault(nt, (tid or p.name, m["title"]))
                    done_token_list.append((tokens(m["title"]), tid or p.name, m["title"]))

waiting = []
for p in qdb_query.list_paths(ROOT, "대기"):
    if ".bak" in p.name:
        continue
    m = meta(p)
    m["_file"] = p.name
    try:
        m["_mtime"] = datetime.date.fromtimestamp(p.stat().st_mtime)
    except OSError:
        m["_mtime"] = today
    waiting.append(m)

cand = collections.defaultdict(list)  # 분류 -> [(id, 제목, 사유)]

# 1) 오래된 대기 (생성일 기준, 없으면 mtime)
for m in waiting:
    born = parse_date(m.get("created")) or m["_mtime"]
    age = (today - born).days
    if age >= OLD_DAYS:
        cand["오래된대기"].append((m.get("id", m["_file"]), m.get("title", ""), f"{age}일 경과"))

# 2) 중복 제목 (정규화 동일) / 같은 대상+제목 유사
by_title = collections.defaultdict(list)
for m in waiting:
    nt = norm_title(m.get("title"))
    if nt:
        by_title[nt].append(m)
for nt, ms in by_title.items():
    if len(ms) > 1:
        ids = ",".join(x.get("id", x["_file"]) for x in ms)
        cand["중복제목"].append((ids, ms[0].get("title", ""), f"{len(ms)}건 동일 제목"))
by_target = collections.defaultdict(list)
for m in waiting:
    tgt = (m.get("target_file") or "").strip()
    if tgt:
        by_target[tgt].append(m)
for tgt, ms in by_target.items():
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            a, b = tokens(ms[i].get("title")), tokens(ms[j].get("title"))
            if a and b and len(a & b) / len(a | b) >= 0.5 and norm_title(ms[i].get("title")) != norm_title(ms[j].get("title")):
                cand["중복대상"].append((f"{ms[i].get('id','?')},{ms[j].get('id','?')}",
                                        ms[i].get("title", ""), f"같은 대상 {pathlib.Path(tgt).name} + 제목 유사"))

# 3) 선행 소멸/취소
for m in waiting:
    deps = [x for x in re.split(r'[,;\s\[\]"]+', m.get("depends_on", "")) if re.match(r'^26\d{4}-', x)]
    for dep in deps:
        folders = index.get(dep)
        if not folders:
            cand["선행소멸"].append((m.get("id", m["_file"]), m.get("title", ""), f"선행 {dep} 없음"))
        elif folders == {"취소"}:
            cand["선행소멸"].append((m.get("id", m["_file"]), m.get("title", ""), f"선행 {dep} 취소됨"))

# 4) 이미 완료된 일과 겹침 (제목 동일 또는 토큰 유사도 0.8+)
for m in waiting:
    nt = norm_title(m.get("title"))
    if nt and nt in done_titles:
        did, dtitle = done_titles[nt]
        cand["완료겹침"].append((m.get("id", m["_file"]), m.get("title", ""), f"완료 {did} 와 동일 제목"))
        continue
    tk = tokens(m.get("title"))
    if len(tk) >= 3:
        for dt, did, dtitle in done_token_list:
            if dt and len(tk & dt) / len(tk | dt) >= 0.8:
                cand["완료겹침"].append((m.get("id", m["_file"]), m.get("title", ""), f"완료 {did} 와 유사: {dtitle[:40]}"))
                break

# 5) 반납 고리 (return_count 3+)
for m in waiting:
    try:
        rc = int(m.get("return_count") or 0)
    except ValueError:
        rc = 0
    if rc >= 3:
        cand["반납고리"].append((m.get("id", m["_file"]), m.get("title", ""), f"반납 {rc}회"))

total = sum(len(v) for v in cand.values())
lines = [f"# 대기 티켓 조율 점검 {today.isoformat()}",
         f"대기 {len(waiting)}건 · 개입 후보 {total}건 (자동 취소 없음, 총괄 판단용)", ""]
for cat in ["오래된대기", "중복제목", "중복대상", "선행소멸", "완료겹침", "반납고리"]:
    items = cand.get(cat, [])
    lines.append(f"## {cat} {len(items)}건")
    for tid, title, why in items[:30]:
        lines.append(f"- {tid} {title[:60]} — {why}")
    lines.append("")
report = LOGD / f"wait_audit_{today.strftime('%Y%m%d')}.md"
LOGD.mkdir(parents=True, exist_ok=True)
report.write_text("\n".join(lines), encoding="utf-8")
summary = {k: len(v) for k, v in cand.items()}
print(json.dumps({"waiting": len(waiting), "candidates": total, "by": summary,
                  "report": str(report)}, ensure_ascii=False))

if total and "--no-alert" not in sys.argv:
    top = []
    for cat in ["중복제목", "완료겹침", "선행소멸", "반납고리", "오래된대기"]:
        for tid, title, why in cand.get(cat, [])[:3]:
            top.append(f"[{cat}] {tid} {title[:40]} ({why})")
    msg = (f"[muse_4 조율점검] 대기 {len(waiting)}건 중 개입 후보 {total}건 "
           f"{summary}. 의미 소멸·중복·방향 변경 여부를 총괄이 판단해 개입하라. "
           f"자동 취소는 하지 않았다. 상세: {report}\n" + "\n".join(top[:10]))
    subprocess.run([sys.executable, str(pathlib.Path.home() / ".hermes/scripts/team_bus.py"),
                    "send", "#총괄", msg, "--from", "muse_4"],
                   capture_output=True, text=True, timeout=60)
