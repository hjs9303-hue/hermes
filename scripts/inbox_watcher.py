#!/usr/bin/env python3
if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    # 261220-359: 도움말/오타 인자에도 입력 파일 처리가 돌지 않게 (호출처는 무인자, 폴더·비밀 읽기 전)
    import sys as _sys
    _args = _sys.argv[1:]
    _usage = "사용법: inbox_watcher.py  (무인자만 입력함 처리 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=_sys.stderr); raise SystemExit(2)
import json, os, pathlib, shutil, subprocess, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

INBOX = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기/자동처리")
DONE = INBOX / "완료"
DONE.mkdir(parents=True, exist_ok=True)
H = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}

def notify(task, summary, files):
    # 261227-156 통신정본-1: /events 직접 POST 대신 정본 queue_board_notify.post_event 경유
    try:
        from queue_board_notify import post_event as _canonical_post_event
        _canonical_post_event({"source": "hermes", "task": task, "status": "done",
                               "summary": summary, "files": files}, quiet=True)
    except Exception:
        pass


# --- 2026-12-14 keyring_2: 이벤트 게시판의 'question' 에 답한다 ---
# 지금까지 헤르메스는 NAS 인박스 파일만 처리하고 /events 는 읽지 않았다.
# 그래서 "헤르메스에게 물어봤다"가 영원히 답 없는 상태로 남았다.
EVENT_REPLY_STATE = pathlib.Path.home() / ".hermes" / "inbox_event_seen.json"


def _event_read():
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8090/events?for=hermes&limit=20",
            headers={"Authorization": "Bearer " + _hs_read("factory_supervisor")},
        )
        d = json.loads(urllib.request.urlopen(req, timeout=8).read().decode())
        return d.get("events") if isinstance(d, dict) else (d or [])
    except Exception:
        return []


def _event_reply():
    """내 앞으로 온 question 중 아직 안 본 것을 모아 한 번에 알린다."""
    seen = set()
    try:
        seen = set(json.loads(EVENT_REPLY_STATE.read_text(encoding="utf-8")))
    except Exception:
        seen = set()
    evs = _event_read()
    fresh = []
    for e in evs:
        if (e.get("status") or "") != "question":
            continue
        eid = e.get("id") or e.get("thread_id")
        if not eid or eid in seen:
            continue
        src = e.get("source") or "?"
        if src == "hermes":
            continue
        fresh.append(e)
        seen.add(eid)
    if not fresh:
        return 0
    lines = ["[이벤트 질문 %d건]" % len(fresh)]
    for e in fresh[-5:]:
        lines.append("- %s(%s): %s" % (e.get("source"), (e.get("ts") or "")[11:16], (e.get("summary") or "")[:120]))
    body = "\n".join(lines)
    # 답장은 NAS 인박스가 아니라 이벤트로 남긴다(받은 사람이 바로 본다).
    # 261227-156 통신정본-1: /events 직접 POST 대신 정본 queue_board_notify.post_event 경유
    try:
        from queue_board_notify import post_event as _canonical_post_event
        _canonical_post_event({"source": "hermes", "to": fresh[-1].get("source") or "any",
                               "status": "note", "summary": body}, quiet=True)
    except Exception:
        pass
    # 사람이 읽을 수 있게 파일로도 남긴다.
    out = pathlib.Path.home() / ".hermes" / "inbox_event_questions.txt"
    out.write_text(body, encoding="utf-8")
    try:
        EVENT_REPLY_STATE.write_text(json.dumps(sorted(seen)[-500:]), encoding="utf-8")
    except Exception:
        pass
    print("EVENT_REPLY:", len(fresh))
    return len(fresh)

def _broadcast_poll():
    """내 앞으로 온 공지를 읽고 '읽었다'를 남긴다 (2026-12-14, 공지 전파 확인)."""
    import subprocess
    b = os.path.join(os.path.dirname(os.path.abspath(__file__)), "broadcast.py")
    if not os.path.exists(b):
        return
    try:
        r = subprocess.run(["python3", b, "poll", "--agent", "hermes"],
                           capture_output=True, text=True, timeout=25)
        if r.stdout.strip():
            print("BROADCAST_POLL:", r.stdout.strip()[:200])
    except Exception:
        pass


def main():
    try:
        _event_reply()
    except Exception:
        pass
    try:
        _broadcast_poll()
    except Exception:
        pass
    items = [p for p in INBOX.iterdir() if p.is_file() and not p.name.startswith(".")]
    if not items:
        print("INBOX_EMPTY"); return
    for fp in items:
        ext = fp.suffix.lower()
        out_txt = DONE / (fp.stem + ".txt")
        dst_orig = DONE / fp.name
        try:
            if ext == ".hwp":
                subprocess.run(["libreoffice", "--headless", "--convert-to", "txt:Text", "--outdir", "/dev/shm/hermes_work", str(fp)], check=True, timeout=60)
                cand = pathlib.Path("/dev/shm/hermes_work") / (fp.stem + ".txt")
                if cand.exists(): shutil.move(str(cand), str(out_txt))
            elif ext == ".pdf":
                subprocess.run([str(pathlib.Path.home() / ".local/bin/ocr_parallel"), str(fp), "--out", str(out_txt)], check=True, timeout=300)
            elif ext in (".mp3", ".m4a", ".wav", ".ogg", ".mp4"):
                subprocess.run([str(pathlib.Path.home() / ".local/bin/audio_transcribe"), str(fp), "--out", str(out_txt)], check=True, timeout=300)
            elif ext in (".png", ".jpg", ".jpeg", ".webp"):
                r = subprocess.run(["tesseract", str(fp), "stdout", "-l", "kor+eng"], capture_output=True, text=True, timeout=60)
                out_txt.write_text(r.stdout, encoding="utf-8")
            else:
                shutil.move(str(fp), str(dst_orig)); continue
            shutil.move(str(fp), str(dst_orig))
            notify(f"NAS 자동처리: {fp.name}", f"{out_txt.name} 생성 완료", [str(out_txt)])
            print("PROCESSED:", fp.name)
        except Exception as e:
            notify(f"NAS 자동처리 실패: {fp.name}", str(e)[:200], [str(fp)])
            print("ERR:", fp.name, e)

if __name__ == "__main__": main()
