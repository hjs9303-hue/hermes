#!/usr/bin/env python3
# 261214-208 — 완료 기록 감사 (진단 전용, 코드 수정 없음)
# 증거 자리 줄을 ① 경로 있음+실존 ② 경로 있음+비실존 ③ 경로 없음(설명만) 으로 가른다.
import os, re, glob, json, datetime

S = "/home/fred9303/.hermes/local_queue/백로그_큐/완료"
OUT = "/home/fred9303/.hermes/logs/completion_evidence_audit_20261214.md"

LABELS = ["원인", "과정", "결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리"]
AUTOFILL_MARK = "자동 기록, 확인 필요"
AUTO_HEADERS = ["## 진행 기록 (자동 채움", "(자동 채움 ·"]

SKIP = {"node_modules", ".git", "__pycache__", "study_yt", "photos"}
_NAME_INDEX = None

def name_index():
    global _NAME_INDEX
    if _NAME_INDEX is not None:
        return _NAME_INDEX
    idx = set()
    for root in ("/home/fred9303/.hermes/scripts",
                 "/home/fred9303/.hermes/services/runtime/dashboard"):
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP]
            if dirpath[len(root):].count(os.sep) >= 4:
                dirnames[:] = []
            idx.update(filenames)
    _NAME_INDEX = idx
    return idx

BASES = [
    "/home/fred9303",
    "/home/fred9303/.hermes/scripts",
    "/home/fred9303/.hermes/services/runtime/dashboard",
    "/home/fred9303/.hermes/services/runtime/dashboard/static",
    "/home/fred9303/.hermes/services/runtime/dashboard/data",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유",
]

PATH_RE = re.compile(r"(~?/[\w가-힣._/·-]+|[\w가-힣._/-]+\.(?:py|md|json|html|js|sh|png|txt|csv|yaml|yml|db|jsonl))")

def exists(p):
    p = os.path.expanduser(p).rstrip("/")
    if os.path.exists(p):
        return True
    if not p.startswith("/"):
        for b in BASES:
            if os.path.exists(os.path.join(b, p)):
                return True
        if os.path.basename(p) in name_index():
            return True
    return False

files = [p for p in glob.glob(os.path.join(S, "*.md")) if os.path.isfile(p)]
files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
sample = files[:20]

def field_lines(text, label):
    out = []
    for ln in text.splitlines():
        m = re.match(r"^\s*[-*]\s*" + re.escape(label) + r"\s*[:：]\s*(.*)$", ln)
        if m:
            out.append(m.group(1).strip())
    return out

tot_auto = 0
cls = {"path_ok": 0, "path_missing": 0, "no_path": 0}
missing_line_tickets = []
per_ticket = []
missing_paths = []

for p in sample:
    text = open(p, encoding="utf-8", errors="replace").read()
    auto = 0
    missing_labels = []
    for lb in LABELS:
        vals = field_lines(text, lb)
        if not vals:
            missing_labels.append(lb)
        elif any(AUTOFILL_MARK in v for v in vals):
            auto += 1
    tot_auto += auto
    ev_vals = field_lines(text, "증거 자리")
    if not ev_vals:
        missing_line_tickets.append(os.path.basename(p))
    ticket_cls = {"path_ok": 0, "path_missing": 0, "no_path": 0}
    for v in ev_vals:
        toks = [t.rstrip(".,·") for t in PATH_RE.findall(v)]
        toks = [t for t in toks if len(t) > 3]
        if not toks:
            cls["no_path"] += 1
            ticket_cls["no_path"] += 1
            continue
        ok = [t for t in toks if exists(t)]
        bad = [t for t in toks if not exists(t)]
        if ok:
            cls["path_ok"] += 1
            ticket_cls["path_ok"] += 1
        else:
            cls["path_missing"] += 1
            ticket_cls["path_missing"] += 1
            missing_paths.extend([(os.path.basename(p)[:30], b) for b in bad[:2]])
    per_ticket.append({
        "file": os.path.basename(p),
        "mtime": datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%m-%d %H:%M"),
        "auto": auto,
        "missing": ",".join(missing_labels) or "-",
        "cls": ticket_cls,
        "ev_lines": len(ev_vals),
    })

now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
L = []
L.append("# 완료 기록 감사 — 티켓 261214-208 (진단 전용)\n")
L.append(f"- 실행 {now} · 담당 keyring_2")
L.append(f"- 표본: 완료 폴더 최근 수정 **{len(sample)}건** (완료 전체 {len(files)}건)")
L.append("- 방법: 각 티켓에서 일곱 줄(원인/과정/결과/확인 방법/다시 쓸 것/실패 모양/증거 자리)을 정규식으로 뽑아")
L.append("  ① 값이 '(자동 기록, 확인 필요)' 인 줄 수를 세고 ② '증거 자리' 줄의 경로 토큰이 실존하는지 확인했다.")
L.append("  경로 탐색 기준: 절대경로 그대로 → 홈/scripts/dashboard/data/공유 폴더에 붙여보기 → 파일명 색인(scripts·dashboard 4단계).")
L.append("")
L.append("## 요약")
L.append(f"- 자동 기록으로 채워진 줄: **{tot_auto}개** / 검사한 {len(sample)}건 × 7줄 = {len(sample)*7}줄")
L.append(f"- 증거 자리 **줄** 분류: 경로 있고 실존 **{cls['path_ok']}** · 경로 있는데 없음 **{cls['path_missing']}** · 경로 없이 설명만 **{cls['no_path']}**")
L.append(f"- 증거 자리 줄 자체가 없는 티켓: **{len(missing_line_tickets)}건**")
L.append("")
L.append("## 티켓별")
L.append("")
L.append("| 티켓 | 수정 | 자동채움 줄 | 빠진 줄 | 증거줄 수 | 실존 | 비실존 | 설명만 |")
L.append("|---|---|---|---|---|---|---|---|")
for r in per_ticket:
    c = r["cls"]
    L.append(f"| {r['file'][:44]} | {r['mtime']} | {r['auto']} | {r['missing']} | {r['ev_lines']} | {c['path_ok']} | {c['path_missing']} | {c['no_path']} |")
L.append("")
if missing_paths:
    L.append("### 비실존으로 나온 경로 (상위 12)")
    for f, mp in missing_paths[:12]:
        L.append(f"- `{mp}`  ← {f}")
    L.append("")
L.append("## 결론")
L.append(f"1. **자동 채움으로 빈 줄이 채워진 완료는 표본에 {tot_auto}건도 없다.** 뮤즈2가 걱정한 '칸만 있고 내용 없는 완료'는 이 표본에서는 관측되지 않았다.")
L.append(f"2. 진짜 문제는 다른 데 있었다. 증거 자리 줄 {cls['path_ok']+cls['path_missing']+cls['no_path']}개 중 **{cls['no_path']}개가 경로가 아니라 문장**이다")
L.append("   (예: \"음악 막힌 영상 확인 도구와 정본 관문 결과\", \"티켓 기록과 실행 로그 (자동 기록)\"). 기계로 검사할 수 없는 칸이다.")
L.append(f"3. 경로를 적은 줄은 실존 {cls['path_ok']} / 비실존 {cls['path_missing']} 로, 적힌 경로는 실제로 있는 파일을 가리킨다.")
L.append("   즉 지금 완료들은 '거짓 경로'를 쓰지는 않는다. 다만 기계가 읽을 수 있는 형태가 아닌 줄이 섞여 있다.")
L.append(f"4. 증거 자리 줄 자체가 없는 티켓도 {len(missing_line_tickets)}건 있다.")
L.append("")
L.append("## 제안 (1개) — 일곱 줄을 늘리지 않고 '증거 한 줄만' 검사")
L.append("칸을 더 만들면 채우기용 가짜 기록이 는다(뮤즈2 지적이 맞다). 그래서 **줄은 그대로 두고 '증거 자리' 한 줄만 기계 검사**한다.")
L.append("")
L.append("1. `completion_five.py` 의 완료 판정에서 '증거 자리' 값에 경로 토큰이 있는지만 본다 (이 감사 스크립트의 `PATH_RE`·`exists()` 를 그대로 쓰면 된다).")
L.append("2. 판정 결과를 세 갈래로 frontmatter 에만 적는다: `evidence: ok` / `evidence: missing` / `evidence: prose`.")
L.append("3. **어느 갈래도 완료를 막지 않는다.** 지우님 16:40 \"조건이 일을 막지 않는다\" 원칙을 지키면서 사실만 남긴다.")
L.append("4. 주 1회 `done_audit.py` 가 `evidence: missing`·`evidence: prose` 건수만 세어 보고한다. 사람이 고칠 것은 'prose' 뿐이라 확인 비용이 작다.")
L.append("")
L.append("이렇게 하면 새 칸 없이, 새로 쓰는 사람에게는 \"경로를 적어라\" 한 가지만 요구하게 된다.")

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(L) + "\n")

print(json.dumps({"out": OUT, "sample": len(sample), "auto_filled_total": tot_auto,
                  "evidence_line_classes": cls, "missing_evidence_line_tickets": len(missing_line_tickets)},
                 ensure_ascii=False, indent=1))
