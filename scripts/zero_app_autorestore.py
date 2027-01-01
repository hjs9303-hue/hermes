#!/usr/bin/env python3
"""zero_app_autorestore.py — 5대 앱(8082) 깨짐 감지 시 직전 정상 스냅샷 자동 복원 (261219-ZT05).

5분마다 hq_check_all.py 묶음이 `--apply`로 부른다(새 타이머 없음 · LLM 0회 · 토큰 0).

- 5개 앱(/, /study-app, /shift-app, /music-app, /invest.html)에 HTTP 200 + 최소 크기를 확인한다.
- 정상이면 라이브 파일을 ~/.hermes/state/app_autorestore/<name>.html 로 스냅샷(마지막 정상본).
- 이상(비200·최소 크기 미달·연결 실패)이면 마지막 정상 스냅샷을 라이브 파일에 복원하고 다시 확인한다.
  · 복원 전에 깨진 라이브 파일은 ~/.hermes/backups/dashboard/<날짜>/<파일>.bak_autorestore_<ts> 로 보존.
  · 같은 앱 10분 쿨다운 · 전체 1시간 6회 상한(복원 루프 방지).
  · 복원 시도 시 team_bus #앱QA 에 info 한 줄 기록(깨우지 않음).
- --apply 없으면 미리보기(아무것도 쓰지 않는다).
- 마지막 줄은 JSON 한 줄 (hq_check_all.py 묶음 규약).

쓰기: python3 zero_app_autorestore.py            # 미리보기(읽기만)
      python3 zero_app_autorestore.py --apply    # 확인 + 스냅샷 + (깨지면) 복원
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
STATE_DIR = "/home/fred9303/.hermes/state/app_autorestore"
STATE = os.path.join(STATE_DIR, "state.json")
BAK_ROOT = "/home/fred9303/.hermes/backups/dashboard"
SCRIPTS = "/home/fred9303/.hermes/scripts"

# (이름, URL, 라이브 파일명, 최소 합산 바이트(HTML+로컬번들), 필수 DOM 마커)
# STUDY_V2_AUTORESTORE_V1 (261227): 공부방 정본 /study-v2/ 검사(리다이렉트 스텁 study.html 제외). 롤백: STUDY_V2_AUTORESTORE_V1=0
_STUDY_TARGET = ("study", "http://127.0.0.1:8082/study-v2/", "study-v2/index.html", 10000, ("subject-switcher", "SV2.boot"))
if os.getenv("STUDY_V2_AUTORESTORE_V1", "1") == "0":
    _STUDY_TARGET = ("study", "http://127.0.0.1:8082/study-app", "study.html", 12000, ("studySkeleton", "heroDday"))  # 261226-CANON: 상단 ⊞(studyDesignBtn) 제거 정본 반영(롤백 경로)

TARGETS = [
    ("index", "http://127.0.0.1:8082/", "index.html", 200000, ("topbar-jobs-btn", "server-time")),
    _STUDY_TARGET,
    ("shift", "http://127.0.0.1:8082/shift-app", "shift.html", 60000, ("pane-home", "heroCard")),
    ("music", "http://127.0.0.1:8082/music-app", "music.html", 35000, ("searchForm", "qInput")),
    # 261223-CORE-062: 지연로딩 경량화 앱(invest.html + invest-lazy.js 등) 오탐 방지 — 본체+로컬번들 합산 + DOM 마커 기준
    ("invest", "http://127.0.0.1:8082/invest.html", "invest.html", 120000, ("tabs", "invSearchBtn")),
]
MIN_HTML_FLOOR = 5000
COOLDOWN_S = 600
MAX_PER_HOUR = 6
KEEP_RESTORES = 50


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            return d
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"targets": {}, "last_restore_ts": {}, "restores": []}


def _save_state(d):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _sha(b):
    return hashlib.sha256(b).hexdigest()[:16]


def probe(url, timeout=8):
    """(status, bytes) 반환. 연결 실패면 (None, err문자열)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "zero-autorestore"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return r.status, len(body)
    except Exception as e:
        return None, type(e).__name__


def _local_bundle_bytes(html_text):
    """HTML에 연결된 로컬 JS/CSS 번들 파일 크기를 합산한다."""
    seen = set()
    total = 0
    for m in re.finditer(r'(?:src|href|["\'])(/(?:static|shift-app/assets)/[^"\'\s?#<>]+\.(?:js|css))', html_text):
        rel = m.group(1).lstrip("/")
        if rel in seen:
            continue
        seen.add(rel)
        cand = os.path.join(DASH, rel)
        if not os.path.isfile(cand) and rel.startswith("shift-app/assets/"):
            cand = os.path.join(DASH, "static", "shift", rel[len("shift-app/assets/"):])
        try:
            if os.path.isfile(cand):
                total += os.path.getsize(cand)
        except OSError:
            pass
    return total


def probe_app(url, markers=(), timeout=8):
    """(status, html_bytes, total_bytes, marker_ok, missing_marker) 반환."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "zero-autorestore"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            html_text = body.decode("utf-8", errors="ignore")
            low = html_text.lower()
            has_shell = ("<html" in low and "</html>" in low and "<body" in low)
            missing = ""
            if not has_shell:
                missing = "html_shell"
            else:
                for mk in markers:
                    if mk not in html_text:
                        missing = mk
                        break
            bundle_b = _local_bundle_bytes(html_text)
            return r.status, len(body), len(body) + bundle_b, (missing == ""), missing
    except Exception as e:
        return None, type(e).__name__, 0, False, type(e).__name__


def _snap_path(name):
    return os.path.join(STATE_DIR, name + ".html")


def _write_snapshot(name, data):
    os.makedirs(STATE_DIR, exist_ok=True)
    p = _snap_path(name)
    tmp = p + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, p)


# ── 261230 P0 ZERO_AUTORESTORE_CAS_V1: 라이브 덮어쓰기 CAS + 원자 쓰기 ──
#   기존: 현재 sha 대조 0 · tmp->replace(디스크 반영 0) · 동시 쓰기 무방비.
#   이제: 쓰기 직전 기존 파일 sha256 == 기대값(expected_sha)일 때만 교체, 다르면 DRIFT 로 건너뛴다.
#         tmp 에 fsync → os.replace → 폴더 fsync · 권한은 먼저 tmp 에 입혀 교체 순간부터 원래 모드.
#   롤백: ZERO_AUTORESTORE_CAS_V1=0 → 예전 _write_live 그대로(무조건 교체).
class AutorestoreCASDrift(Exception):
    """라이브 파일이 읽은 뒤 다른 쪽에서 바뀌어 자동복원을 건너뛴다(CAS 불일치)."""


def _autorestore_cas_v1():
    return os.getenv("ZERO_AUTORESTORE_CAS_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_live_legacy(path, data):
    """ZERO_AUTORESTORE_CAS_V1=0 롤백용 — 261230 이전 원문 그대로."""
    mode = None
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except FileNotFoundError:
        mode = 0o644
    tmp = path + ".autorestore.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.chmod(tmp, (mode | 0o200) if mode is not None else 0o644)
    os.replace(tmp, path)
    if mode is not None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def _write_live(path, data, expected_sha=None):
    """라이브 파일을 atomic 교체. 기존 권한(444 등)을 그대로 되돌린다.

    261230 P0 ZERO_AUTORESTORE_CAS_V1(기본 1):
      - expected_sha 를 준 경우 현재 라이브 sha256 이 그 값과 같아야만 쓴다. 다르면 AutorestoreCASDrift.
      - expected_sha 가 None 이면 지금 읽은 sha 를 기대값으로 삼는다(단일 호출자 호환).
      - 쓰기(tmp→fsync→chmod→replace→dir fsync)는 STATE_DIR/.write_live.lock flock 안에서 한다.
    """
    if not _autorestore_cas_v1():
        return _write_live_legacy(path, data)
    import fcntl
    os.makedirs(STATE_DIR, exist_ok=True)
    lk = os.path.join(STATE_DIR, ".write_live.lock")
    with open(lk, "a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            try:
                cur_sha = _sha256_file(path)
            except FileNotFoundError:
                cur_sha = ""
            exp = cur_sha if expected_sha is None else str(expected_sha)
            if cur_sha != exp:
                raise AutorestoreCASDrift("drift:%s!=%s" % ((cur_sha or "missing")[:12], (exp or "missing")[:12]))
            try:
                mode = stat.S_IMODE(os.stat(path).st_mode)
            except FileNotFoundError:
                mode = 0o644
            tmp = path + ".autorestore.tmp"
            try:
                with open(tmp, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                os.chmod(tmp, mode)
                os.replace(tmp, path)
                try:
                    dfd = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
                    try:
                        os.fsync(dfd)
                    finally:
                        os.close(dfd)
                except OSError as _silent_e:
                    print("[silent-io] scripts/zero_app_autorestore.py:233 %r" % (_silent_e,), file=sys.stderr)
            except Exception:
                try:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                except OSError:
                    pass
                raise
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _backup_broken(name, path):
    """깨진 라이브를 백업 폴더에 보존. 경로 반환(또는 '')."""
    try:
        if not os.path.exists(path):
            return ""
        d = os.path.join(BAK_ROOT, datetime.now().strftime("%Y-%m-%d"))
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, "%s.bak_autorestore_%s" % (os.path.basename(path), datetime.now().strftime("%Y%m%d_%H%M%S")))
        with open(path, "rb") as f:
            data = f.read()
        with open(dst, "wb") as f:
            f.write(data)
        os.chmod(dst, 0o644)
        return dst
    except Exception:
        return ""


def _detect_modifier(live_path):
    """최근 파일 수정자(git log 또는 파일 소유자)를 best-effort로 찾는다."""
    try:
        r = subprocess.run(
            ["git", "-C", os.path.dirname(live_path), "log", "-n", "1", "--format=%an", "--", os.path.basename(live_path)],
            capture_output=True, text=True, timeout=3,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except Exception:
        pass
    try:
        import pwd
        return pwd.getpwuid(os.stat(live_path).st_uid).pw_name
    except Exception:
        return ""


def _bus_note(msg, wake_exec=False):
    try:
        bus = os.path.join(SCRIPTS, "team_bus.py")
        if os.path.exists(bus):
            subprocess.run([sys.executable, bus, "send", "#앱QA", msg, "--from", "zero_routines",
                            "--kind", "info", "--ticket", "261219-ZT05"],
                           capture_output=True, timeout=15)
            if wake_exec:
                subprocess.run([sys.executable, bus, "send", "#실행", msg, "--from", "zero_routines",
                                "--kind", "wake", "--ticket", "261219-ZT05"],
                               capture_output=True, timeout=15)
    except Exception:
        pass


# ── 261228-566(#5184) STUDY_V2_STUB_RESTORE_GUARD: 복원 스냅샷 검증 + 스텁 덮어쓰기 진단 ──
# 롤백(1초): AUTORESTORE_VERIFY_SNAP_V1=0 → 예전처럼 크기(<MIN_HTML_FLOOR)·'<' 첫 글자만 본다.
def _verify_snap_v1_on():
    return os.getenv("AUTORESTORE_VERIFY_SNAP_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _snap_bad_reason(data: bytes, markers=(), minb: int = 0) -> str:
    """복원하려는 스냅샷이 대상 화면의 최소 크기·필수 표지를 못 갖추면 사유 문자열, 정상이면 ''."""
    need = max(int(minb or 0), MIN_HTML_FLOOR)
    if len(data) < need:
        return "snap_small_%dB<%dB" % (len(data), need)
    txt = data.decode("utf-8", errors="ignore")
    low = txt.lower()
    if not ("<html" in low and "</html>" in low and "<body" in low):
        return "snap_shell_missing"
    for mk in (markers or ()):
        if mk not in txt:
            return "snap_marker_missing:%s" % mk
    return ""


def _stub_identity(name: str, live_path: str, data: bytes) -> bool:
    """라이브가 같은 폴더의 리다이렉트 스텁(study.html)과 바이트까지 같으면 True — 덮어쓰기 사고 표식."""
    try:
        if name != "study":
            return False
        stub = os.path.join(DASH, "study.html")
        if not (os.path.exists(stub) and os.path.exists(live_path)):
            return False
        if os.path.abspath(stub) == os.path.abspath(live_path):
            return False
        with open(stub, "rb") as f:
            sdata = f.read()
        return len(sdata) < MIN_HTML_FLOOR and sdata == data
    except OSError:
        return False


def run(apply=False):
    st = _load_state()
    st.setdefault("targets", {})
    st.setdefault("last_restore_ts", {})
    st.setdefault("restores", [])
    now = time.time()
    res = {"ok": True, "checked": 0, "bad": [], "restored": [], "failed": [], "snapshot_updated": 0,
           "apply": bool(apply), "at": _now_iso()}

    # 1시간 내 복원 횟수(쿨다운 상한)
    hour_ago = now - 3600
    recent = [r for r in st.get("restores", []) if float(r.get("epoch") or 0) >= hour_ago]

    for name, url, fn, minb, markers in TARGETS:
        res["checked"] += 1
        status, nb, total_b, marker_ok, missing_mk = probe_app(url, markers=markers)
        good = (status == 200 and isinstance(nb, int) and nb >= MIN_HTML_FLOOR and total_b >= minb and marker_ok)
        live = os.path.join(DASH, fn)
        tinfo = st["targets"].get(name, {})

        if good:
            # 정상 → 라이브 파일 스냅샷 갱신(바뀐 경우에만)
            try:
                with open(live, "rb") as f:
                    data = f.read()
                sha = _sha(data)
                if len(data) >= MIN_HTML_FLOOR and (tinfo.get("snap_sha") != sha or not os.path.exists(_snap_path(name))):
                    if apply:
                        _write_snapshot(name, data)
                        res["snapshot_updated"] += 1
                    tinfo.update({"snap_sha": sha, "snap_bytes": len(data), "snap_at": _now_iso()})
            except FileNotFoundError as _silent_e:
                print("[silent-io] scripts/zero_app_autorestore.py:366 %r" % (_silent_e,), file=sys.stderr)
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            tinfo.update({"ok": True, "status": status, "bytes": nb, "total_bytes": total_b, "at": _now_iso()})
            st["targets"][name] = tinfo
            continue

        # 깨짐
        if status != 200:
            reason = "HTTP %s" % status
        elif not marker_ok:
            reason = "marker_missing:%s" % missing_mk
        elif isinstance(nb, int) and nb < MIN_HTML_FLOOR:
            reason = "html_%dB<%dB" % (nb, MIN_HTML_FLOOR)
        else:
            reason = "total_%dB<%dB" % (total_b, minb)
        if _verify_snap_v1_on() and os.path.exists(live):
            try:
                with open(live, "rb") as _lf:
                    if _stub_identity(name, live, _lf.read()):
                        reason = "stub_overwrite(study.html->%s)" % fn
            except OSError as _silent_e:
                print("[silent-io] scripts/zero_app_autorestore.py:388 %r" % (_silent_e,), file=sys.stderr)
        res["bad"].append("%s:%s" % (name, reason))
        tinfo.update({"ok": False, "status": status, "bytes": nb, "total_bytes": total_b, "bad_reason": reason, "at": _now_iso()})
        st["targets"][name] = tinfo
        if not apply:
            continue

        # 쿨다운·상한 확인
        last = float(st["last_restore_ts"].get(name) or 0)
        if now - last < COOLDOWN_S:
            res["failed"].append("%s:cooldown" % name)
            tinfo["last_error"] = "cooldown"
            continue
        if len(recent) >= MAX_PER_HOUR:
            res["failed"].append("%s:hour_cap" % name)
            tinfo["last_error"] = "hour_cap"
            continue

        sp = _snap_path(name)
        try:
            with open(sp, "rb") as f:
                snap = f.read()
        except Exception:
            res["failed"].append("%s:no_snapshot" % name)
            tinfo["last_error"] = "no_snapshot"
            continue
        if len(snap) < MIN_HTML_FLOOR or not (snap.lstrip()[:1] == b"<"):
            res["failed"].append("%s:snapshot_bad" % name)
            tinfo["last_error"] = "snapshot_bad"
            continue
        if _verify_snap_v1_on():
            _why = _snap_bad_reason(snap, markers, minb)
            if _why:
                res["failed"].append("%s:%s" % (name, _why))
                tinfo["last_error"] = _why
                continue

        modifier = _detect_modifier(live)
        # 261230 P0 ZERO_AUTORESTORE_CAS_V1: 지금 읽은 라이브 sha 를 기대값으로 넘긴다.
        pre_sha = None
        if _autorestore_cas_v1():
            try:
                pre_sha = _sha256_file(live)
            except FileNotFoundError:
                pre_sha = ""
            except OSError as _cas_exc:
                res["failed"].append("%s:cas_%s" % (name, type(_cas_exc).__name__))
                tinfo["last_error"] = "cas_" + type(_cas_exc).__name__
                continue
        bak = _backup_broken(name, live)
        try:
            _write_live(live, snap, expected_sha=pre_sha)
        except AutorestoreCASDrift:
            # 읽은 뒤 다른 쪽이 라이브를 바꿈 → 덮어쓰지 않고 건너뛴다(다음 15분 주기에 재판정).
            res["failed"].append("%s:cas_drift" % name)
            tinfo["last_error"] = "cas_drift"
            continue
        except Exception as e:
            res["failed"].append("%s:write_%s" % (name, type(e).__name__))
            tinfo["last_error"] = "write_" + type(e).__name__
            continue

        st["last_restore_ts"][name] = now
        rec = {"epoch": int(now), "ts": _now_iso(), "name": name, "reason": reason,
               "backup": bak, "snap_bytes": len(snap), "modifier": modifier,
               "cas": ("v1" if _autorestore_cas_v1() else "off")}
        # 복원 후 재확인
        status2, nb2, total_b2, marker_ok2, _ = probe_app(url, markers=markers)
        if status2 == 200 and isinstance(nb2, int) and nb2 >= MIN_HTML_FLOOR and total_b2 >= minb and marker_ok2:
            rec["result"] = "restored"
            res["restored"].append(name)
            if name in [x.split(":")[0] for x in res["bad"]]:
                res["bad"] = [x for x in res["bad"] if not x.startswith(name + ":")]
            tinfo.update({"ok": True, "status": status2, "bytes": nb2, "total_bytes": total_b2, "restored_at": _now_iso()})
        else:
            rec["result"] = "restore_failed"
            res["failed"].append("%s:still_bad" % name)
            tinfo["last_error"] = "still_bad"
        st["restores"].append(rec)
        recent.append(rec)
        st["restores"] = st["restores"][-KEEP_RESTORES:]
        st["targets"][name] = tinfo
        mod_txt = (" · 수정자:%s" % modifier) if modifier else ""
        _bus_note("[0토큰 자동복원] %s 깨짐(%s)%s → 스냅샷 %dB 복원 %s · 깨진 파일 백업 %s"
                  % (name, reason, mod_txt, len(snap), "성공" if rec["result"] == "restored" else "실패", bak or "-"),
                  wake_exec=True)

    st["updated"] = _now_iso()
    if apply:
        _save_state(st)
    res["ok"] = not res["bad"] and not res["failed"]
    return res


def main():
    apply = "--apply" in sys.argv
    try:
        res = run(apply=apply)
    except Exception as e:
        res = {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120]), "at": _now_iso()}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
