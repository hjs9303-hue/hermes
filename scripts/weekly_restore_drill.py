#!/usr/bin/env python3
"""weekly_restore_drill.py — 주간 복원 훈련 + NAS 용량 정리 연결 (구조개선 5번, 0토큰)

- 매주 토 04:40 (systemd user timer). 실제 자료 무손상: 격리 /tmp 에 표본+DB만 풀어 검사
  (restore_rehearsal.rehearsal 재사용). 성공/시간을 로그+state JSON 에 기록.
- NAS(4TB) 용량 실측. 사용률 >=85% 일 때만 정리 계획을 세운다:
  오래된 사본부터(GFS 만료분, nas_4tb_gfs_rotate dry-run) -> 삭제 전 아카이브 원칙:
  이 스크립트는 어떤 경우에도 삭제하지 않는다. --apply-cleanup 을 줘도
  아카이브 이동(manifest 기록 후 /mnt/nas_10tb/.../_archive 로 이동)까지만 하고,
  실제 삭제는 사람이 아카이브 확인 후 별도 승인으로 한다.
- 기존 훈련과 역할 분리: 월간 hermes-monthly-restore-drill(풀백업 tar),
  분기 backup_restore_test, 월간 offsite_restore_test 는 그대로. 이건 주간 코어 복원.
"""
import json, shutil, subprocess, sys, time
from pathlib import Path

HOME = Path.home()
SCRIPTS = HOME / ".hermes/scripts"
LOG = HOME / ".hermes/logs/weekly_restore_drill.log"
STATE = HOME / ".hermes/state/weekly_restore_drill.json"
NAS4 = Path("/mnt/nas_4tb")
ARCHIVE_BASE = Path("/mnt/nas_10tb/hermes/99_시스템_운영_백업/_archive_nas4tb")
THRESHOLD_PCT = 85
sys.path.insert(0, str(SCRIPTS))


def nas_capacity():
    try:
        u = shutil.disk_usage(NAS4)
        return {"total_gb": round(u.total / 1e9, 1), "used_gb": round(u.used / 1e9, 1),
                "free_gb": round(u.free / 1e9, 1),
                "used_pct": round(u.used * 100 / u.total, 1)}
    except Exception as e:
        return {"error": str(e)}


def gfs_plan():
    """기존 GFS 회전기의 dry-run 계획(삭제 0). 오래된 만료분부터."""
    try:
        r = subprocess.run([sys.executable, str(SCRIPTS / "nas_4tb_gfs_rotate.py"), "--dry-run"],
                           capture_output=True, text=True, timeout=180)
        plan = json.loads(r.stdout)
        plan.pop("kept", None)
        return plan
    except Exception as e:
        return {"error": str(e)[:200]}


def archive_candidates(plan):
    """삭제 전 아카이브: 만료 후보를 manifest와 함께 아카이브로 '이동'만 한다(삭제 아님).
    --apply-cleanup + 임계 초과일 때만 호출된다."""
    moved = []
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest_dir = ARCHIVE_BASE / stamp
    for item in plan.get("pruned", []) or plan.get("pruned_sample", []):
        src = Path(item["path"])
        if not src.exists():
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        shutil.move(str(src), str(dest))
        moved.append({"from": str(src), "to": str(dest), "date": item.get("date")})
    if moved:
        (dest_dir / "MANIFEST.json").write_text(
            json.dumps({"archived_at": stamp, "moved": moved,
                        "note": "삭제 전 아카이브. 삭제는 사람 확인+별도 승인 후에만."},
                       ensure_ascii=False, indent=1), encoding="utf-8")
    return moved


def main():
    apply_cleanup = "--apply-cleanup" in sys.argv
    t0 = time.time()
    import restore_rehearsal
    drill = restore_rehearsal.rehearsal(full=True)  # 전체 풀기 실측 1.4s — 표본보다 강하게
    cap = nas_capacity()
    plan = gfs_plan() if cap.get("used_pct", 0) >= THRESHOLD_PCT else {
        "skipped": f"used_pct {cap.get('used_pct')} < {THRESHOLD_PCT} — 정리 불필요",
        "pruned_count": 0, "deleted_count": 0}
    moved = []
    if apply_cleanup and cap.get("used_pct", 0) >= THRESHOLD_PCT:
        moved = archive_candidates(plan)
    result = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
              "drill_ok": bool(drill.get("ok")), "drill": drill,
              "nas4tb": cap, "cleanup_plan": plan,
              "archived": moved, "deleted": 0,
              "elapsed_sec": round(time.time() - t0, 1)}
    LOG.parent.mkdir(parents=True, exist_ok=True)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(result, ensure_ascii=False)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    STATE.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(line)
    return 0 if result["drill_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
