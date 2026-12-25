#!/usr/bin/env python3
"""270 후속: 우회 이동 즉시 미러 감시자 (무토큰).
티켓 파일을 누가 직접 mv/수정해도 inotify 로 잡아 1~2초 안에 queue.db 거울을
행 단위로 대조한다. guard(2분)의 before==0 연속 판정이 성립하게 하는 강제층.
"""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
import queue_db

ROOT = queue_db.DEFAULT_ROOT
LOG = Path.home() / ".hermes/logs/queue_mirror_watch.log"

def reconcile_once(root=ROOT, db=queue_db.DB_PATH):
    root = Path(root)
    before = queue_db.check(root, db, limit=100000)
    if not before["mismatch_count"]:
        return 0
    fixed = 0
    for rel in before["missing_in_db"] + [c["filename"] for c in before["changed"]]:
        fp = root / rel
        if not fp.exists():
            continue
        folder, holder = queue_db._rel_folder_holder(rel)
        if queue_db.mirror(rel, queue_db.parse_meta(fp), folder=folder, holder=holder, db=db):
            fixed += 1
    for rel in before["extra_in_db"]:
        if queue_db.remove(rel, db=db):
            fixed += 1
    return fixed

def main():
    if "--once" in sys.argv:
        print(reconcile_once()); return
    if "--selftest" in sys.argv:
        import tempfile, shutil, os
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "q"; (root / "대기").mkdir(parents=True); (root / "진행중" / "w1").mkdir(parents=True)
            db = Path(td) / "q.db"
            f = root / "대기" / "T1.md"
            f.write_text('---\nid: "T1"\nowner: "any"\ntitle: "시험"\n---\n본문\n', encoding="utf-8")
            queue_db.sync(root, db)
            shutil.move(str(f), str(root / "진행중" / "w1" / "T1.md"))  # 우회 이동 재현
            assert queue_db.check(root, db)["mismatch_count"] > 0
            reconcile_once(root, db)
            assert queue_db.check(root, db)["mismatch_count"] == 0
            print("SELFTEST_OK"); return
    reconcile_once()
    proc = subprocess.Popen(
        ["inotifywait", "-m", "-r", "-q", "-e", "close_write,moved_to,moved_from,create,delete",
         "--format", "%w%f", str(ROOT)],
        stdout=subprocess.PIPE, text=True)
    # 2026-12-22 A담당: 예전엔 1초 스로틀 구간 이벤트를 continue 로 버려
    # 그 이동은 다음 이벤트나 guard(2분)까지 거울이 어긋난 채 남았고,
    # 큐에 쌓인 이벤트마다 전량 check 를 다시 돌렸다. 버리지 말고
    # 디바운스: 0.3초 조용해질 때까지(최대 2초) 모아 한 번만 대조한다.
    import os, select
    # 261225 rx261225: 이벤트 폭주 때 1초 체크(3,765티켓)를 2~3초 간격으로 연달아 돌던 것 완화 — 최소 10초 간격.
    #   (inotify 이벤트는 파이프에 버퍼링되고 다음 대조가 전체 상태를 다시 보므로 10초 늦어도 결과는 같다)
    #   롤백: QUEUE_MIRROR_COOLDOWN=0 또는 파일 복원 + 서비스 재시작
    _cooldown = float(os.environ.get("QUEUE_MIRROR_COOLDOWN", "10") or 0)
    _last_reconcile = 0.0
    fd = proc.stdout.fileno()
    while True:
        r, _, _ = select.select([fd], [], [], 30)
        if not r:
            continue
        if not os.read(fd, 65536):
            break
        deadline = time.time() + 2.0
        while time.time() < deadline:
            r, _, _ = select.select([fd], [], [], 0.3)
            if not r or not os.read(fd, 65536):
                break
        try:
            if _cooldown > 0:
                _wait = _cooldown - (time.time() - _last_reconcile)
                if _wait > 0:
                    time.sleep(_wait)
            n = reconcile_once()
            _last_reconcile = time.time()
            if n:
                with open(LOG, "a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%F %T')} fixed={n}\n")
        except Exception as e:
            with open(LOG, "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%F %T')} error={e}\n")
if __name__ == "__main__":
    main()
