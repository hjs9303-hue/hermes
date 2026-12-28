#!/usr/bin/env python3
"""muse_autochain.py — 뮤즈 납품 → 키링 조판 티켓 자동 연쇄 (LLM 호출 0).

브리지의 events.jsonl 을 1분마다 훑어서,
  source=muse, status=done 이벤트가 가리키는 학습 원고 .md 마다
  백로그 큐 대기/auto_조판_{파일명}.md 티켓을 만든다.

감지 경로 (2026-12-11 확장)
  ① 01_부산교통공사_운전직/**/*.md            — 제자리 납품 (원래 규칙)
  ② 04_에이전트_협업/02_산출물_공부자료/**.md         — 받을곳 납품도 잡는다.
     단 브리핑·투자 리서치·설계안 같은 비학습 문서는 제외하고,
     주제 하위폴더(01_기계일반_A4 ~ 06_면접)나 학습 키워드가 있는 .md만 학습 원고로 본다.
  ③ 이름에 '전기기초'가 들어간 원고는 제외.

중복 방지:
  * 대기/·진행중/·완료/ 어디든 같은 파일을 다루는 티켓이 이미 있으면 만들지 않는다.
  * state 파일에 처리 이력을 남겨 같은 파일로 두 번 만들지 않는다.

사용)
  python3 ~/.hermes/scripts/muse_autochain.py                # 새 이벤트만
  python3 ~/.hermes/scripts/muse_autochain.py --backfill 40  # 최근 40줄 소급 점검(1회)
  python3 ~/.hermes/scripts/muse_autochain.py --dry-run      # 파일 안 만들고 판정만
시험) --events /tmp/fixture.jsonl --root /tmp/qtest --state /tmp/st.json --no-event
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

ROOT_DEFAULT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS_DEFAULT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
STATE_DEFAULT = Path(os.path.expanduser("~/.hermes/state/muse_autochain.json"))
STUDY = "/mnt/nas_10tb/hermes/01_부산교통공사_운전직"
APPLY = {"A4": "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/01_기계일반_A4",
         "아이패드": "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/02_기계일반_아이패드"}
EVENTS_URL = "http://127.0.0.1:8090/events"
TOKEN = _hs_read("factory_supervisor")
EXCLUDE = ("전기기초",)

BASE_DEFAULT = "/mnt/nas_10tb/hermes"
STUDY_DIR = "01_부산교통공사_운전직"
INBOX_DIR = "04_에이전트_협업/02_산출물_공부자료"

# ① 제자리 납품
PATH_RE = re.compile(r"(?:/mnt/nas_10tb/hermes/)?" + STUDY_DIR + r"/[^\s\"'`,()\[\]<>|]+\.md")
# ② 받을곳 납품
INBOX_RE = re.compile(r"(?:/mnt/nas_10tb/hermes/)?" + INBOX_DIR + r"/[^\s\"'`,()\[\]<>|]+\.md")

# 받을곳 안에서 '학습 원고'로 볼 기준
STUDY_SUBDIRS = ("01_기계일반_A4", "02_기계일반_아이패드", "03_모의고사_문제은행",
                 "04_관계법령", "05_NCS", "06_면접")
STUDY_WORDS = ("기계", "법령", "NCS", "ncs", "면접", "모의", "계산", "공식", "암기", "문제",
               "정리", "교재", "유체", "열역학", "전기", "철도", "부교공", "운전직", "OX",
               "재료", "공작", "설계", "유압", "단위", "함정", "오답")
NOT_STUDY_WORDS = ("투자", "종목", "매크로", "리스크", "시나리오", "설계안", "브리핑",
                   "라오어", "코봉", "지텐", "NVDA", "TSLA", "BTC", "삼성전자", "현대차",
                   "NVDA", "GOOGL")


MUSIC_REPORT_WORDS = ("음원", "가사", "선곡", "플레이리스트", "영상모드", "뮤직",
                      "lyrics", "touchlove", "차트")


def _looks_music_report(name: str) -> bool:
    """뮤즈가 음악 쪽 일로 만든 완료보고인지.

    음악 보고서는 부교공 학습자료가 아니므로, 01_부산교통공사_운전직/ 아래에
    있다는 이유만으로 조판 티켓을 만들지 않는다(2026-12-12 혼입 원인).
    """
    low = (name or "").lower()
    if any(w in low for w in MUSIC_REPORT_WORDS):
        return True
    if "검색공식" in low:
        return True
    return bool(re.search(r"\d+\s*곡", low))


def is_study_delivery(abs_path):
    """받을곳에 떨어진 .md가 조판 대상 학습 원고인가."""
    parts = abs_path.split("/")
    if _looks_music_report(Path(abs_path).stem):
        return False
    if STUDY_DIR in parts:
        return True
    if not any(p == INBOX_DIR.split("/")[-1] for p in parts):
        return False
    if "브리핑" in parts:
        return False
    name = Path(abs_path).stem
    if any(w in name for w in NOT_STUDY_WORDS):
        return False
    if any(p in STUDY_SUBDIRS for p in parts):
        return True
    return any(w in name for w in STUDY_WORDS)


def now_iso():
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def say(msg):
    print(msg, flush=True)


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".ma_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    __import__("queue_transition").mirror_path(p)  # 270 관문
def post_event(ev):
    # 261227-156 통신정본-1: 직접 POST 대신 정본 queue_board_notify.post_event 경유
    try:
        import sys as _s, os as _o
        _d = _o.path.dirname(_o.path.abspath(__file__))
        if _d not in _s.path:
            _s.path.insert(0, _d)
        from queue_board_notify import post_event as _canonical_post_event
        _out = _canonical_post_event(ev, quiet=True)
        if _out is None:
            say("[warn] /events 게시 실패 (정본 post_event)")
            return False
        return True
    except Exception as exc:  # noqa: BLE001
        say(f"[warn] /events 게시 실패: {exc}")
        return False


# ---------- queue helpers ----------
def all_tickets(root):
    out = []
    for sub in ("대기", "완료"):
        d = root / sub
        if d.exists():
            out.extend(sorted(d.glob("*.md")))
    base = root / "진행중"
    if base.exists():
        for who in sorted(base.iterdir()):
            if who.is_dir():
                out.extend(sorted(who.glob("*.md")))
    return out


def next_ticket_id(root):
    ids = []
    for p in all_tickets(root):
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:600]
        except OSError:
            continue
        m = re.search(r"^id:\s*\"?AM(\d+)", head, re.M)
        if m:
            ids.append(int(m.group(1)))
    return f"AM{(max(ids) + 1) if ids else 1:03d}"


def already_covered(root, stem, abs_path):
    """같은 원고를 다루는 티켓이 이미 있는가."""
    ticket_name = f"auto_조판_{stem}.md"
    for p in all_tickets(root):
        if p.name == ticket_name:
            return f"이미 티켓 있음: {p.parent.name}/{p.name}"
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if abs_path in text or stem in text:
            return f"다른 티켓이 이미 다룸: {p.parent.name}/{p.name}"
    return ""


def verify_cmd_for(stem):
    base = stem[3:] if stem.startswith("뮤즈_") else stem
    return f"ls '{APPLY['A4']}'/*{base}*A4*.pdf '{APPLY['아이패드']}'/*{base}*아이패드*.pdf"


TYPESET_SCRIPT = Path("/home/fred9303/work_staging/muse_typeset.py")
TYPESET_PYTHON = "/home/fred9303/.venv/bin/python3" if Path("/home/fred9303/.venv/bin/python3").exists() else sys.executable


def run_book_factory(abs_path, stem):
    """book_factory(muse_typeset.py)로 A4 및 아이패드 PDF를 자동 생성한다."""
    if not TYPESET_SCRIPT.exists():
        return False, f"조판 스크립트 없음: {TYPESET_SCRIPT}"
    base = stem[3:] if stem.startswith("뮤즈_") else stem
    Path(APPLY["A4"]).mkdir(parents=True, exist_ok=True)
    Path(APPLY["아이패드"]).mkdir(parents=True, exist_ok=True)
    out_a4 = Path(APPLY["A4"]) / f"{base}_A4.pdf"
    out_ipad = Path(APPLY["아이패드"]) / f"{base}_아이패드.pdf"
    outputs = []
    for layout, out_path in (("a4", out_a4), ("ipad", out_ipad)):
        cmd = [TYPESET_PYTHON, str(TYPESET_SCRIPT), abs_path, str(out_path), layout, "부산교통공사 운전직", base]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
            err = (res.stderr or res.stdout or "").strip()[-300:]
            return False, f"{layout} 조판 실패: {err}"
        outputs.append(str(out_path))
    return True, outputs


BOARD = "/home/fred9303/.hermes/scripts/queue_board.py"


def _queue_add(root, title, content, size, source, owner="keyring",
               priority="7", verify_cmd="", file_name="", no_event=False):
    """티켓 생성은 반드시 queue_board.py add 한 문으로 한다(261214-49).

    직접 대기/에 파일을 쓰면 상한(80건)·출처별 하루 상한·거름망(중복·없는 파일)이
    통째로 빠져나간다. 돌려주는 값: (dest_path|None, tid, ok)
    """
    # --root/--no-event 는 서브커맨드 앞의 전역 인자다(뒤에 두면 argparse 가 거부).
    cmd = [sys.executable, BOARD, "--root", str(root)]
    if no_event:
        cmd += ["--no-event"]
    cmd += ["add", "--title", title, "--owner", owner, "--priority", priority,
            "--size", size, "--content", content, "--source", source]
    if verify_cmd:
        cmd += ["--verify-cmd", verify_cmd]
    if file_name:
        cmd += ["--file", file_name]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    except Exception as e:
        say(f"[연쇄] queue_board add 예외: {e}")
        return None, "", False
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    m = re.search(r"\[([^\]]+)\] 대기 티켓 생성 → (.+)", out)
    if not m:
        say("[연쇄] queue_board add 실패(티켓 안 만듦): " + out.strip().replace("\n", " ")[:300])
        return None, "", False
    return Path(m.group(2).strip()), m.group(1), True


def make_ticket(root, abs_path, ev, dry=False):
    stem = Path(abs_path).stem
    tid = next_ticket_id(root)
    vcmd = verify_cmd_for(stem)
    file_name = f"auto_조판_{stem}.md"
    title = f"뮤즈 원고 자동 조판 — {stem}"
    body = f"""## 왜 생겼나
뮤즈가 `POST /events`로 납품 완료를 알렸습니다.
- 원고: `{abs_path}`
- 이벤트 시각: {ev.get('ts', '?')}
- 이벤트 요약: {(ev.get('summary') or '')[:400]}

`muse_autochain.py`가 이 이벤트를 보고 자동으로 만든 티켓입니다. 사람이 다시 지시할 필요 없습니다.

## 할 일 (Q6 조판 절차 그대로)
1. 원고 검증: ①`{{"content": ...}}` JSON 래핑 여부 ②UTF-8 깨짐 ③O:X 개수 ④문체(해설 구어체 / 표·정의 문어체) ⑤법령·수치 최신성.
2. 오류 3건 이상이면 고치지 말고 수정안 표로만 남긴다(피클 확인). 경미하면 `_backup_YYYYMMDD` 사본 뒤 최소 수정.
3. `~/.local/bin/book_factory`로 A4·아이패드 PDF 조판 + `check_vol.py` 검수.
4. 산출물은 `01_기계일반_A4/`, `02_기계일반_아이패드/`에 둔다(최상위 최신판, 구판은 `99_구판/YYYY-MM-DD/`).

## 완료 판정 (verify_cmd)
```
{vcmd}
```
두 PDF가 실제로 생겼을 때만 통과합니다. `queue_board.py done --id <이 티켓ID> ...` 가 이 명령을 먼저 돌려 exit 0 일 때만 완료로 옮깁니다.
"""
    if dry:
        say(f"[dry] {tid} 생성 예정 → 대기/{file_name}")
        return Path(root) / "대기" / file_name, tid, False
    dest, tid, ok = _queue_add(
        root, title, body, "중간",
        f"뮤즈 자동 연쇄 (이벤트 {ev.get('ts', '?')})",
        verify_cmd=vcmd, file_name=file_name, no_event=True)
    if not ok:
        return Path(root) / "대기" / file_name, tid, False
    say(f"[연쇄] {tid} 티켓 생성 → 대기/{dest.name}")
    return dest, tid, True


def paths_in_event(ev, base=BASE_DEFAULT):
    blob = "\n".join(str(ev.get(k, "")) for k in ("task", "summary", "detail", "note", "body"))
    files = ev.get("files")
    if isinstance(files, list):
        blob += "\n" + "\n".join(str(x) for x in files)
    found = []
    for pat in (PATH_RE, INBOX_RE):
        for m in pat.finditer(blob):
            raw = m.group(0)
            raw = raw.split("?")[0].rstrip(".,;")
            if not raw.startswith("/"):
                raw = base.rstrip("/") + "/" + raw
            if raw not in found:
                found.append(raw)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT_DEFAULT)
    ap.add_argument("--events", type=Path, default=EVENTS_DEFAULT)
    ap.add_argument("--state", type=Path, default=STATE_DEFAULT)
    ap.add_argument("--backfill", type=int, default=0, help="최근 N줄 소급 점검(1회)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-event", action="store_true")
    ap.add_argument("--base", default=BASE_DEFAULT,
                    help="상대경로를 풀 기준 루트 (기본 /mnt/nas_10tb/hermes)")
    a = ap.parse_args()

    # 261213-42: events.jsonl 이 1MB를 넘으면 최근 500줄만 남기고 월별 아카이브로 돌린다.
    # 1분마다 이 파일을 읽는 쪽이 여기라서, 회전도 여기서 한다(별도 타이머를 늘리지 않는다).
    try:
        _here = Path(__file__).resolve().parent
        if str(_here) not in sys.path:
            sys.path.insert(0, str(_here))
        from events_rotate import rotate as _rotate_events
        _rot = _rotate_events(a.events, if_larger=1_000_000, keep=500)
        if not _rot.get("skipped"):
            say("[rotate] events.jsonl 회전 — 남김 %s줄 · 아카이브 %s줄 %s"
                % (_rot.get("kept"), _rot.get("archived"), _rot.get("months")))
    except Exception as _e:
        say("[rotate] 건너뜀: %s" % _e)

    st = load_json(a.state, {})
    processed = st.get("processed", {})
    if not a.events.exists():
        say(f"[error] events 파일 없음: {a.events}")
        return 2
    size = a.events.stat().st_size

    if a.backfill:
        with a.events.open("rb") as f:
            f.seek(max(0, size - 400000))
            lines = f.read().decode("utf-8", "replace").splitlines()[-a.backfill:]
        next_offset = size
    else:
        offset = int(st.get("offset", size))  # 최초 실행은 지금 끝부터(과거 폭탄 방지)
        if offset > size:                     # 파일이 줄었으면(로테이션) 처음부터
            offset = 0
        with a.events.open("rb") as f:
            f.seek(offset)
            lines = f.read().decode("utf-8", "replace").splitlines()
        next_offset = size

    made, skipped, seen = [], [], 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue
        if str(ev.get("source", "")).lower() != "muse":
            continue
        if str(ev.get("status", "")).lower() != "done":
            continue
        seen += 1
        for abs_path in paths_in_event(ev, a.base):
            name = Path(abs_path).name
            if any(x in name for x in EXCLUDE):
                say(f"[제외] 전기기초: {name}")
                continue
            if not is_study_delivery(abs_path):
                say(f"[제외] 학습 원고 아님(투자·설계·브리핑 등): {name}")
                continue
            if not Path(abs_path).exists():
                say(f"[skip] 파일 없음: {abs_path}")
                continue
            if abs_path in processed:
                continue
            why = already_covered(a.root, Path(abs_path).stem, abs_path)
            if why:
                say(f"[중복방지] {name} — {why}")
                skipped.append(name)
                processed[abs_path] = {"skipped": why, "at": now_iso()}
                continue
            dest, tid, made_now = make_ticket(a.root, abs_path, ev, dry=a.dry_run)
            made.append(name)
            pdf_ok, pdf_info = (False, "dry-run")
            if made_now:
                pdf_ok, pdf_info = run_book_factory(abs_path, Path(abs_path).stem)
                if pdf_ok:
                    # 261228 C2-NO-RECEIPT-AUDIT: work_core 영수증 없이 완료/ 로 바로 쓰는 우회를 닫는다.
                    # 기본(미설정/0): 대기 티켓으로 남겨 공식 경로(claim→work_core verify→done)가 처리한다.
                    # 1초 롤백: MUSE_AUTOCHAIN_DIRECT_DONE_V1=1 → 종전 직접 완료/ 쓰기.
                    if os.getenv("MUSE_AUTOCHAIN_DIRECT_DONE_V1", "0") != "1":
                        say(f"[조판완료 보류] {tid} — work_core 영수증 없는 직접 완료/ 쓰기 비활성(대기 티켓 유지) · 롤백 MUSE_AUTOCHAIN_DIRECT_DONE_V1=1")
                    else:
                        done_dest = a.root / "완료" / dest.name
                        done_dest.parent.mkdir(parents=True, exist_ok=True)
                        txt = dest.read_text(encoding="utf-8")
                        txt = txt.replace('status: "대기"', 'status: "완료"', 1)
                        if "completed_at:" not in txt:
                            txt = txt.replace('status: "완료"',
                                              f'status: "완료"\ncompleted_at: "{now_iso()}"', 1)
                        txt += f"\n- {now_iso()} book_factory: A4·아이패드 PDF 자동 생성 완료 ({', '.join(pdf_info)})\n"
                        # 완료 다섯 줄: 하나라도 빠지면 자동 검사가 대기로 되돌린다.
                        txt += ("- 결과: 원고로 A4와 아이패드 PDF를 만들었습니다\n"
                                "- 확인 방법: 두 PDF가 실제로 생겼는지 확인했습니다\n"
                                "- 다시 쓸 것: 다음 원고도 같은 자동 조판 길을 타면 됩니다\n"
                                "- 실패 모양: 없었음, 자동 조판이 한 번에 끝났습니다\n"
                                f"- 증거 자리: {', '.join(pdf_info)}\n")
                        done_dest.write_text(txt, encoding="utf-8")
                        dest.unlink(missing_ok=True)
                        say(f"[조판완료] {tid} → {done_dest.name}")
                else:
                    say(f"[조판실패] {tid} — {pdf_info}")
            processed[abs_path] = {"ticket": dest.name if made_now else "", "id": tid, "pdf_ok": pdf_ok, "at": now_iso()}
            if made_now and not a.no_event:
                status_ev = "done" if pdf_ok else "queued"
                summary_ev = (f"{name} → book_factory A4·아이패드 PDF 자동 생성 완료"
                              if pdf_ok else f"{name} 납품 감지 → 백로그_큐/대기/{dest.name} (자동 조판 실패: {pdf_info})")
                post_event({"source": "autochain", "to": "keyring",
                            "task": f"[{tid}] 뮤즈 납품 자동 조판: {Path(abs_path).stem}",
                            "status": status_ev,
                            "summary": summary_ev,
                            "files": pdf_info if pdf_ok else [abs_path]})

    if len(processed) > 800:  # 이력 비대화 방지
        keep = list(processed.items())[-600:]
        processed = dict(keep)
    st["processed"] = processed
    st["offset"] = next_offset
    st["updated"] = now_iso()
    if not a.dry_run:
        save_json(a.state, st)

    say(f"=== muse_autochain 결과: 검사한 뮤즈 완료 이벤트 {seen}건 / 새 티켓 {len(made)}건 / 중복·제외 {len(skipped)}건 ===")
    if made:
        say("새 티켓: " + ", ".join(made))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
