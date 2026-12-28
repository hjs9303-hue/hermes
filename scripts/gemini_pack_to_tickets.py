#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261220-930 (keyring_5) + 261220-931 (keyring_3): 공유/총괄_함/*_설계팩.json → 검문·중복제거 후 대기/제안함 자동 적재.

사용법:
  python3 gemini_pack_to_tickets.py --dry-run          # 무엇이 어디로 갈지만 본다(쓰기 0)
  python3 gemini_pack_to_tickets.py --limit 25         # 실제 적재(기본 25건 배치 상한)
  python3 gemini_pack_to_tickets.py --repair           # 2회 실패·격리 티켓 → ASK_REPAIR_<id>.md
  python3 gemini_pack_to_tickets.py --weekly-xray      # 주간 X-ray ASK_WEEKLY_XRAY.md
  python3 gemini_pack_to_tickets.py --track            # 설계 적중률 집계 → 적중률.json
  python3 gemini_pack_to_tickets.py --index            # 티켓 1줄 색인만 갱신

규칙:
- 대상: <공유>/총괄_함/*_설계팩.json (README.md, 반영완료/ 제외)
- 중복: 대기/진행중/완료/제안함/보류 티켓 제목과 정규화 유사도 0.82 이상이면 건너뜀
- 분기: 삭제·새 기능·새 UI·디자인 개편 → 제안함/ (직접 md 기록)
        그 밖(버그·안정화·0원 개선·기본값) → 대기/ (queue_board.py add 경유)
- 점수 분기(261220-931): impact 상 이 아니면 제안함/ 으로 보낸다(숫자 채우기 방지).
- 처리한 JSON 은 총괄_함/반영완료/ 로 이동
- .env·인우/ 경로는 읽지도 쓰지도 않는다.
"""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)
import argparse
import difflib
import json
import pathlib
import re
import subprocess
import sys
from datetime import datetime

SHARED = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
ROOT = SHARED / "백로그_큐"
ROOMS = SHARED / "03_프로젝트별_설계방"
INBOX = SHARED / "총괄_함"
ARCHIVE = INBOX / "반영완료"
OUTBOX = SHARED / "제미나이_발신함"
SCRIPTS = pathlib.Path("/home/fred9303/.hermes/scripts")
LOGS = pathlib.Path("/home/fred9303/.hermes/logs")
QB = "/home/fred9303/.hermes/scripts/queue_board.py"

BATCH_DEFAULT = 25
SIM_THRESHOLD = 0.82

PROPOSE_WORDS = ("삭제", "새 기능", "신규 기능", "기능 추가", "새 화면", "신규 화면",
                 "새 UI", "신규 UI", "UI 개편", "디자인 개편", "리디자인", "새로 만들")
FIX_WORDS = ("버그", "고치", "수정", "안정화", "오류", "에러", "실패", "복구",
             "누락", "방어", "검문", "느려", "멈춤", "정리")
HIGH_IMPACT_WORDS = ("전 앱", "전체", "모든", "공통", "코어", "병목", "복리", "자동화",
                     "자가치유", "검문", "게이트", "성공위장", "0원", "10배", "재발")


def norm(s):
    return re.sub(r"[^0-9a-z가-힣]+", "", (s or "").lower())


def load_existing_titles():
    out = []
    for sub in ("대기", "진행중", "완료", "제안함", "보류"):
        d = ROOT / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:4000]
            except OSError:
                continue
            m = re.search(r'^title:\s*"?(.+?)"?\s*$', head, re.M)
            t = m.group(1) if m else p.stem
            out.append((sub, t, norm(t)))
    return out


def is_dup(title, existing):
    nt = norm(title)
    if not nt:
        return None
    for sub, t, n in existing:
        if not n:
            continue
        if nt == n:
            return (sub, t)
        if len(nt) > 8 and (nt in n or n in nt):
            return (sub, t)
        if difflib.SequenceMatcher(None, nt, n).ratio() >= SIM_THRESHOLD:
            return (sub, t)
    return None


def impact_of(item):
    """설계 항목의 영향도: 상/중/하. 숫자·분량 채우기 항목을 걸러내는 축."""
    blob = " ".join(str(item.get(k) or "") for k in
                    ("title", "action_summary", "target_area", "verify_rule", "zero_token_verify"))
    explicit = str(item.get("impact") or "").strip()
    if explicit in ("상", "중", "하"):
        return explicit
    if any(w in blob for w in HIGH_IMPACT_WORDS):
        return "상"
    if any(w in blob for w in FIX_WORDS):
        return "중"
    return "하"


def classify(item):
    blob = " ".join(str(item.get(k) or "") for k in
                    ("title", "action_summary", "target_area"))
    if any(w in blob for w in PROPOSE_WORDS):
        return "제안함"
    if impact_of(item) != "상":
        return "제안함"          # 261220-931: 숫자 채우기 금지, impact 상만 대기로
    if any(w in blob for w in FIX_WORDS):
        return "대기"
    return "제안함"


def pack_items(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("  [skip] %s 읽기 실패: %s" % (path.name, e))
        return []
    if isinstance(data, dict):
        for key in ("items", "assets", "tasks", "과제", "설계팩"):
            v = data.get(key)
            if isinstance(v, list):
                # 261226-P1-STATIC-SHARED-MERGE: 카탈로그마다 이름 키가 달라(title_ko/component_name_ko/label_ko)
                # items·assets 어느 쪽이든 title·action_summary 를 채워 같은 모양으로 읽는다.
                out = []
                for it in v:
                    if not isinstance(it, dict):
                        continue
                    it = dict(it)
                    if not str(it.get("title") or "").strip():
                        it["title"] = str(it.get("title_ko") or it.get("component_name_ko")
                                          or it.get("label_ko") or it.get("id") or "").strip()
                    if not str(it.get("action_summary") or "").strip():
                        it["action_summary"] = str(it.get("category_ko") or it.get("context_key")
                                                   or it.get("style_name_ko") or "").strip()
                    out.append(it)
                return out
            if isinstance(v, dict):  # tasks: {id: {...}} 꼴
                out = []
                for k, it in v.items():
                    if not isinstance(it, dict):
                        continue
                    it = dict(it)
                    it.setdefault("id", k)
                    if not it.get("title"):
                        it["title"] = str(it.get("summary") or k)
                    if not it.get("action_summary"):
                        it["action_summary"] = str(it.get("principle") or it.get("summary") or "")
                    out.append(it)
                return out
        for key in ("core_15_skill_slots", "recipes_10"):
            v = data.get(key)
            if isinstance(v, list) and v:
                out = []
                for it in v:
                    if not isinstance(it, dict):
                        continue
                    it = dict(it)
                    if not it.get("title"):
                        it["title"] = str(it.get("name") or it.get("slot") or it.get("id") or "")
                    out.append(it)
                return [x for x in out if x.get("title")]
        return []
    return data if isinstance(data, list) else []


def code_excerpt(item, lines=50):
    """261220-931: ASK_ 에 타겟 파일 핵심 50줄을 실제로 붙인다."""
    area = str(item.get("target_area") or "").strip()
    name = area.split("/")[-1] if area else ""
    if not name.endswith(".py"):
        m = re.search(r"([\w.\-]+\.py)", area)
        name = m.group(1) if m else ""
    if not name:
        return []
    p = SCRIPTS / name
    if not p.is_file():
        return ["- (실물 없음) `%s` — 착수 전 파일명 확인 필요" % name]
    try:
        src = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return ["- (읽기 실패) `%s`" % name]
    head = src[:lines]
    out = ["", "## 실물 코드 (앞 %d줄 · 총 %d줄 · `%s`)" % (len(head), len(src), p),
           "```python"]
    out += head
    out += ["```"]
    return out


def error_log_tail(lines=25):
    """최근 에러 로그 꼬리 — 오늘 날짜 파일이 있으면 그것부터."""
    if not LOGS.is_dir():
        return []
    cands = sorted(LOGS.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)[:6]
    hits = []
    for p in cands:
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore").splitlines()[-400:]
        except OSError:
            continue
        for ln in txt:
            if re.search(r"(ERROR|Traceback|FAIL|실패|예외)", ln):
                hits.append("%s: %s" % (p.name, ln.strip()[:200]))
    if not hits:
        return []
    return ["", "## 최근 에러 로그 (최대 %d줄)" % lines] + ["- " + h for h in hits[-lines:]]


def build_body(pack_name, item):
    lines = [
        "## 출처",
        "- 설계팩: `%s`" % pack_name,
        "- 항목 id: `%s` (project %s)" % (item.get("id", ""), item.get("project", "")),
        "- 영향도: %s" % impact_of(item),
        "",
        "## 목적",
        str(item.get("action_summary") or item.get("title") or "").strip(),
        "",
        "## 대상",
        "- `%s`" % (item.get("target_area") or "미지정"),
        "",
        "## 완료 검증",
        "- %s" % (item.get("verify_rule") or item.get("zero_token_verify") or "미지정"),
        "",
        "> 제미나이 설계팩 자동 적재(gemini_pack_to_tickets). 착수 전 대상 파일 실물 확인 필요.",
    ]
    return "\n".join(lines)


def write_proposal(pack_name, item):
    d = ROOT / "제안함"
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w가-힣]+", "_", str(item.get("title") or "제안"))[:50].strip("_")
    p = d / ("%s_제미나이설계팩_%s.md" % (datetime.now().strftime("%Y-%m-%d"), safe))
    if p.exists():
        return None
    body = "# %s\n\n%s\n" % (item.get("title") or "(제목 없음)", build_body(pack_name, item))
    _atomic_write_text(p, body)
    return p


def verify_cmd_for(item):
    """설계팩 검증 문구에서 기계 검사 가능한 것만 골라 셸 한 줄로 만든다."""
    area = str(item.get("target_area") or "").strip()
    rule = str(item.get("verify_rule") or item.get("zero_token_verify") or "")
    py = area if area.endswith(".py") else ""
    if py:
        return "python3 -m py_compile /home/fred9303/.hermes/scripts/%s" % py.split("/")[-1]
    m = re.search(r"([\w.\-]+\.(?:py|sh))", rule)
    if m:
        return "test -f /home/fred9303/.hermes/scripts/%s || grep -rq . /home/fred9303/.hermes/scripts/%s" % (m.group(1), m.group(1))
    return "test -d /home/fred9303/.hermes/scripts"


def add_ticket(pack_name, item):
    cmd = [sys.executable, QB, "add",
           "--title", str(item.get("title") or "(제목 없음)")[:180],
           "--content", build_body(pack_name, item),
           "--source", "gemini_pack",
           "--recipe", "custom",
           "--verify-cmd", verify_cmd_for(item),
           "--size", {"small": "작음", "medium": "중간", "large": "큼"}.get(
               str(item.get("size") or "").lower(), "중간")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    ok = r.returncode == 0
    print("  [대기] %s → rc=%d %s" % (str(item.get("title"))[:50], r.returncode,
                                      (r.stdout or r.stderr or "").strip()[:160]))
    return ok


# ---------- 261220-931 신규 모드 ----------

def refresh_index():
    """티켓 1줄 색인 자동 갱신(export_ticket_index.py 재사용)."""
    p = SCRIPTS / "export_ticket_index.py"
    if not p.is_file():
        print("  [경고] export_ticket_index.py 없음 — 색인 갱신 건너뜀")
        return
    r = subprocess.run([sys.executable, str(p)], capture_output=True, text=True, timeout=180)
    print("  [색인] rc=%d %s" % (r.returncode, (r.stdout or r.stderr).strip()[:200]))


def meta_of(p):
    try:
        head = p.read_text(encoding="utf-8", errors="ignore")[:4000]
    except OSError:
        return {}
    d = {}
    for k in ("id", "title", "target_file", "files", "release_count", "rework_count",
              "return_count", "claimed_by", "project", "verify_cmd"):
        m = re.search(r'^%s:\s*"?(.+?)"?\s*$' % k, head, re.M)
        if m:
            d[k] = m.group(1).strip()
    return d


def repair_scan():
    """2회 이상 실패·격리 티켓 → ASK_REPAIR_<id>.md (제미나이 회송)."""
    OUTBOX.mkdir(parents=True, exist_ok=True)
    made = 0
    for sub in ("실패격리", "보류"):
        d = ROOT / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("_"):
                continue
            m = meta_of(p)
            cnt = max(int(re.sub(r"\D", "", m.get("release_count") or "0") or 0),
                      int(re.sub(r"\D", "", m.get("rework_count") or "0") or 0),
                      int(re.sub(r"\D", "", m.get("return_count") or "0") or 0))
            if cnt < 2:
                continue
            tid = m.get("id") or p.stem[:24]
            out = OUTBOX / ("ASK_REPAIR_%s.md" % tid)
            if out.exists():
                continue
            item = {"title": m.get("title") or p.stem,
                    "target_area": m.get("target_file") or m.get("files") or "",
                    "action_summary": "반복 실패 원인 분석 + 근본 해법 설계 요청"}
            body = ["# ASK_REPAIR %s — %s" % (tid, item["title"]), "",
                    "## 왜 회송했나", "- 실패·반납 %d회 (폴더: %s/)" % (cnt, sub), "",
                    "## 원본 티켓", "- `%s`" % p, ""]
            body += code_excerpt(item)
            body += error_log_tail()
            body += ["", "## 요청", "- 같은 실패가 다시 나지 않도록 원인 1개와 고칠 곳 1곳을 지정해 주세요."]
            _atomic_write_text(out, "\n".join(body) + "\n")
            made += 1
            print("  [ASK_REPAIR] %s ← %s (%d회)" % (out.name, p.name, cnt))
    print("ASK_REPAIR 생성 %d건 → %s" % (made, OUTBOX))


def weekly_xray():
    OUTBOX.mkdir(parents=True, exist_ok=True)
    counts = {}
    for sub in ("대기", "진행중"):
        d = ROOT / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("_"):
                continue
            m = meta_of(p)
            key = m.get("project") or "(미지정)"
            counts[key] = counts.get(key, 0) + 1
    big = []
    if SCRIPTS.is_dir():
        for p in SCRIPTS.glob("*.py"):
            try:
                n = sum(1 for _ in p.open("r", encoding="utf-8", errors="ignore"))
            except OSError:
                continue
            if n > 1500:
                big.append((n, p.name))
    big.sort(reverse=True)
    out = OUTBOX / "ASK_WEEKLY_XRAY.md"
    lines = ["# ASK_WEEKLY_XRAY (%s)" % datetime.now().strftime("%Y-%m-%d %H:%M"), "",
             "## 대기·진행중 병목 (project 별)", ]
    for k, v in sorted(counts.items(), key=lambda x: -x[1])[:10]:
        lines.append("- %s: %d건" % (k, v))
    lines += ["", "## 큰 파일 Top 5 (1,500줄 초과)"]
    for n, name in big[:5]:
        lines.append("- `%s` %d줄" % (name, n))
    if not big:
        lines.append("- (없음)")
    lines += error_log_tail(15)
    lines += ["", "## 요청", "- 위 병목 중 이번 주에 줄일 것 3개와 방법을 설계해 주세요."]
    _atomic_write_text(out, "\n".join(lines) + "\n")
    print("X-ray 갱신: %s (병목 %d project · 큰 파일 %d개)" % (out, len(counts), len(big)))


def track_rate():
    """설계팩 유래 티켓의 1회 통과율을 적중률.json 에 기록(261220-931)."""
    OUTBOX.mkdir(parents=True, exist_ok=True)
    path = OUTBOX / "적중률.json"
    total = done = rework = 0
    for sub in ("대기", "진행중", "완료", "제안함", "보류"):
        d = ROOT / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("_"):
                continue
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:3000]
            except OSError:
                continue
            if "gemini_pack" not in head and "제미나이설계팩" not in p.name:
                continue
            total += 1
            m = meta_of(p)
            rc = int(re.sub(r"\D", "", m.get("rework_count") or "0") or 0)
            if sub == "완료":
                done += 1
                if rc:
                    rework += 1
    rate = (100.0 * (done - rework) / done) if done else 0.0
    data = {"updated_at": datetime.now().isoformat(timespec="seconds"),
            "pack_tickets": total, "done": done, "done_after_rework": rework,
            "first_pass_rate_pct": round(rate, 1)}
    _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))
    print("적중률: " + json.dumps(data, ensure_ascii=False))


def design_rooms():
    """261220-931 항목7: 앱별 설계방(03_프로젝트별_설계방) 정본 목록을 색인해 발신함에 적는다."""
    ROOMS.mkdir(parents=True, exist_ok=True)
    APPS = {
        "8082_대시보드": ("index.html", "server.py", "routes/"),
        "뮤즈웨이브_음악": ("music.html", "music_src/"),
        "교번앱": ("shift.html", "shift_src/"),
        "공부앱": ("study.html",),
    }
    lines = ["# 앱별 설계방 (자동 생성 · %s)" % datetime.now().strftime("%Y-%m-%d %H:%M"), ""]
    lines.append("> 앱마다 정본 설계서를 여기 한 장씩 둔다. 제미나이 설계 전에 이 목록을 먼저 본다.")
    lines.append("")
    for app, files in APPS.items():
        doc = ROOMS / ("%s.md" % app)
        if not doc.exists():
            body = ["# %s 설계방" % app, "",
                    "## 정본 파일", ""] + ["- `%s`" % f for f in files] + [
                    "", "## 이 앱의 경계", "- 다른 앱 파일은 이 문서에 넣지 않는다.",
                    "- 개인정보·PIN·시크릿 본문 금지.", ""]
            _atomic_write_text(doc, "\n".join(body))
        lines.append("- **%s** → `%s`" % (app, doc.name))
    out = OUTBOX / "앱별_설계방_색인.md"
    _atomic_write_text(out, "\n".join(lines))
    print("앱별 설계방 %d개 · 색인 → %s" % (len(APPS), out))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=BATCH_DEFAULT)
    ap.add_argument("--keep-pack", action="store_true", help="처리한 JSON 을 옮기지 않는다")
    ap.add_argument("--repair", action="store_true", help="2회 실패·격리 → ASK_REPAIR")
    ap.add_argument("--weekly-xray", action="store_true", help="주간 X-ray 생성")
    ap.add_argument("--track", action="store_true", help="설계 적중률 집계")
    ap.add_argument("--index", action="store_true", help="티켓 1줄 색인만 갱신")
    ap.add_argument("--design-rooms", action="store_true", help="앱별 설계방 색인 갱신")
    a = ap.parse_args()

    if a.index:
        refresh_index()
        return 0
    if a.design_rooms:
        design_rooms()
        return 0
    if a.repair:
        repair_scan()
        return 0
    if a.weekly_xray:
        weekly_xray()
        return 0
    if a.track:
        track_rate()
        return 0

    packs = sorted(p for p in INBOX.glob("*_설계팩.json") if p.is_file())
    if not packs:
        print("설계팩 없음 — 할 일 0")
        return 0
    existing = load_existing_titles()
    print("기존 티켓 제목 %d건 로드 · 설계팩 %d개" % (len(existing), len(packs)))

    used = 0
    seen_items = 0
    stats = {"대기": 0, "제안함": 0, "중복": 0, "상한": 0, "낮은영향도": 0}
    for pack in packs:
        items = pack_items(pack)
        print("[팩] %s · 항목 %d" % (pack.name, len(items)))
        touched = False
        for item in items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            seen_items += 1
            dup = is_dup(title, existing)
            if dup:
                stats["중복"] += 1
                continue
            if used >= a.limit:
                stats["상한"] += 1
                continue
            dest = classify(item)
            if dest == "제안함" and impact_of(item) != "상":
                stats["낮은영향도"] += 1
            if a.dry_run:
                print("  [%s 예정 · 영향도 %s] %s" % (dest, impact_of(item), title[:60]))
            elif dest == "제안함":
                p = write_proposal(pack.name, item)
                if p is None:
                    stats["중복"] += 1
                    continue
                print("  [제안함] %s" % p.name)
            else:
                if not add_ticket(pack.name, item):
                    continue
            existing.append((dest, title, norm(title)))
            stats[dest] += 1
            used += 1
            touched = True
        if touched and not a.dry_run and not a.keep_pack:
            ARCHIVE.mkdir(parents=True, exist_ok=True)
            try:
                pack.rename(ARCHIVE / pack.name)
                print("  [반영완료] %s 이동" % pack.name)
            except OSError as e:
                print("  [경고] %s 이동 실패: %s" % (pack.name, e))

    dup_rate = (100.0 * stats["중복"] / seen_items) if seen_items else 0.0
    print("결과: 대기 %d · 제안함 %d · 중복건너뜀 %d · 상한초과 %d · 낮은영향도 %d%s"
          % (stats["대기"], stats["제안함"], stats["중복"], stats["상한"],
             stats["낮은영향도"], " (미리보기)" if a.dry_run else ""))
    print("중복 필터률: %.1f%% (항목 %d건 중 %d건 중복)" % (dup_rate, seen_items, stats["중복"]))
    if not a.dry_run:
        refresh_index()
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
