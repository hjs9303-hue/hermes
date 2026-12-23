#!/usr/bin/env python3
"""백업 복원 시험 — 여섯 백업에서 실제로 한 조각을 되살려 보고 결과를 남긴다.

왜: 백업 파일이 있다는 것과 '되살릴 수 있다'는 것은 다르다. 복원을 해 보지 않은
    백업은 없는 것과 같게 센다(261213-1001). 이 스크립트는 백업마다 가능한 범위에서
    실제 복원을 해 보고, 결과를 ~/.hermes/data/backup_restore_tests.json 에 남긴다.
    보호 지도(backup_protection_map.py)가 이 기록을 읽어 '마지막 복원 시험' 칸에 쓴다.

쓰는 법:
    python3 backup_restore_test.py                # 여섯 개 전부 시험
    python3 backup_restore_test.py --only restic-backup-share
    python3 backup_restore_test.py --json         # 결과를 JSON 으로만
    python3 backup_restore_test.py --list         # 대상만 보기

정직하게 적는 것: 백업마다 되살릴 수 있는 범위가 다르다. 전체 tar(15GB)를 매번 풀 수는
    없으므로 '부분 복원'은 앞부분 파일 1개를 실제로 꺼내 내용을 확인하는 방식이고,
    무엇을 했는지(method)와 범위(coverage)를 결과에 같이 적는다. 전체 검사 여부를
    속이지 않는다.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime

HOME = os.path.expanduser("~")
RECORD = os.path.join(HOME, ".hermes", "data", "backup_restore_tests.json")
UNITS = [
    "hermes-weekly-backup",
    "hermes-4tb-backup",
    "hermes-dr-backup",
    "nvme-nas-backup",
    "restic-backup-share",
    "important-data-backup",
    "pg-dump-personalos",
    "nas-mirror-weekly",
    "study-nas-backup",
]


def run(cmd, timeout=240, env=None, input_bytes=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, env=e, input=input_bytes)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, b"", f"시간 초과({timeout}초)".encode()
    except Exception as exc:  # noqa: BLE001
        return 125, b"", str(exc).encode()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_in_dir(cmd, cwd, timeout=240):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, b"", f"시간 초과({timeout}초)".encode()
    except Exception as exc:  # noqa: BLE001
        return 125, b"", str(exc).encode()


def latest(pattern):
    files = [f for f in glob.glob(pattern) if os.path.isfile(f)]
    return max(files, key=os.path.getmtime) if files else None


# ---------- 백업별 복원 시험 ----------

def test_restic():
    repo = os.environ.get("RESTIC_REPOSITORY", os.path.join(HOME, "restic-repo"))
    pw = os.environ.get("RESTIC_PASSWORD_FILE", os.path.join(HOME, ".restic-password"))
    env = {"RESTIC_REPOSITORY": repo, "RESTIC_PASSWORD_FILE": pw}
    rc, out, err = run(["restic", "snapshots", "--json"], 120, env)
    if rc != 0:
        return False, "restic 스냅샷 목록", "부분", f"저장소를 열지 못함: {err.decode()[:120]}"
    snaps = json.loads(out or b"[]")
    if not snaps:
        return False, "restic 스냅샷 목록", "부분", "스냅샷이 없음"
    snap = sorted(snaps, key=lambda s: s.get("time") or "")[-1]
    # 스냅샷 안에서 작은 파일 하나를 골라 실제로 되살린다
    rc, out, err = run(["restic", "ls", snap.get("short_id") or "latest", "--json"], 180, env)
    pick = None
    if rc == 0:
        for line in out.decode(errors="ignore").splitlines():
            try:
                item = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if item.get("type") == "node" and item.get("size") and item["size"] < 200000:
                pick = item.get("path")
                break
    tmp = tempfile.mkdtemp(prefix="restic_restore_")
    commands = [["restic", "restore", snap.get("short_id") or "latest", "--target", tmp]]
    if pick:
        commands[0] += ["--include", pick]
    rc, out, err = run(commands[0], 240, env)
    files = [os.path.join(dp, f) for dp, _, fs in os.walk(tmp) for f in fs]
    ok = rc == 0 and len(files) > 0
    coverage = "부분(파일 1개)" if pick else f"전체({len(files)}개)"
    detail = (f"스냅샷 {snap.get('short_id')} · 되살린 파일 {len(files)}개"
              if ok else f"복원 실패 rc={rc} {err.decode()[:120]}")
    check_note = ""
    rc2, _, err2 = run(["restic", "check"], 240, env)
    check_note = " · 저장소 무결성 검사 통과" if rc2 == 0 else f" · 저장소 검사 실패 {err2.decode()[:80]}"
    subprocess.run(["rm", "-rf", tmp], check=False, timeout=60)
    return ok, "restic restore + restic check", coverage, detail + check_note


NVME_CANDIDATES = [
    ".hermes/memories/MEMORY_INDEX.json",
    ".hermes/memories/USER_INDEX.json",
    ".hermes/config.yaml",
    ".hermes/memories/MEMORY.md.bak_20261211",
]


def test_nvme():
    arch = latest("/mnt/nas_10tb/hermes/99_시스템_운영_백업/일일_스냅샷/hermes_core_*.tar.zst")
    if not arch:
        return False, "tar.zst 부분 복원", "부분(파일 1개)", "NAS 에 tar.zst 가 없음"
    for member in NVME_CANDIDATES:
        rc, out, err = run(["tar", "-I", "zstd", "-xOf", arch, member], 180)
        if rc == 0 and out.strip():
            live = os.path.join(HOME, member)
            same = ""
            if os.path.isfile(live) and not os.path.islink(live):
                same = (" · 현재 파일과 내용 일치" if sha256(live) == hashlib.sha256(out).hexdigest()
                        else " · 현재 파일과 내용 다름(백업 뒤 변경됨)")
            return True, "tar.zst 부분 복원(파일 1개)", "부분(파일 1개)", \
                f"{os.path.basename(arch)} · {member} {len(out)}바이트 복원{same}"
    return False, "tar.zst 부분 복원", "부분(파일 1개)", f"후보 {len(NVME_CANDIDATES)}개 모두 꺼내지 못함"


def test_weekly():
    """전체 tar(15GB)를 직접 읽으면 NAS I/O 가 몰려 N100 브리지가 죽는다(2026-12-13 재현).
    대신 매월 1일 도는 복구 드릴 기록을 읽는다. 드릴은 tar 안의 핵심 파일 6개와
    PG 덤프 목차를 확인하므로, 무엇을 확인했는지 그대로 옮겨 적는다."""
    logs = sorted(glob.glob(os.path.join(HOME, ".hermes", "logs", "monthly-drill.log*")))
    best = None
    for path in logs:
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except OSError:
            continue
        m = re.findall(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\].*?DRILL COMPLETE: (\d+)/(\d+) PASS \((\d+) FAIL\)", text)
        if not m:
            continue
        at, passed, total, failed = m[-1]
        tgt = re.findall(r"TARGET: (\S+)", text)
        item = {"at": at, "passed": int(passed), "total": int(total),
                "failed": int(failed), "target": tgt[-1] if tgt else "?"}
        if best is None or item["at"] > best["at"]:
            best = item
    if not best:
        # 드릴 로그가 없으면 tar 파일이 있는지만 확인하고 '시험 안 됨'으로 적는다
        arch = latest("/mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업/full/hermes_full_*.tar.gz")
        return False, "월간 복구 드릴 기록", "기록 없음", \
            (f"드릴 로그 없음 · tar 존재: {os.path.basename(arch) if arch else '없음'}")
    ok = best["failed"] == 0 and best["total"] > 0
    detail = (f"{best['at']} 드릴 {best['passed']}/{best['total']} 통과 · 대상 {best['target']}")
    return ok, "월간 복구 드릴 기록(tar 핵심파일·PG 덤프 목차)", "드릴 범위", detail


def test_dr():
    dumps = []
    for base in ("/mnt/nas_backup/hermes_backup/operating_os", os.path.join(HOME, "db_backup", "operating_os")):
        dumps += glob.glob(os.path.join(base, "operating_5434_*.dump")) + \
                 glob.glob(os.path.join(base, "operating_5435_*.dump"))
    if not dumps:
        return False, "pg 덤프 목차 읽기", "구조 검사(전체 복원 아님)", "운영 DB 덤프가 없음"
    newest = {}
    for d in dumps:
        kind = "5434" if "operating_5434_" in d else "5435"
        if kind not in newest or os.path.getmtime(d) > os.path.getmtime(newest[kind]):
            newest[kind] = d
    oks, notes = 0, []
    for kind, path in sorted(newest.items()):
        rc, out, err = run(["pg_restore", "--list", path], 180)
        entries = out.decode(errors="ignore").count("\n") if rc == 0 else 0
        if rc == 0 and entries > 0:
            oks += 1
            notes.append(f"{kind}: 목차 {entries}줄")
        else:
            notes.append(f"{kind}: 실패 rc={rc}")
    ok = oks == len(newest)
    return ok, "pg_restore 목차 읽기(복원 가능성)", "구조 검사(서버 복원 아님)", " · ".join(notes)


def _compare_files(pairs):
    checked, good, notes = 0, 0, []
    for src, dst in pairs:
        if not (os.path.isfile(src) and os.path.isfile(dst)):
            continue
        checked += 1
        if os.path.getsize(src) == os.path.getsize(dst) and sha256(src) == sha256(dst):
            good += 1
        else:
            notes.append(os.path.basename(src))
    return checked, good, notes


def test_4tb():
    base = "/mnt/nas_4tb/hermes_backup/daily"
    pairs = []
    # systemd 유닛과 스크립트에서 실제로 존재하는 짝을 골라 되읽어 대조한다
    for name in sorted(os.listdir(os.path.join(base, "systemd_user")))[:20] \
            if os.path.isdir(os.path.join(base, "systemd_user")) else []:
        if name.endswith(".service"):
            pairs.append((os.path.join(HOME, ".config", "systemd", "user", name),
                          os.path.join(base, "systemd_user", name)))
        if len(pairs) >= 3:
            break
    for name in ("README_PREFLIGHT.md", "WRAPPER_STANDARD.md", "backup_map.py"):
        pairs.append((os.path.join(HOME, ".hermes", "scripts", name),
                      os.path.join(base, "scripts", name)))
        if len(pairs) >= 5:
            break
    checked, good, notes = _compare_files(pairs)
    if checked == 0:
        return False, "rsync 사본 되읽어 대조", "표본(파일 3개)", "대조할 파일을 찾지 못함"
    detail = f"{good}/{checked}개 파일이 원본과 같은 내용으로 되읽힘"
    if notes:
        detail += f" (다름: {', '.join(notes[:3])} — 백업 뒤 원본이 바뀌었을 수 있음)"
    return good > 0, "rsync 사본 되읽어 대조", f"표본(파일 {checked}개)", detail


def test_important():
    days = sorted(glob.glob("/mnt/nas_10tb/hermes/99_시스템_운영_백업/중요자료_백업/*/"), reverse=True)
    if not days:
        return False, "중요자료 tar.gz 검증", "부분(무결성+파일 1개)", "중요자료 백업 폴더가 없음"
    arch = latest(os.path.join(days[0], "*.tar.gz"))
    if not arch:
        return False, "중요자료 tar.gz 검증", "부분", f"{days[0]} 에 tar.gz 가 없음"
    shafile = arch + ".sha256"
    sha_note = "sha256 파일 없음"
    if os.path.isfile(shafile):
        # sha256 파일 안에는 파일 이름만 적혀 있어 그 폴더에서 검사해야 한다
        rc, out, err = run_in_dir(["sha256sum", "-c", os.path.basename(shafile)],
                                  os.path.dirname(arch), 240)
        sha_note = "sha256 검사 통과" if rc == 0 else f"sha256 불일치({out.decode()[:80]})"
        if rc != 0:
            return False, "중요자료 tar.gz 검증", "부분", sha_note
    rc, out, err = run(["tar", "-tzf", arch], 240)
    members = [m for m in out.decode(errors="ignore").splitlines() if m and not m.endswith("/")]
    detail = f"{os.path.basename(arch)} · {sha_note} · 파일 {len(members)}개"
    return rc == 0 and len(members) > 0, "중요자료 tar.gz 무결성+목록", "부분(목록)", detail


def test_pg_personalos():
    dump = os.path.join(HOME, "nvme_backups", "pg_dump_personalos_latest.dump")
    if not os.path.isfile(dump):
        return False, "pg_restore 목차 읽기", "구조 검사(서버 복원 아님)", "N100 personalos 덤프가 없음"
    rc, out, err = run(["pg_restore", "--list", dump], 180)
    entries = out.decode(errors="ignore").count("\n") if rc == 0 else 0
    if rc == 0 and entries > 0:
        return True, "pg_restore 목차 읽기(복원 가능성)", "구조 검사(서버 복원 아님)", \
            f"pg_dump_personalos_latest.dump · 목차 {entries}줄"
    return False, "pg_restore 목차 읽기", "구조 검사(서버 복원 아님)", f"실패 rc={rc} {err.decode()[:80]}"


def test_nas_mirror():
    arch = latest("/mnt/nas_4tb/hermes_backup_mirror/hermes_core_*.tar.zst")
    if not arch:
        return False, "4TB 미러 tar.zst 부분 복원", "부분(파일 1개)", "4TB 미러에 tar.zst 가 없음"
    for member in NVME_CANDIDATES:
        rc, out, err = run(["tar", "-I", "zstd", "-xOf", arch, member], 180)
        if rc == 0 and out.strip():
            return True, "4TB 미러 tar.zst 부분 복원(파일 1개)", "부분(파일 1개)", \
                f"{os.path.basename(arch)} · {member} {len(out)}바이트 복원"
    return False, "4TB 미러 tar.zst 부분 복원", "부분(파일 1개)", f"후보 {len(NVME_CANDIDATES)}개 모두 꺼내지 못함"


def test_study_backup():
    files = sorted(glob.glob("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습기록_백업/latest/study_*.json"))
    if not files:
        return False, "학습기록 JSON 무결성 검사", "전체", "최신 study_*.json 파일이 없음"
    ok_cnt, bad = 0, []
    for path in files:
        try:
            with open(path, encoding="utf-8") as f:
                json.load(f)
            ok_cnt += 1
        except Exception as exc:  # noqa: BLE001
            bad.append(f"{os.path.basename(path)}({exc})")
    ok = ok_cnt == len(files) and ok_cnt > 0
    detail = f"study_*.json {ok_cnt}/{len(files)}개 파싱 통과" + (f" · 실패: {', '.join(bad[:2])}" if bad else "")
    return ok, "학습기록 JSON 파싱 검사", f"전체({len(files)}개)", detail


TESTS = {
    "hermes-weekly-backup": test_weekly,
    "hermes-4tb-backup": test_4tb,
    "hermes-dr-backup": test_dr,
    "nvme-nas-backup": test_nvme,
    "restic-backup-share": test_restic,
    "important-data-backup": test_important,
    "pg-dump-personalos": test_pg_personalos,
    "nas-mirror-weekly": test_nas_mirror,
    "study-nas-backup": test_study_backup,
}


def load_record():
    try:
        with open(RECORD, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {"history": []}


def save_record(rec):
    os.makedirs(os.path.dirname(RECORD), exist_ok=True)
    tmp = RECORD + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    os.replace(tmp, RECORD)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    if a.list:
        for u in UNITS:
            print(u)
        return 0

    units = [a.only] if a.only else UNITS
    rec = load_record()
    results, failed = [], 0
    for unit in units:
        fn = TESTS.get(unit)
        if not fn:
            print(f"모르는 백업 이름: {unit}")
            return 2
        t0 = time.time()
        try:
            ok, method, coverage, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, method, coverage, detail = False, "시험 중 예외", "-", str(exc)[:160]
        item = {"unit": unit, "at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "ok": ok, "method": method, "coverage": coverage,
                "detail": detail, "elapsed_sec": round(time.time() - t0, 1)}
        # 드릴 기록을 그대로 옮기는 경우, 기록 시각도 드릴을 돌린 시각으로 적는다
        m = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) 드릴", detail or "")
        if unit == "hermes-weekly-backup" and m:
            item["at"] = datetime.fromisoformat(m.group(1)).astimezone().isoformat(timespec="seconds")
            item["source"] = "monthly-drill-log"
        results.append(item)
        if not ok:
            failed += 1
        if not a.json:
            print(f"{'✅' if ok else '❌'} {unit}")
            print(f"   방법: {method} · 범위: {coverage}")
            print(f"   결과: {detail} ({item['elapsed_sec']}초)")

    rec.setdefault("history", []).extend(results)
    rec["history"] = rec["history"][-120:]
    rec["last_run"] = datetime.now().astimezone().isoformat(timespec="seconds")
    save_record(rec)

    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print(f"\n복원 시험 {len(results) - failed}/{len(results)} 통과 · 기록: {RECORD}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
