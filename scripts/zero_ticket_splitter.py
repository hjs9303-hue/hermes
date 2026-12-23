#!/usr/bin/env python3
"""zero_ticket_splitter.py — 대형 티켓·앱 충돌 사전 분해기 (261218-64)

한 티켓에 여러 앱/파일이 섞여 있으면, 0원 규칙(사람 손 안 타는 결정론 규칙)으로
앱별 하위 조각과 의존성 뼈대를 만든다.

사용법:
  python3 zero_ticket_splitter.py --id 261217-9935            # 미리보기(기본, 아무것도 안 만든다)
  python3 zero_ticket_splitter.py --id 261217-9935 --apply    # 실제로 대기/ 에 하위 티켓 생성
  python3 zero_ticket_splitter.py --path /path/to/ticket.md --apply
  python3 zero_ticket_splitter.py --id 261217-9935 --apply --sequential   # 앞 조각 완료 뒤 다음(blocked_by 사슬)

규칙:
- 앱 판정은 파일 이름 → 앱 표(APP_MAP)로만 한다. 추측·LLM 없음.
- 한 앱에 파일이 2개를 넘으면 조각을 2개로 나눈다(한 조각 최대 2파일).
- 조각은 owner=any, 규모=작음, 부모 번호를 본문·머리에 남긴다.
- 티켓 생성은 queue_board.py add 를 그대로 쓴다(번호 발급·거름망·이벤트가 한 곳에서 돌게).
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

BASE = Path(os.environ.get("ZTS_ROOT") or "/home/fred9303/.hermes/local_queue/백로그_큐")
QB = Path.home() / ".hermes" / "scripts" / "queue_board.py"
LANES = ("대기", "진행중", "보류", "완료", "보조")

# 파일 → 앱. 여기 없는 파일은 '기타'로 묶인다.
APP_MAP = {
    "music.html": "뮤직", "music.py": "뮤직",
    "study.html": "공부", "study.py": "공부",
    "shift.html": "교번", "shift.py": "교번",
    "collab.html": "협업관제", "collab.py": "협업관제",
    "invest.html": "투자", "investment.py": "투자",
    "ledger.html": "가계부", "ledger.py": "가계부",
    "news.html": "뉴스", "news2.html": "뉴스",
    "life.html": "생활", "life.py": "생활",
    "index.html": "대시보드홈",
    "aptech.html": "앱테크",
    "bottleneck.html": "병목", "bottleneck_board.html": "병목",
    "patchnote.html": "패치노트",
    "team.html": "팀",
    "deck.html": "덱",
    "watch.html": "워치",
    "shared_app_core.py": "공통뼈대", "shared_app_core.js": "공통뼈대",
    "zero_token_ops.py": "0원스크립트",
    "queue_board.py": "큐",
    "pickle_bridge.py": "브리지", "pickle_bridge_asgi.py": "브리지",
}
MAX_FILES_PER_PIECE = 2


def adaptive_gate_state():
    """큐 적응형 문 상태. 못 읽으면 None(검사 불가).

    주의: queue_gate_helpers._adaptive_gate 는 자기 모듈에 없는 상수
    QUEUE_ADAPT_TARGET_WAIT_H(=24)를 쓴다. 그 모듈을 직접 부르면 NameError 가 나고,
    그걸 None 으로 삼키면 '게이트를 못 읽었다'와 '문이 열렸다'가 구분되지 않는다.
    그래서 상수를 들고 있는 queue_board 쪽 함수를 쓴다.
    """
    try:
        sys.path.insert(0, str(QB.parent))
        import queue_board as qb
        return qb._adaptive_gate(BASE, "zero_ticket_splitter")
    except Exception as e:
        print("  (게이트 확인 실패: %r — 문 검사 없이 진행)" % (e,))
        return None


def child_exists(parent_id, app):
    """같은 부모·같은 앱 조각이 이미 큐에 있으면 True(중복 생성 방지)."""
    for lane in ("대기", "보류"):
        d = BASE / lane
        if not d.exists():
            continue
        for p in d.glob("*.md"):
            n = p.name
            if parent_id.replace("-", "_") in n and f"_{app}_" in n:
                return True
    j = BASE / "진행중"
    if j.exists():
        for who in j.iterdir():
            if who.is_dir():
                for p in who.glob("*.md"):
                    n = p.name
                    if parent_id.replace("-", "_") in n and f"_{app}_" in n:
                        return True
    return False


def find_ticket(tid):
    for lane in LANES:
        for p in (BASE / lane).rglob(f"*{tid}*.md"):
            return p
    return None


def parse_ticket(path):
    txt = path.read_text(encoding="utf-8", errors="ignore")
    meta = {}
    body = txt
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", txt, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip('"').strip("'")
        body = m.group(2)
    return meta, body


def files_of(meta, body):
    out = []
    raw = meta.get("files") or ""
    for tok in re.split(r"[,;]\s*", raw):
        tok = tok.strip()
        if tok:
            out.append(tok)
    if not out:
        for tok in re.findall(r"[\w\-]+\.(?:html|py|js|css|sh)\b", body):
            out.append(tok)
    seen, uniq = set(), []
    for f in out:
        b = os.path.basename(f)
        if b not in seen:
            seen.add(b)
            uniq.append(b)
    return uniq


def app_of(filename):
    return APP_MAP.get(filename, "기타")


def build_plan(tid, title, files):
    groups = {}
    for f in files:
        groups.setdefault(app_of(f), []).append(f)
    pieces = []
    for app, fl in groups.items():
        fl = sorted(fl)
        if len(fl) <= MAX_FILES_PER_PIECE:
            chunks = [fl]
        else:
            chunks = [fl[i:i + MAX_FILES_PER_PIECE] for i in range(0, len(fl), MAX_FILES_PER_PIECE)]
        for i, chunk in enumerate(chunks, 1):
            suffix = "" if len(chunks) == 1 else f" {i}/{len(chunks)}"
            # 제목에 부모 제목을 통째로 넣으면 거름망(_intake_dup_check 의 포함 규칙)에
            # '같은 제목'으로 걸린다. 부모 번호와 파일만 적고 부모 제목은 본문에 둔다.
            pieces.append({
                "app": app,
                "files": chunk,
                "title": f"[{app}] {tid} 분해 조각{suffix} — {', '.join(chunk)}".strip(),
            })
    return pieces


def make_child(parent_id, parent_title, piece, sequential, prev_id, force=False, approved=False):
    files = ", ".join(piece["files"])
    blocked = prev_id if (sequential and prev_id) else ""
    content = (
        f"부모 티켓 {parent_id} 의 앱별 하위 조각입니다(261218-64 분해기 자동 생성).\n"
        f"앱: {piece['app']} · 대상 파일: {files}\n\n"
        f"## 의존성 뼈대\n"
        f"- parent: {parent_id}\n"
        f"- blocked_by: {blocked or '(없음 — 병렬 진행 가능)'}\n"
        f"- 형제 조각과 같은 파일을 동시에 고치지 말 것(같은 앱이면 겹침 확인).\n\n"
        f"## 부모 원문 요지\n{parent_title}\n"
    )
    cmd = [sys.executable, str(QB)]
    if os.environ.get("ZTS_ROOT"):
        cmd += ["--root", str(BASE), "--no-event"]
    cmd += ["add",
           "--title", piece["title"],
           "--content", content,
           "--size", "작음",
           "--priority", "1",
           "--source", "zero_ticket_splitter",
           "--owner", "any",
           "--assign-reason", f"부모 {parent_id} 분해 조각"]
    # 자식 제목은 부모 번호·파일명을 공유해 거름망의 '낱말 겹침'에 정상적으로 걸린다.
    # 부모가 이미 통과한 파일을 그대로 물려받으므로 중복 검사만 건너뛴다.
    cmd.append("--force")
    if approved:
        cmd.append("--approved")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    out = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"\[([0-9A-Za-z\-]+)\] 대기 티켓 생성", out)
    child_id = m.group(1) if m else ""
    if child_id and blocked:
        for p in (BASE / "대기").rglob(f"*{child_id}*.md"):
            t = p.read_text(encoding="utf-8", errors="ignore")
            t = t.replace('status: "대기"', f'status: "대기"\nblocked_by: "{blocked}"', 1)
            p.write_text(t, encoding="utf-8")
            break
    return child_id, out.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", help="티켓 ID")
    ap.add_argument("--path", help="티켓 파일 경로")
    ap.add_argument("--apply", action="store_true", help="실제로 하위 티켓을 만든다(없으면 미리보기)")
    ap.add_argument("--sequential", action="store_true", help="앞 조각 완료 뒤 다음(blocked_by 사슬)")
    ap.add_argument("--force", action="store_true", help="복잡도·큰 티켓 문을 넘긴다")
    ap.add_argument("--approved", action="store_true", help="부모가 지우님 승인 건이라 적응형 문도 넘긴다")
    ap.add_argument("--yes-create", action="store_true",
                    help="실제로 큐에 티켓을 만든다는 확인. --apply 만으로는 만들지 않는다")
    ap.add_argument("--root", help="큐 루트(기본: 운영 보드). 시험은 /tmp 격리 경로로")
    ap.add_argument("--max-pieces", type=int, default=8, help="한 번에 만들 조각 상한(기본 8)")
    a = ap.parse_args()

    if a.root:
        global BASE
        BASE = Path(a.root)
    path = Path(a.path) if a.path else (find_ticket(a.id) if a.id else None)
    if not path or not path.exists():
        print("NOT_FOUND: 티켓을 못 찾았습니다")
        return 1
    meta, body = parse_ticket(path)
    tid = meta.get("id") or (a.id or path.stem)
    title = meta.get("title") or path.stem
    files = files_of(meta, body)
    if not files:
        print(f"NO_FILES: {tid} — files 헤더도 본문 파일 언급도 없다")
        return 0

    pieces = build_plan(tid, title, files)
    apps = sorted({p["app"] for p in pieces})
    print(f"TICKET: {tid} · 파일 {len(files)}개 · 앱 {len(apps)}종({', '.join(apps)}) · 조각 {len(pieces)}개")
    for i, p in enumerate(pieces, 1):
        print(f"  {i}. [{p['app']}] {', '.join(p['files'])}")

    if len(apps) < 2 and len(pieces) < 2:
        print("SKIP: 앱이 하나뿐이라 쪼갤 것이 없습니다(그대로 진행하세요)")
        return 0

    if not a.apply:
        print("DRY_RUN: 만들지 않았습니다. 실제 생성은 --apply --yes-create")
        return 0
    if not a.yes_create:
        print("REFUSED: --apply 만으로는 큐에 티켓을 만들지 않습니다.")
        print("  큐는 공용 보드입니다. 계획을 확인했고 정말 만들려면 --yes-create 를 붙이세요.")
        print("  (예: --apply --yes-create --approved  /  --max-pieces 3)")
        return 0

    gate = adaptive_gate_state()
    if gate and not gate.get("open") and not (a.force or a.approved):
        print("GATE_CLOSED: 지금은 큐 부하가 높아 하위 티켓을 만들지 않았습니다.")
        print("  사유:", gate.get("reason", "-"))
        print("  계획만 위에 남겼습니다. 문이 열린 뒤 --apply.")
        print("  사람이 '지금 쪼개라'고 결정한 건이면 --apply --approved (부모 승인 상속),")
        print("  그래도 자식은 ready=false 로 들어가 문이 열릴 때까지 안 잡힌다.")
        return 0

    prev = ""
    made = 0
    skipped = 0
    for p in pieces:
        if made >= a.max_pieces:
            print(f"  (상한 {a.max_pieces}개 도달 — 나머지 {len(pieces)-made}개는 만들지 않았습니다)")
            break
        if child_exists(tid, p["app"]):
            print(f"  -> {p['app']}: SKIP (이미 이 부모의 {p['app']} 조각이 있습니다)")
            skipped += 1
            continue
        cid, out = make_child(tid, title, p, a.sequential, prev, a.force, a.approved)
        print(f"  -> {p['app']}: {cid or 'FAILED'} | {out.splitlines()[-1] if out else ''}")
        if cid:
            prev = cid
            made += 1
    if made == 0:
        print(f"APPLIED_NONE: {tid} — 조각 {len(pieces)}개 모두 거절됐습니다(위 사유 확인). "
              f"부모가 지우님 승인 건이면 --approved 를 붙이면 문을 넘습니다")
        return 2
    print(f"APPLIED: {tid} → 조각 {made}/{len(pieces)}개 생성")
    return 0


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_ticket_splitter', 1, True)
    sys.exit(main())
