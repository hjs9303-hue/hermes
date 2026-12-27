#!/usr/bin/env python3
"""백업 보호 지도 — 여섯 백업이 무엇을 어디로 지키는지 한 장으로 묶는다.

왜: 백업이 여섯 개인데 서로 무엇을 지키는지, 마지막 성공이 언제인지, 복원을 해 본 적이
    있는지가 흩어져 있었다(261213-1001). 이 스크립트가 유닛 파일·systemctl·복원 시험
    기록을 읽어 지도 한 장을 만든다.

쓰는 법:
    python3 backup_protection_map.py            # 지도 만들기(NAS 공유에 저장)
    python3 backup_protection_map.py --print    # 화면에만
    python3 backup_protection_map.py --check    # 문제가 있으면 종료코드 1
    python3 backup_protection_map.py --json     # 기계가 읽는 형태

읽는 곳: ~/.config/systemd/user/<유닛>.{service,timer}, systemctl --user show,
        ~/.hermes/data/backup_restore_tests.json (복원 시험 기록)
쓰는 곳: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/백업_보호_지도.md
        ~/.hermes/data/backup_protection_map.json  (게이트가 읽음)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta

HOME = os.path.expanduser("~")
UNIT_DIR = os.path.join(HOME, ".config", "systemd", "user")
RECORD = os.path.join(HOME, ".hermes", "data", "backup_restore_tests.json")
OUT_MD = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백업_보호_지도.md"
OUT_JSON = os.path.join(HOME, ".hermes", "data", "backup_protection_map.json")

# 유닛 → (지키는 것, 대상 경로, 목적지, 최대 허용 공백, 담당)
#  공백(max_age)은 그 백업이 원래 도는 주기보다 넉넉하게 잡는다.
SPEC = {
    "hermes-weekly-backup": {
        "protects": "N100 운영 전체(.hermes·.config·docker 등)",
        "targets": ["/home/fred9303/.hermes", "/home/fred9303/.config", "/home/fred9303/docker"],
        "dest": "NAS 99_시스템_운영_백업/3일_풀백업/full (tar.gz)",
        "max_age": timedelta(days=4), "owner": "N100 타이머",
        "latest_glob": "/mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업/full/hermes_full_*.tar.gz",
        "note": "Mon·Thu·Sun 03:30. 대용량이라 직접 복원 시험 대신 월간 드릴 기록을 쓴다.",
    },
    "hermes-4tb-backup": {
        "protects": "핵심 운영자산 + 공유 폴더 + immich",
        "targets": ["/home/fred9303/.hermes", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유",
                    "/home/fred9303/immich"],
        "dest": "NAS 시놀로지(/mnt/nas_4tb) hermes_backup/daily (rsync)",
        "max_age": timedelta(hours=30), "owner": "N100 타이머",
        "note": "매일 02:00. 원본과 사본을 되읽어 대조하는 방식으로 시험한다.",
    },
    "hermes-dr-backup": {
        "protects": "운영 PostgreSQL(5434) + 지식 DB(5435)",
        "targets": ["db:5434", "db:5435"],
        "dest": "/mnt/nas_backup/hermes_backup/operating_os (.dump)",
        "max_age": timedelta(hours=30), "owner": "N100 타이머",
        "latest_glob": "/mnt/nas_backup/hermes_backup/operating_os/operating_5435_*.dump",
        "note": "매일 02:05. 덤프 목차를 pg_restore 로 읽어 복원 가능성만 확인(서버 복원은 안 함).",
    },
    "nvme-nas-backup": {
        "protects": "메모리·스크립트·스킬·설정 + 핵심 DB 스냅샷",
        "targets": ["/home/fred9303/.hermes/memories", "/home/fred9303/.hermes/scripts",
                    "/home/fred9303/.hermes/skills", "/home/fred9303/hot_cache"],
        "dest": "NAS 99_시스템_운영_백업/일일_스냅샷 (tar.zst)",
        "max_age": timedelta(hours=30), "owner": "N100 타이머",
        "latest_glob": "/mnt/nas_10tb/hermes/99_시스템_운영_백업/일일_스냅샷/hermes_core_*.tar.zst",
        "note": "매일 02:25. tar 안에서 파일 1개를 실제로 꺼내 내용까지 대조한다.",
    },
    "restic-backup-share": {
        "protects": "NAS 핵심 사본(공유·학습기록·투자 리서치/브리프·보고서·공부자료)",
        "targets": [
            "/mnt/nas_10tb/hermes/04_에이전트_협업/공유",
            "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습기록_백업",
            "/mnt/nas_10tb/hermes/02_투자_자산/리서치",
            "/mnt/nas_10tb/hermes/02_투자_자산/브리프",
            "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치",
            "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료",
        ],
        "dest": "N100 디스크 restic 저장소 (~/restic-repo, 일7·주4·월3)",
        "max_age": timedelta(hours=30), "owner": "N100 타이머",
        "note": "매일 02:40. NAS 밖 N100 이중 보관(매일 7일·주간 4주·월간 3개월). restic restore + check 시험.",
    },
    "important-data-backup": {
        "protects": "중요 자료 묶음",
        "targets": ["/mnt/nas_10tb/hermes/99_시스템_운영_백업/중요자료_백업"],
        "dest": "NAS 99_시스템_운영_백업/중요자료_백업 (tar.gz + sha256)",
        "max_age": timedelta(hours=30), "owner": "N100 타이머",
        "latest_glob": "/mnt/nas_10tb/hermes/99_시스템_운영_백업/중요자료_백업/*/*.tar.gz",
        "note": "매일 02:55. sha256 검사와 목록 읽기로 확인한다.",
    },
    "pg-dump-personalos": {
        "protects": "호스트 PostgreSQL(5435) personalos 주간 덤프",
        "targets": ["db:5435:personalos"],
        "dest": "N100 디스크 (~/nvme_backups/pg_dump_personalos_latest.dump)",
        "max_age": timedelta(days=8), "owner": "N100 타이머",
        "latest_glob": "/home/fred9303/nvme_backups/pg_dump_personalos_latest.dump",
        "note": "매주 일요일 03:35. NAS 밖 N100 DB 이중 보관. pg_restore 목차 읽기로 시험한다.",
    },
    "nas-mirror-weekly": {
        "protects": "N100 핵심 스냅샷 최신 2개 주간 미러",
        "targets": ["/home/fred9303/nvme_backups"],
        "dest": "NAS 시놀로지(/mnt/nas_4tb) hermes_backup_mirror (tar.zst)",
        "max_age": timedelta(days=8), "owner": "N100 타이머",
        "latest_glob": "/mnt/nas_4tb/hermes_backup_mirror/hermes_core_*.tar.zst",
        "note": "매주 일요일 03:40. tar.zst 파일 1개 부분 복원으로 시험한다.",
    },
    "study-nas-backup": {
        "protects": "공부앱 학습기록(study_*.json)",
        "targets": ["/mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습기록_백업"],
        "dest": "NAS 01_부산교통공사_운전직/학습기록_백업 (json)",
        "max_age": timedelta(days=14), "owner": "N100 타이머",
        "latest_glob": "/mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습기록_백업/latest/study_*.json",
        "note": "새벽 02~05시 5분 주기(변경 시 기록). 최신 json 파싱으로 시험한다.",
    },
}
RESTORE_MAX_AGE = timedelta(days=100)   # 분기 1회 기준(조금 여유)

# 261227-28 BACKUP_RESTORE_SPLIT_V1: '저장 성공(backup_ok)'과 '실제 복구 검증(restore_verified)'을
# 필드로 분리한다. 저장만 된 백업을 완료로 읽지 않게 함. 롤백: BACKUP_RESTORE_SPLIT_V1=0 (옛 출력 그대로)
_SPLIT_ENV = "BACKUP_RESTORE_SPLIT_V1"


def split_v1():
    return str(os.environ.get(_SPLIT_ENV, "1")).strip() != "0"


def sh(args, timeout=25):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def unit_info(unit):
    out = sh(["systemctl", "--user", "show", f"{unit}.service", "-p", "Result",
              "-p", "ActiveState", "-p", "ExecMainExitTimestamp", "-p", "ExecMainStartTimestamp"])
    d = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    cal = ""
    path = os.path.join(UNIT_DIR, f"{unit}.timer")
    if os.path.isfile(path):
        body = open(path, encoding="utf-8").read()
        m = re.search(r"^OnCalendar=(.*)$", body, re.M)
        if m:
            cal = m.group(1).strip()
        else:
            m2 = re.search(r"^OnUnitActiveSec=(.*)$", body, re.M)
            if m2:
                cal = f"새벽 02~05시 · {m2.group(1).strip()}초 주기"
    return {
        "result": d.get("Result") or "?",
        "active": d.get("ActiveState") or "?",
        "last_exit": d.get("ExecMainExitTimestamp") or "",
        "last_start": d.get("ExecMainStartTimestamp") or "",
        "on_calendar": cal,
    }


def parse_ts(text):
    """systemctl 시각 표기 'Sun 2026-12-13 04:21:47 KST' → datetime(로컬)."""
    m = re.search(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})", text or "")
    if not m:
        return None
    try:
        return datetime.fromisoformat(m.group(1) + "T" + m.group(2)).astimezone()
    except ValueError:
        return None


def load_restore():
    try:
        with open(RECORD, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001
        return {}
    latest = {}
    for item in data.get("history", []):
        unit = item.get("unit")
        if comment_skip(unit):
            continue
        if unit not in latest or (item.get("at") or "") > (latest[unit].get("at") or ""):
            latest[unit] = item
    return latest


def comment_skip(_unit):
    return False



def hub_success_ts(unit):
    """timer_hub_27 이 직접 실행해 systemd 실행 기록이 남지 않는 백업의 마지막 '성공' 시각.
    파일 mtime 이 아니라 실행 결과 내용(rc=0 · DONE)을 읽어 성공한 실행만 센다."""
    if unit == "hermes-4tb-backup":
        p = os.path.join(HOME, ".hermes", "state", "hermes_4tb_backup.last")
        try:
            kv = dict(line.strip().split("=", 1) for line in open(p, encoding="utf-8") if "=" in line)
        except OSError:
            return None
        if kv.get("rc", "").strip() != "0":
            return None
        return parse_ts(kv.get("finished", "").replace("T", " "))
    if unit == "restic-backup-share":
        for p in (os.path.join(HOME, ".hermes", "logs", "restic_backup_share.log"),
                  os.path.join(HOME, ".hermes", "logs", "restic_backup_share.log.1")):
            try:
                text = open(p, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if not lines:
                continue  # 로그 회전 직후 아직 오늘 실행 전 → 어제 로그(.1)를 본다
            done_at = None
            for i, ln in enumerate(lines):
                if ln.rstrip().endswith(" DONE"):
                    done_at = i
            if done_at is None or any(("SKIP" in ln or " FAIL" in ln) for ln in lines[done_at + 1:]):
                return None
            m = re.match(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", lines[done_at])
            if not m:
                return None
            try:
                return datetime.fromisoformat(m.group(1)).astimezone()
            except ValueError:
                return None
    return None

def latest_artifact_ts(pattern):
    if not pattern:
        return None
    files = [f for f in glob.glob(pattern) if os.path.isfile(f)]
    if not files:
        return None
    newest = max(files, key=os.path.getmtime)
    return datetime.fromtimestamp(os.path.getmtime(newest)).astimezone()


def build():
    now = datetime.now().astimezone()
    restores = load_restore()
    rows, problems = [], []
    for unit, spec in SPEC.items():
        info = unit_info(unit)
        last = parse_ts(info["last_exit"])
        result_label = info["result"]
        if last is None:
            st_ts = hub_success_ts(unit)
            if st_ts is not None:
                last = st_ts
                result_label = f"{result_label}(산출물 확인)"
        if (result_label == "exec-condition" or last is None) and spec.get("latest_glob") and os.environ.get("BPM_RESTIC_LOG_V1", "1") != "0":
            art_ts = latest_artifact_ts(spec["latest_glob"])
            if art_ts is not None:
                last = art_ts
                result_label = f"{result_label}(산출물 확인)"
        age = (now - last) if last else None
        ok_last = (
            (info["result"] == "success" or result_label.endswith("(산출물 확인)"))
            and age is not None
            and age <= spec["max_age"]
        )
        if not ok_last:
            reason = ("마지막 실행 기록 없음" if last is None
                      else f"마지막 성공 {age.total_seconds() / 3600:.1f}시간 전(기준 {spec['max_age']})"
                      if (info["result"] == "success" or result_label.endswith("(산출물 확인)"))
                      else f"마지막 결과 {info['result']}")
            problems.append(f"{unit}: {reason}")
        r = restores.get(unit)
        restore_at = parse_ts((r or {}).get("at", "").replace("T", " ")) if r else None
        restore_age = (now - restore_at) if restore_at else None
        restore_ok = bool(r and r.get("ok")) and restore_age is not None and restore_age <= RESTORE_MAX_AGE
        if not r:
            problems.append(f"{unit}: 복원 시험 기록 없음")
        elif not r.get("ok"):
            problems.append(f"{unit}: 복원 시험 실패({r.get('detail', '')[:60]})")
        elif restore_age and restore_age > RESTORE_MAX_AGE:
            problems.append(f"{unit}: 복원 시험 {restore_age.days}일 전(기준 100일)")
        row = {
            "unit": unit, "protects": spec["protects"], "targets": spec["targets"],
            "dest": spec["dest"], "cadence": info["on_calendar"], "note": spec["note"],
            "owner": spec["owner"],
            "last_success": last.isoformat(timespec="seconds") if last else None,
            "last_result": result_label, "last_ok": ok_last,
            "restore_at": r.get("at") if r else None,
            "restore_ok": restore_ok,
            "restore_method": (r or {}).get("method"),
            "restore_coverage": (r or {}).get("coverage"),
            "restore_detail": (r or {}).get("detail"),
        }
        if split_v1():
            # 저장 성공과 복구 검증을 이름 그대로 따로 둔다 — 저장만 된 백업은 '완료'가 아니다.
            row["backup_ok"] = bool(ok_last)
            row["restore_verified"] = bool(restore_ok)
            row["verified_state"] = (
                "verified" if (ok_last and restore_ok) else
                "backup_only" if ok_last else
                "restore_only" if restore_ok else "none")
        rows.append(row)
    out = {"generated_at": now.isoformat(timespec="seconds"), "rows": rows,
           "problems": problems, "ok": not problems,
           "restore_max_age_days": RESTORE_MAX_AGE.days}
    if split_v1():
        backup_only = [r["unit"] for r in rows if r.get("backup_ok") and not r.get("restore_verified")]
        out["split_version"] = 1
        out["backup_ok_count"] = sum(1 for r in rows if r.get("backup_ok"))
        out["restore_verified_count"] = sum(1 for r in rows if r.get("restore_verified"))
        out["total_count"] = len(rows)
        out["backup_ok_all"] = bool(rows) and all(r.get("backup_ok") for r in rows)
        out["restore_verified_all"] = bool(rows) and all(r.get("restore_verified") for r in rows)
        out["backup_only_units"] = backup_only
        out["completion_state"] = ("verified" if out["backup_ok_all"] and out["restore_verified_all"]
                                   else "backup_only" if out["backup_ok_all"] and backup_only else "incomplete")
    return out


def md(data):
    now = data["generated_at"][:16].replace("T", " ")
    lines = [
        "# 백업 보호 지도",
        "",
        f"만든 때: {now} · 자동 생성(`backup_protection_map.py`, 매일 07:05)",
        "",
        f"{len(data['rows'])}개 백업이 각각 무엇을 어디로 지키는지, 마지막 성공과 **마지막 복원 시험**을 한 장에 모았습니다.",
        "복원 시험을 통과하지 못한 백업은 '없는 것'으로 셉니다(100일 기준).",
        "",
        "| 백업 | 지키는 것 | 목적지 | 주기 | 마지막 성공 | 마지막 복원 시험 |",
        "|---|---|---|---|---|---|",
    ]
    for r in data["rows"]:
        mark = "✅" if r["last_ok"] else "❌"
        last = (r["last_success"] or "-").replace("T", " ")[:16]
        if r["restore_at"]:
            rmark = "✅" if r["restore_ok"] else "❌"
            rt = r["restore_at"].replace("T", " ")[:16]
            restore = f"{rmark} {rt} · {r['restore_coverage'] or ''}"
        else:
            restore = "❌ 기록 없음"
        cad = r["cadence"] or "-"
        lines.append(f"| {r['unit']} | {r['protects']} | {r['dest']} | {cad} | "
                     f"{mark} {last} | {restore} |")
    lines += ["", "## 복원 시험을 어떻게 했나", ""]
    for r in data["rows"]:
        lines.append(f"- **{r['unit']}** — {r['restore_method'] or '기록 없음'}"
                     f"{(' · ' + r['restore_detail']) if r['restore_detail'] else ''}")
    lines += ["", "## 위험한 작업 앞에 서는 문", "",
              "DSM 업그레이드·대량 삭제·저장소 이전·서비스 교체처럼 되돌리기 어려운 작업은 먼저 이 문을 통과시킵니다.",
              "",
              "```",
              "python3 ~/.hermes/scripts/backup_gate.py \\",
              "  --op \"DSM 업그레이드\" \\",
              "  --targets \"/mnt/nas_10tb/hermes/04_에이전트_협업/공유\" \\",
              "  --rollback \"업그레이드 전 스냅샷으로 되돌림\"",
              "```",
              "",
              "- 통과(0): 최근 24시간 안에 성공한 백업이 그 대상을 지키고 있고, 되돌림 절차와 대상 목록을 적었을 때",
              "- 거부(3): 최근 성공 백업이 없거나, 그 대상을 지키는 백업이 없거나, 복원 시험이 100일을 넘겼을 때",
              "- 적는 곳: `~/.hermes/data/backup_gate_log.jsonl`",
              ""]
    lines += ["## 지금 상태", ""]
    if data.get("split_version") == 1:
        lines.append(f"- 저장 성공(backup_ok): {data['backup_ok_count']}/{data['total_count']} · "
                     f"복구 검증(restore_verified): {data['restore_verified_count']}/{data['total_count']}")
        if data.get("backup_only_units"):
            lines.append("- 저장만 됐고 복구 검증이 없는 백업(완료 아님): " + ", ".join(data["backup_only_units"]))
    if data["ok"]:
        lines.append(f"✅ {len(data['rows'])}개 백업 모두 최근에 성공했고, 복원 시험도 100일 안에 통과했습니다.")
    else:
        lines.append(f"❌ 손볼 것 {len(data['problems'])}가지")
        for p in data["problems"]:
            lines.append(f"- {p}")
    lines += ["", "## 이 지도를 읽는 법", "",
              "- 마지막 성공 시각은 systemd 가 남긴 실행 결과(`Result=success`)와 종료 시각입니다.",
              "- 복원 시험 기록은 `~/.hermes/data/backup_restore_tests.json` 에 있습니다.",
              "- 백업끼리 합치지 않은 이유: 대상과 주기가 달라 하나로 합치면 한 곳이 깨질 때 전부 멈춥니다.",
              ""]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", dest="to_stdout", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()

    data = build()
    now = datetime.now().astimezone()
    # JSON 은 항상 갱신한다(게이트가 읽는다)
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(OUT_JSON + ".tmp", OUT_JSON)

    text = md(data)
    if not a.json:
        # NAS 가 없으면(마운트 전) 조용히 건너뛴다 — 기록은 JSON 에 남는다
        try:
            if os.path.isdir(os.path.dirname(OUT_MD)):
                with open(OUT_MD + ".tmp", "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(OUT_MD + ".tmp", OUT_MD)
        except OSError as exc:
            print(f"[warn] 지도 저장 실패: {exc}", file=sys.stderr)

    if a.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif a.to_stdout:
        print(text)
    else:
        print(f"보호 지도 갱신: {OUT_MD}")
        print(f"기계용: {OUT_JSON}")
        for r in data["rows"]:
            _tag = "" if data.get("split_version") != 1 else (f" · {r.get('verified_state', '')}")
            print(f"  {'✅' if r['last_ok'] else '❌'} {r['unit']:24} 마지막 성공 {(r['last_success'] or '-')[:16]}"
                  f" · 복원 {'✅' if r['restore_ok'] else '❌'}{_tag}")
        if data["problems"]:
            print("손볼 것:")
            for p in data["problems"]:
                print(f"  - {p}")
    if a.check:
        return 0 if data["ok"] else 1
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
