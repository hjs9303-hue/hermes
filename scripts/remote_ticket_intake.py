import json, os, re, sys, time
from pathlib import Path

USAGE = """usage: remote_ticket_intake.py

events.jsonl 에서 '[티켓발행] ...' 줄을 읽어 대기 티켓을 만든다.
인자 없이 실행한다. --help / -h 는 이 도움말만 보여 주고 아무 일도 하지 않는다.
"""

Q_WAIT = Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기")
EVENTS_FILE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
STATE_FILE = Path.home() / ".hermes/services/runtime/remote_intake_offset.json"

# 시험용 경로 분리(운영 기본값은 그대로). 환경변수가 있으면 그 경로를 쓴다.
if os.environ.get("REMOTE_INTAKE_Q_WAIT"):
    Q_WAIT = Path(os.environ["REMOTE_INTAKE_Q_WAIT"])
if os.environ.get("REMOTE_INTAKE_EVENTS"):
    EVENTS_FILE = Path(os.environ["REMOTE_INTAKE_EVENTS"])
if os.environ.get("REMOTE_INTAKE_STATE"):
    STATE_FILE = Path(os.environ["REMOTE_INTAKE_STATE"])


def _save_state(offset):
    """상태 폴더가 없어도 저장에 실패하지 않게 폴더를 먼저 만든다."""
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"offset": offset}), encoding="utf-8")


def _intake_ticket(**kw):
    """270101 QB_UNIFY: 대기/ 직접 쓰기 대신 qb_add 공통 접수 함수(cmd_add_impl)를 탄다."""
    if "/home/fred9303/.hermes/scripts" not in sys.path:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from qb_modules.qb_add import intake_ticket
    return intake_ticket(**kw)


def run():
    if not EVENTS_FILE.exists():
        print("NO_EVENTS_FILE")
        return
    offset = 0
    if STATE_FILE.exists():
        try:
            offset = int(json.loads(STATE_FILE.read_text()).get("offset", 0))
        except Exception:
            offset = 0
    lines = EVENTS_FILE.read_text(encoding="utf-8", errors="ignore").splitlines()
    # 음수 위치값은 파이썬 음수 슬라이스처럼 뒤쪽 줄을 다시 읽게 만든다. 값이 깨졌으면
    # 이미 다 읽은 것으로 보고 넘긴다(같은 이벤트로 티켓을 다시 만들지 않게).
    if offset < 0:
        print(f"INTAKE_WARN: 음수 위치값 {offset} → {len(lines)} 로 보정(중복 생성 방지)")
        offset = len(lines)
    if offset > len(lines):
        offset = 0
    created = 0
    last_done = offset
    for idx in range(offset, len(lines)):
        try:
            ev = json.loads(lines[idx])
        except Exception:
            last_done = idx + 1
            continue
        txt = str(ev.get("summary") or ev.get("text") or ev.get("msg") or "")
        # Format: [티켓발행] 제목 | target=파일경로 | prio=1 | 내용
        m = re.match(r"^\s*\[티켓발행\]\s*(.+)$", txt)
        if not m:
            last_done = idx + 1
            continue
        parts = [p.strip() for p in m.group(1).split("|")]
        title = parts[0]
        target = "~/.hermes/services/runtime/dashboard/index.html"
        prio = "1"
        body_parts = []
        for p in parts[1:]:
            if p.startswith("target="):
                target = p.split("=", 1)[1].strip()
            elif p.startswith("prio="):
                prio = p.split("=", 1)[1].strip()
            else:
                body_parts.append(p)
        body = "\n".join(body_parts) if body_parts else title
        # 270101 QB_UNIFY: 대기/ 직접 쓰기 → qb_add 공통 접수 함수(중복·없는 파일·상한·DB거울 공통).
        #   source 에 'intake' 가 들어가면 5칸 주문서 모드로 오인되므로 remote_ticket 으로 보낸다.
        rc, tid, _path, out = _intake_ticket(
            root=str(Q_WAIT.parent), title=title, content=body, source="remote_ticket",
            priority=prio, file=target, allow_machine_id=True, no_event=True)
        if rc == 0 and tid:
            created += 1
            print("INTAKE_CREATED:", tid)
        else:
            print("INTAKE_SKIP: rc=%s %s" % (rc, (out or "").strip().splitlines()[-1][:160] if (out or "").strip() else ""))
        last_done = idx + 1
        # 티켓을 만든 즉시 위치를 저장한다. 저장 단계에서 죽어도 다음 실행이 같은 이벤트를
        # 다시 읽어 중복 티켓을 만들지 않는다.
        _save_state(last_done)
    _save_state(len(lines))
    print(f"INTAKE_DONE scanned={len(lines)-offset} created={created}")


def main(argv):
    args = argv[1:]
    if any(a in ("--help", "-h") for a in args):
        print(USAGE)
        return 0
    if args:
        print("ERROR: 알 수 없는 인자: " + " ".join(args), file=sys.stderr)
        print("도움말: remote_ticket_intake.py --help", file=sys.stderr)
        return 2
    run()
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main(sys.argv))
