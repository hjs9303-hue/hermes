#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AP056 — 공부앱 학습기록 시놀로지 NAS 자동 백업 (pickle_2, 2026-12-12)

원본(SSD, 읽기만 함)
  /home/fred9303/.hermes/services/runtime/dashboard/data/study_*.json
    · study_wrong_notes.json  오답노트
    · study_attempts.json     풀이 기록(정답률·스트릭)
    · study_memos.json        메모
    · study_planner.json      플래너·순공타이머
    · study_recent.json       이어보기
    · study_fsrs*.json        FSRS 복습 기록(있으면)
백업(NAS)
  /mnt/nas_10tb/hermes/01_부산교통공사_운전직/학습기록_백업/
    latest/<파일명>                 최신본 (tmp로 쓴 뒤 원자적 교체 + sha256 대조)
    snapshots/study_<YYYYMMDD_HHMMSS>.json   변경 시점 묶음 스냅샷 (최근 100개 보관)

원칙
  · 원본은 절대 지우거나 고치지 않는다(읽기 전용).
  · NAS가 느리거나 죽어도 앱 응답을 막지 않는다 — 이 스크립트는 별도 타이머로 따로 돈다.
  · NAS에 못 올리면 SSD 스풀(~/.hermes/hot_cache/study_backup_spool/)에 쌓아 두고 다음 실행에서 밀어 올린다.
  · 올린 뒤에는 sha256으로 같은 파일인지 확인하고 나서야 "됨"으로 기록한다.

사용
  python3 study_backup.py                 # 변경분 백업(타이머가 1분마다 호출)
  python3 study_backup.py --status        # 상태 요약
  python3 study_backup.py --verbose       # 변경 없어도 한 줄 남김
  python3 study_backup.py --dry-run       # 쓰지 않고 무엇을 할지 출력
  python3 study_backup.py --source-dir DIR --dest DIR   # 시험용 다른 경로
  python3 study_backup.py --restore snapshots/study_20261212_040500.json [--restore-dir DIR]
  python3 study_backup.py --restore latest/study_wrong_notes.json --live   # 원본 자리에 되돌리기(백업 사본은 화면 폴더 밖 날짜별 자리에 남김)

exit code: 0 = 백업됨/변경없음/스풀대기, 1 = 일부 실패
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
import base64
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

HOME = Path("/home/fred9303")
SRC_DIR = HOME / ".hermes/services/runtime/dashboard/data"
NAS_ROOT = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
DEST_DIR = NAS_ROOT / "학습기록_백업"
SPOOL = HOME / ".hermes/hot_cache/study_backup_spool"
STATE = HOME / ".hermes/hot_cache/study_backup_state.json"
LOCK = HOME / ".hermes/hot_cache/study_backup.lock"
LOG = HOME / ".hermes/logs/study_backup.log"
RESTORE_DIR = HOME / ".hermes/hot_cache/study_restore"

SNAP_KEEP = 100
SPOOL_KEEP = 50
RETRY = 3
# 학습 "상태"만 백업한다. 교재 본문·캐시·색인 같은 다시 만들 수 있는 것은 제외.
PATTERN = re.compile(
    r"^study_(wrong_notes|memos|planner|recent|attempts|fsrs[0-9a-z_]*|timer[0-9a-z_]*"
    r"|stopwatch[0-9a-z_]*|focus[0-9a-z_]*|stamina[0-9a-z_]*|goal[0-9a-z_]*)\.json$"
)
KEEP = {"wrong_notes": 400, "attempts": 300}


# ------------------------------------------------------------------ 작은 도구
def now():
    return datetime.now().astimezone()


def stamp():
    return now().strftime("%Y%m%d_%H%M%S")


def outside_bak(out):
    """화면 폴더 안이 아니라 날짜별 보관 자리에 백업 사본 경로를 만든다."""
    d = HOME / ".hermes/backups/dashboard" / now().strftime("%Y-%m-%d") / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d / (out.name + ".bak_%s" % stamp())


def log(msg, verbose_only=False):
    line = "[%s] %s" % (now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    if verbose_only:
        return
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        if LOG.stat().st_size > 400_000:  # 커지면 최근 400줄만 남긴다
            tail = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
            _atomic_write_text(LOG, "\n".join(tail) + "\n")
    except OSError:
        pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(262144), b""):
            h.update(chunk)
    return h.hexdigest()


# 시험용으로는 환경변수로 상태·스풀 위치를 바꿔 실제 상태를 건드리지 않게 한다
STATE_PATH = Path(os.environ.get("STUDY_BACKUP_STATE") or STATE)
SPOOL_PATH = Path(os.environ.get("STUDY_BACKUP_SPOOL") or SPOOL)


def load_state():
    try:
        d = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            # 261220-275: 상태 모양이 깨져도(files 리스트·문자열, 파일별 정보 깨짐,
            # consec_fail 숫자 아님) 백업 전체가 죽지 않게 읽을 때 바로잡는다
            files = d.get("files")
            if not isinstance(files, dict):
                files = {}
            d["files"] = {k: (v if isinstance(v, dict) else {})
                          for k, v in files.items()}
            try:
                d["consec_fail"] = max(0, int(d.get("consec_fail") or 0))
            except (TypeError, ValueError):
                d["consec_fail"] = 0
            return d
    except (OSError, ValueError):
        pass
    return {"files": {}, "consec_fail": 0}


def save_state(d):
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_PATH.with_suffix(".tmp")
        _atomic_write_text(tmp, json.dumps(d, ensure_ascii=False, indent=1))
        os.replace(tmp, STATE_PATH)
    except OSError as exc:
        log("상태 저장 실패: %s" % exc)


def atomic_copy(src, dst):
    """dst 옆에 tmp로 쓴 뒤 rename — 읽는 쪽이 반쪽 파일을 보지 않는다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp.%d" % os.getpid())
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def atomic_write_bytes(data, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp.%d" % os.getpid())
    try:
        _atomic_write_bytes(tmp, data)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def copy_verified(src, dst, label=""):
    """복사 후 sha256 대조. 3번까지 시도. 성공하면 해시를 돌려준다."""
    want = sha256(src)
    last = ""
    for i in range(1, RETRY + 1):
        try:
            atomic_copy(src, dst)
            got = sha256(dst)
            if got == want:
                return want, True
            last = "내용 불일치(%s != %s)" % (got[:12], want[:12])
        except OSError as exc:
            last = str(exc)[:160]
        time.sleep(1.5 * i)
    log("복사 실패 %s %s → %s : %s" % (label, src.name, dst, last))
    return want, False


# ------------------------------------------------------------------ 원본 찾기
def find_sources(src_dir):
    out = []
    if not src_dir.is_dir():
        return out
    for p in sorted(src_dir.iterdir()):
        if p.is_file() and PATTERN.match(p.name):
            out.append(p)
    return out


def read_json(path):
    # 261220-2142: 깨진 원본은 바이트 그대로(base64) 담아 복구 때 원문으로 되돌리고,
    # 읽지 못한 파일은 None(정상 null과 구분 안 됨) 대신 못 읽었다는 표시로 남긴다.
    try:
        raw = path.read_bytes()
    except OSError:
        return {"__unreadable__": True}
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {"__raw_b64__": base64.b64encode(raw).decode("ascii"), "__broken__": True}


def build_snapshot(sources, hashes):
    """지금 상태를 한 파일로 묶는다(사람이 열어 보기 쉬운 형태)."""
    bundle = {
        "app": "study-app",
        "kind": "학습기록 스냅샷",
        "taken_at": now().isoformat(timespec="seconds"),
        "source_dir": str(SRC_DIR),
        "files": {},
        "sha256": hashes,
    }
    for p in sources:
        bundle["files"][p.name] = read_json(p)
    return json.dumps(bundle, ensure_ascii=False, indent=1).encode("utf-8")


def prune_old(dir_path, keep, pattern="*.json"):
    try:
        files = sorted(dir_path.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return 0
    n = 0
    for p in files[keep:]:
        try:
            p.unlink()
            n += 1
        except OSError:
            pass
    return n


# ------------------------------------------------------------------ 스풀
# NAS가 죽어 있을 때 SSD에 쌓아 두는 곳. 다음 실행에서 순서대로 밀어 올린다.
# latest/ 는 항상 "가장 최근 정상 백업"을 유지해야 하므로 스풀에서 되돌려 덮지 않는다.
# 스냅샷만 쌓아 두었다가 올린다(그 시점 상태 보존).
def spool_snapshot(data):
    try:
        atomic_write_bytes(data, SPOOL_PATH / "snapshots" / ("study_%s.json" % stamp()))
        prune_old(SPOOL_PATH / "snapshots", SPOOL_KEEP)
        return True
    except OSError as exc:
        log("스풀 저장 실패: %s" % exc)
        return False


def flush_spool(dest, dry=False):
    sp = dest / "snapshots"
    pend = sorted((SPOOL_PATH / "snapshots").glob("*.json")) if (SPOOL_PATH / "snapshots").is_dir() else []
    pushed = 0
    for p in pend:
        if dry:
            log("  (dry) 스풀 올리기 %s" % p.name)
            continue
        try:
            atomic_copy(p, sp / p.name)
            if sha256(sp / p.name) == sha256(p):
                p.unlink()
                pushed += 1
            else:
                break
        except OSError as exc:
            log("스풀 올리기 실패(다음 실행에서 재시도): %s" % str(exc)[:120])
            break
    if pushed:
        log("스풀에 쌓여 있던 스냅샷 %d개를 NAS로 올렸어요" % pushed)
    return pushed


# ------------------------------------------------------------------ 본 작업
def run(src_dir, dest, dry=False, verbose=False):
    if not dry:
        try:
            _fsrs = sync_fsrs_from_attempts(Path(src_dir) / "study_attempts.json")
            if _fsrs["updated"]:
                log("FSRS 일정 갱신 %d건 (전체 %d장)" % (_fsrs["updated"], _fsrs["cards"]))
        except Exception as _exc:
            log("FSRS 일정 갱신 실패: %s" % _exc)
    sources = find_sources(src_dir)
    if not sources:
        # 261220-1159: 원본 0건을 백업 성공으로 숨기지 않는다
        log("백업할 학습기록 파일이 없어요 (%s)" % src_dir)
        return 1

    state = load_state()
    prev = state.get("files", {})
    cur, changed, read_fail = {}, [], []
    for p in sources:
        try:
            h = sha256(p)
        except OSError as exc:
            # 261220-1023: 못 읽은 원본을 변경 없음·백업 완료로 숨기지 않는다
            log("읽기 실패 %s: %s" % (p.name, exc))
            read_fail.append(p.name)
            continue
        cur[p.name] = {"sha256": h, "size": p.stat().st_size, "mtime": int(p.stat().st_mtime)}
        if prev.get(p.name, {}).get("sha256") != h:
            changed.append(p)

    ok = not read_fail
    if not changed:
        state["last_run"] = now().isoformat(timespec="seconds")
        if read_fail:
            state["consec_fail"] = int(state.get("consec_fail", 0)) + 1
            state["last_error"] = "원본 읽기 실패: %s" % ", ".join(read_fail)
        else:
            state["consec_fail"] = 0
        if not dry:
            save_state(state)
        if verbose and not read_fail:
            log("변경 없음 — %d개 파일 그대로" % len(sources), verbose_only=True)
        return 1 if read_fail else 0

    if dry:
        for p in changed:
            log("  (dry) 백업 대상 %s (%dB)" % (p.name, p.stat().st_size))
        return 0

    try:
        (dest / "latest").mkdir(parents=True, exist_ok=True)
        (dest / "snapshots").mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        # NAS가 안 붙어 있을 때: 스냅샷만 SSD 스풀에 남기고 조용히 물러난다
        bundle = build_snapshot([p for p in sources if p in changed], {k: v["sha256"] for k, v in cur.items()})
        spool_snapshot(bundle)
        state["consec_fail"] = int(state.get("consec_fail", 0)) + 1
        state["last_run"] = now().isoformat(timespec="seconds")
        state["last_error"] = str(exc)[:200]
        save_state(state)
        log("NAS에 못 붙었어요(%s) — 변경분 %d개를 SSD 스풀에 쌓아 뒀어요(다음 실행에서 재시도)" % (str(exc)[:80], len(changed)))
        if state["consec_fail"] in (6, 60):
            log("경고: NAS 학습기록 백업이 %d회 연속 실패 — 스풀 %d개 대기 중" % (
                state["consec_fail"], len(list((SPOOL_PATH / "snapshots").glob("*.json")))
                if (SPOOL_PATH / "snapshots").is_dir() else 0))
        # 261220-1159: 스풀에 쌓았어도 NAS 백업 실패를 성공으로 숨기지 않는다
        return 1

    # 1) 먼저 스냅샷(그 순간의 묶음)을 만든다 — 한 파일만 찍히는 어긋남을 막기 위해
    bundle = build_snapshot(sources, {k: v["sha256"] for k, v in cur.items()})
    snap_name = "study_%s.json" % stamp()
    try:
        atomic_write_bytes(bundle, dest / "snapshots" / snap_name)
    except OSError as exc:
        spool_snapshot(bundle)
        # 261220-1023: 스풀에 보관했어도 스냅샷 실패를 백업 완료로 숨기지 않는다
        ok = False
        log("스냅샷 쓰기 실패(%s) — SSD 스풀에 보관했어요" % str(exc)[:80])
        snap_name = None

    # 2) 파일별 최신본
    backed = []
    for p in changed:
        want, good = copy_verified(p, dest / "latest" / p.name, "latest")
        if good:
            backed.append(p.name)
            state.setdefault("files", {})[p.name] = {
                "sha256": want,
                "size": p.stat().st_size,
                "backed_at": now().isoformat(timespec="seconds"),
            }
        else:
            ok = False

    if ok:
        state["last_success"] = now().isoformat(timespec="seconds")
        state["last_change"] = now().isoformat(timespec="seconds")
        state["consec_fail"] = 0
        state.pop("last_error", None)
    else:
        state["consec_fail"] = int(state.get("consec_fail", 0)) + 1
    state["last_run"] = now().isoformat(timespec="seconds")
    save_state(state)

    flush_spool(dest, dry=False)
    old = prune_old(dest / "snapshots", SNAP_KEEP)
    log("백업 %s — 바뀐 파일 %s / 스냅샷 %s%s%s" % (
        "완료" if ok else "일부 실패",
        ", ".join(backed) or "없음",
        snap_name or "실패",
        " / 오래된 스냅샷 %d개 정리" % old if old else "",
        " / NAS %s" % dest,
    ))
    return 0 if ok else 1


# ------------------------------------------------------------------ 상태·복구
def status(dest):
    state = load_state()
    print("# 공부앱 학습기록 NAS 백업 상태")
    print("- NAS 경로: %s (%s)" % (dest, "있음" if dest.is_dir() else "없음"))
    print("- 마지막 실행: %s" % state.get("last_run", "기록 없음"))
    print("- 마지막 성공: %s" % state.get("last_success", "기록 없음"))
    print("- 연속 실패: %s" % state.get("consec_fail", 0))
    if state.get("last_error"):
        print("- 마지막 오류: %s" % state["last_error"])
    print("\n## 파일별")
    for name, info in sorted(state.get("files", {}).items()):
        print("  · %-26s %8dB  %s" % (name, info.get("size", 0), info.get("backed_at", "")))
    snap_dir, latest_dir = dest / "snapshots", dest / "latest"
    for label, d in (("스냅샷", snap_dir), ("최신본", latest_dir)):
        try:
            files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            files = []
        total = sum(p.stat().st_size for p in files)
        print("- NAS %s: %d개 %.1fKB%s" % (label, len(files), total / 1024.0,
                                          (" · 최근 " + files[0].name) if files else ""))
    try:
        pend = list((SPOOL_PATH / "snapshots").glob("*.json"))
    except OSError:
        pend = []
    print("- 스풀 대기: %d개 (%s)" % (len(pend), SPOOL_PATH))
    return 0


def restore(what, dest, restore_dir, live=False):
    # 261220-251: 복구 원본은 백업 폴더 안만 허용한다(../·절대경로로 밖을 읽지 않음)
    dest_r = dest.resolve()
    src = (dest / what).resolve()
    if os.path.commonpath([str(dest_r), str(src)]) != str(dest_r):
        log("복구 원본이 백업 폴더 밖에 있어요: %s" % what)
        return 1
    if not src.is_file():
        log("복구 원본이 없어요: %s" % src)
        return 1
    target = SRC_DIR if live else restore_dir
    target.mkdir(parents=True, exist_ok=True)
    if what.startswith("snapshots/"):
        try:
            data = json.loads(src.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log("스냅샷을 읽을 수 없어요(깨진 파일): %s" % src.name)
            return 1
        files = data.get("files") if isinstance(data, dict) else None
        if not isinstance(files, dict) or not files:
            log("스냅샷에 파일이 없어요: %s" % src.name)
            return 1
        # 쓰기 전에 이름부터 전부 본다: ../ 이름으로 복구 폴더 밖에 쓰지 않음
        for name in files:
            if not isinstance(name, str) or Path(name).name != name or name in ("", ".", ".."):
                log("스냅샷 파일 이름이 올바르지 않아요: %s" % name)
                return 1
        # 261220-2142: 쓰기 전에 전부 변환해 본다. 못 되돌리는 항목이 있으면
        # 일부만 덮지 않고 기존 파일을 지킨 채 실패로 알린다.
        payloads = {}
        for name, body in files.items():
            if isinstance(body, dict) and body.get("__unreadable__") is True:
                log("스냅샷에 읽지 못한 파일이 있어 복구하지 않아요: %s" % name)
                return 1
            if isinstance(body, dict) and body.get("__broken__") is True and isinstance(body.get("__raw_b64__"), str):
                try:
                    payloads[name] = base64.b64decode(body["__raw_b64__"], validate=True)
                except ValueError:
                    log("스냅샷 깨진 원본 표시가 올바르지 않아 복구하지 않아요: %s" % name)
                    return 1
            elif isinstance(body, dict) and set(body) == {"__raw__"} and isinstance(body["__raw__"], str):
                # 옛 스냅샷의 감싸개: 원문 글자로 되돌린다
                payloads[name] = body["__raw__"].encode("utf-8")
            else:
                payloads[name] = json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8")
        for name, payload in payloads.items():
            out = target / name
            if live and out.exists():
                shutil.copyfile(out, outside_bak(out))
            atomic_write_bytes(payload, out)
            log("복구 %s → %s" % (name, out))
    else:
        out = target / src.name
        if live and out.exists():
            shutil.copyfile(out, outside_bak(out))
        atomic_copy(src, out)
        log("복구 %s → %s" % (src.name, out))
    if live:
        log("※ 원본 자리에 되돌렸어요. 백업 사본은 화면 폴더 밖 날짜별 자리에 남아 있으니 확인 후 정리하세요.")
    else:
        log("※ 시험 복구 위치: %s (원본은 그대로예요). 원본에 적용하려면 --live" % target)
    return 0



# 270101-359: 실오답(study_attempts) -> FSRS 일정 연결.
# 기존 schedule_wrong_card_fsrs는 __main__ 가드 뒤에 있어 스크립트 실행 때는
# 정의조차 안 되고 호출자도 0곳이라 일정이 샘플 1건에 멈춰 있었다.
FSRS_SCHEDULE_PATH = HOME / ".hermes/state/study_fsrs_schedule.json"


def sync_fsrs_from_attempts(attempts_path, schedule_path=None):
    """최근 풀이가 오답인 문제를 FSRS 일정에 올린다. 멱등: 같은 ts는 다시 안 쓴다."""
    schedule_path = Path(schedule_path or FSRS_SCHEDULE_PATH)
    raw = json.loads(Path(attempts_path).read_text(encoding="utf-8"))
    rows = raw.get("items") if isinstance(raw, dict) else raw
    bank_path = Path(attempts_path).parent / "study_question_bank.json"
    bank = json.loads(bank_path.read_text(encoding="utf-8"))
    items = bank.get("items") if isinstance(bank, dict) else bank
    if not isinstance(items, list) or not items:
        raise ValueError("study_question_bank.json: 문항 목록이 비어 있거나 잘못됨")
    bank_ids = {str(item["id"]) for item in items
                if isinstance(item, dict) and item.get("id") is not None}
    if not bank_ids:
        raise ValueError("study_question_bank.json: 문항 ID가 없음")
    latest = {}
    for r in rows or []:
        if not isinstance(r, dict) or not r.get("qid"):
            continue
        qid = str(r["qid"])
        if qid not in bank_ids:
            continue
        if qid not in latest or str(r.get("ts") or "") >= str(latest[qid].get("ts") or ""):
            latest[qid] = r
    cur = {}
    if schedule_path.exists():
        try:
            cur = json.loads(schedule_path.read_text(encoding="utf-8"))
        except Exception:
            cur = {}
    if not isinstance(cur, dict):
        cur = {}
    changed = 0
    from datetime import timezone
    from fsrs import Scheduler, Card, Rating
    sched = Scheduler()
    for qid, r in latest.items():
        ts = str(r.get("ts") or "")
        prev = cur.get(qid) if isinstance(cur.get(qid), dict) else None
        if prev and str(prev.get("last_attempt_ts") or "") >= ts and ts:
            continue
        if r.get("ok") is True and not prev:
            continue
        rating = Rating.Again if r.get("ok") is False else Rating.Good
        when = None
        try:
            when = datetime.fromisoformat(ts).astimezone(timezone.utc) if ts else None
        except ValueError:
            when = None
        card, _ = sched.review_card(Card(), rating, review_datetime=when)
        cur[qid] = {"due": str(card.due)[:19], "state": str(card.state),
                    "last_attempt_ts": ts, "source": "study_attempts"}
        changed += 1
    if changed:
        schedule_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(schedule_path, json.dumps(cur, ensure_ascii=False, indent=2))
    return {"updated": changed, "cards": len(cur), "attempt_qids": len(latest)}


def main():
    ap = argparse.ArgumentParser(description="공부앱 학습기록 NAS 자동 백업")
    ap.add_argument("--source-dir")
    ap.add_argument("--dest")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--restore")
    ap.add_argument("--restore-dir")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--state", help="상태 파일 경로(시험용)")
    ap.add_argument("--spool", help="스풀 폴더(시험용)")
    ap.add_argument("--sync-fsrs", action="store_true", help="실오답을 FSRS 일정에 연결만 하고 종료")
    args = ap.parse_args()

    # 서로 다른 실행 방식의 옵션을 섞으면 일부가 조용히 무시되므로 시작 전에 막는다.
    if args.status and (args.restore is not None or args.live or args.restore_dir
                        or args.dry_run or args.verbose or args.source_dir):
        ap.error("--status는 --restore/--live/--restore-dir/--dry-run/--verbose/--source-dir와 함께 쓸 수 없어요")
    if args.restore is not None:
        if not args.restore:
            ap.error("--restore에는 복구할 백업 경로가 필요해요")
        if args.dry_run or args.verbose or args.source_dir or args.state or args.spool:
            ap.error("--restore는 --dry-run/--verbose/--source-dir/--state/--spool과 함께 쓸 수 없어요")
        if args.live and args.restore_dir:
            ap.error("--live와 --restore-dir는 함께 쓸 수 없어요")
    elif args.live or args.restore_dir:
        ap.error("--live/--restore-dir는 --restore와 함께 써야 해요")

    # 261219-1308: 빈 경로를 기본 자리로, 없는 원본 폴더를 백업 성공으로 넘기지 않는다
    for _name, _val in [("--source-dir", args.source_dir), ("--dest", args.dest),
                        ("--restore-dir", args.restore_dir), ("--state", args.state),
                        ("--spool", args.spool)]:
        if _val is not None and not _val.strip():
            ap.error(_name + " 경로가 비어 있어요")
    if args.source_dir and not Path(args.source_dir).is_dir():
        ap.error("--source-dir 폴더가 없어요: " + args.source_dir)

    global STATE_PATH, SPOOL_PATH
    if args.state:
        STATE_PATH = Path(args.state)
    if args.spool:
        SPOOL_PATH = Path(args.spool)
    src = Path(args.source_dir or SRC_DIR)
    dest = Path(args.dest or DEST_DIR)

    if args.sync_fsrs:
        print(json.dumps(sync_fsrs_from_attempts(src / "study_attempts.json"), ensure_ascii=False))
        return 0
    if args.status:
        return status(dest)
    if args.restore is not None:
        restore_dir = Path(args.restore_dir or RESTORE_DIR / now().strftime("%Y%m%d_%H%M%S"))
        return restore(args.restore, dest, restore_dir, args.live)

    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("이전 백업이 아직 돌고 있어요 — 이번 실행은 건너뜁니다")
            return 0
        return run(src, dest, dry=args.dry_run, verbose=args.verbose)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())

def schedule_wrong_card_fsrs(card_id, rating=1):
    import json, pathlib
    from fsrs import Scheduler, Card, Rating
    s = Scheduler()
    rmap = {1: Rating.Again, 2: Rating.Hard, 3: Rating.Good, 4: Rating.Easy}
    card, _ = s.review_card(Card(), rmap.get(rating, Rating.Again))
    out_p = pathlib.Path('/home/fred9303/.hermes/state/study_fsrs_schedule.json')
    cur = json.loads(out_p.read_text(encoding='utf-8')) if out_p.exists() else {}
    cur[str(card_id)] = {'due': str(card.due)[:19], 'state': str(card.state)}
    _atomic_write_text(out_p, json.dumps(cur, ensure_ascii=False, indent=2))
    return cur[str(card_id)]


def get_due_fsrs_count():
    import datetime, json, pathlib
    p = pathlib.Path('/home/fred9303/.hermes/state/study_fsrs_schedule.json')
    if not p.exists():
        return 0
    d = json.loads(p.read_text(encoding='utf-8'))
    now = datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
    return sum(1 for v in d.values() if v.get('due','') <= now)


def publish_fsrs_status_json():
    import json, pathlib
    due = get_due_fsrs_count()
    out = {'due_count': due}
    _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/services/runtime/dashboard/static/study_fsrs_status.json'), json.dumps(out, ensure_ascii=False))
    return out


def generate_wrong_note_hint_github(question: str, wrong_ans: str = "") -> str:
    from free_llm_helper import explain_wrong_item_github
    return explain_wrong_item_github(question, wrong_ans)
