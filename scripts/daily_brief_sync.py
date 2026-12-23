#!/usr/bin/env python3
import glob, json, os, sys, urllib.request

BDIR = os.environ.get("BRIEF_DIR") or "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/브리핑"
SNAP_URL = os.environ.get("SNAPSHOT_URL") or "http://127.0.0.1:8082/api/home/snapshot"

USAGE = """사용법: daily_brief_sync.py [--help]

가장 최근 브리핑 파일(.txt) 머리 1200자와 대시보드 스냅샷 일부를 JSON으로 출력합니다.
  --help   이 도움말을 보여 주고 종료(rc0)

종료 코드: 정상 0 · 브리핑 없음 1 · 스냅샷 조회 실패 1 · 모르는 인자 2
"""


def main(argv):
    args = argv[1:]
    if any(a in ("-h", "--help") for a in args):
        sys.stdout.write(USAGE)
        return 0
    if args:
        sys.stderr.write("알 수 없는 인자: %s\n\n" % " ".join(args))
        sys.stderr.write(USAGE)
        return 2

    files = sorted(glob.glob(BDIR + "/*.txt"), reverse=True)
    if not files:
        sys.stderr.write("브리핑 파일이 없습니다: %s\n" % BDIR)
        return 1
    latest = {"file": os.path.basename(files[0]),
              "head": open(files[0], encoding="utf-8", errors="ignore").read()[:1200]}

    try:
        snap = json.loads(urllib.request.urlopen(SNAP_URL, timeout=5).read().decode())
        snap_keys = {k: snap[k] for k in list(snap.keys())[:6] if not isinstance(snap[k], list)}
    except Exception as e:
        sys.stderr.write("스냅샷 조회 실패: %s\n" % e)
        return 1

    print(json.dumps({"latest_brief": latest, "dashboard": snap_keys}, ensure_ascii=False, indent=2))
    return 0



if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main(sys.argv))
