#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""change_guard.py — 바뀐 것이 없으면 작업을 건너뛴다 (261217-49).

systemd ExecCondition 으로 쓴다.
  rc 0 → 바뀐 것이 있다 / 판단 불가 → 작업 실행
  rc 1 → 바뀐 것이 없다 → 이번 회차 건너뜀 (systemd 는 'skipped', 실패 아님)
오류가 나면 반드시 0(fail-open). 조용히 멈추는 것이 가장 나쁜 실패다.

모드
  tree    : roots 아래 (상대경로, mtime_ns, size) 다이제스트 비교
  anyfile : roots 아래에 (제외 경로 말고) 파일이 하나라도 있으면 실행
  pg      : SQL 결과가 0 보다 크면 실행
안전장치
  --max-skip-min N : 마지막 실제 실행 후 N분 지났으면 무조건 실행 (기본 180)
  --reset          : 상태를 지운다(다음 실행은 반드시 돈다)
"""
import argparse, hashlib, json, os, subprocess, sys, time, urllib.request
from pathlib import Path

HOME = Path("/home/fred9303")
STATE_DIR = HOME / ".hermes" / "state" / "change_guard"
LOG = HOME / ".hermes" / "logs" / "change_guard.log"
DBENV = HOME / ".hermes" / "runtime" / "config" / "db5434.env"
DEFAULT_SKIP = set(["99_구판", "__pycache__", ".git"])


def log(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg))
    except Exception:
        pass


def state_path(job):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    return STATE_DIR / (job + ".json")


def load_state(job):
    try:
        return json.loads(state_path(job).read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(job, st):
    try:
        state_path(job).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def tree_hash(roots, exts, exclude):
    h = hashlib.sha256()
    n = 0
    for root in roots:
        rp = Path(root)
        if not rp.exists():
            h.update(b"MISSING:" + root.encode())
            continue
        for dirpath, dirnames, filenames in os.walk(rp):
            dirnames[:] = sorted(d for d in dirnames if d not in DEFAULT_SKIP)
            for fn in sorted(filenames):
                if exts and os.path.splitext(fn)[1].lower() not in exts:
                    continue
                full = os.path.join(dirpath, fn)
                if any(full.startswith(x) for x in exclude):
                    continue
                try:
                    st = os.stat(full, follow_symlinks=False)
                except OSError:
                    continue
                h.update(full.encode("utf-8", "surrogateescape"))
                h.update(b"%d:%d\n" % (st.st_mtime_ns, st.st_size))
                n += 1
    h.update(b"n=%d" % n)
    return h.hexdigest(), n


def any_file(roots, exclude):
    for root in roots:
        rp = Path(root)
        if not rp.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(rp):
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                if any(full.startswith(x) for x in exclude):
                    continue
                return True
    return False


def http_hash(url, key="", timeout=8):
    """URL 응답(JSON)에서 key 경로만 뽑아 해시. 값이 같으면 입력이 안 바뀐 것."""
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    raw = urllib.request.urlopen(req, timeout=timeout).read()
    try:
        obj = json.loads(raw.decode("utf-8", "replace"))
        for part in [x for x in key.split(".") if x]:
            if isinstance(obj, dict):
                obj = obj.get(part)
            elif isinstance(obj, list):
                obj = obj[int(part)]
            else:
                obj = None
                break
        raw = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    except Exception:
        pass
    return hashlib.sha256(raw).hexdigest()


def glob_hash(patterns, max_files=5000):
    """명시한 glob 만 본다 (재귀 안 함). meili_sync 처럼 비재귀 glob 으로 읽는 작업용."""
    import glob as _g
    h = hashlib.sha256()
    n = 0
    for pat in patterns:
        for full in sorted(_g.glob(pat))[:max_files]:
            try:
                st = os.stat(full, follow_symlinks=False)
            except OSError:
                continue
            h.update(full.encode("utf-8", "surrogateescape"))
            h.update(b"%d:%d\n" % (st.st_mtime_ns, st.st_size))
            n += 1
    h.update(b"n=%d" % n)
    return h.hexdigest(), n


def read_env(path):
    env = {}
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return env


def pg_scalar(sql, timeout=20):
    e = read_env(DBENV)
    if not e.get("DB_HOST"):
        return None
    env = dict(os.environ)
    env["PGPASSWORD"] = e.get("DB_PASSWORD", "")
    env["PGCONNECT_TIMEOUT"] = "8"
    cmd = ["psql", "-h", e.get("DB_HOST", ""), "-p", e.get("DB_PORT", "5432"),
           "-U", e.get("DB_USER", ""), "-d", e.get("DB_NAME", ""), "-tAc", sql]
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or "").strip()[:300])
    return (p.stdout or "").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--mode", default="tree", choices=["tree", "anyfile", "pg", "http", "glob"])
    ap.add_argument("--roots", nargs="*", default=[])
    ap.add_argument("--ext", default="")
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--sql", default="")
    ap.add_argument("--url", default="")
    ap.add_argument("--key", default="")
    ap.add_argument("--glob", nargs="*", default=[])
    ap.add_argument("--max-skip-min", type=int, default=180)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()

    if a.reset:
        try:
            state_path(a.job).unlink()
        except Exception:
            pass
        print("RESET")
        return 0

    now = time.time()
    st = load_state(a.job)

    # 안전장치: 너무 오래 건너뛰었으면 무조건 실행
    last_run = st.get("last_run") or 0
    if a.max_skip_min > 0 and last_run and (now - last_run) / 60.0 >= a.max_skip_min:
        st["last_run"] = now
        st["forced"] = st.get("forced", 0) + 1
        save_state(a.job, st)
        log("%s FORCED (%.0f분 경과)" % (a.job, (now - last_run) / 60.0))
        print("FORCED")
        return 0

    try:
        if a.mode == "tree":
            exts = set(x.strip().lower() for x in a.ext.split(",") if x.strip())
            cur, n = tree_hash(a.roots, exts, a.exclude)
            old = st.get("hash")
            if old is None:
                st.update({"hash": cur, "last_run": now, "init": True})
                save_state(a.job, st)
                log("%s INIT hash=%s n=%d → 실행" % (a.job, cur[:12], n))
                print("INIT")
                return 0
            if cur == old:
                st["skips"] = st.get("skips", 0) + 1
                save_state(a.job, st)
                log("%s SKIP (변경 없음, n=%d)" % (a.job, n))
                print("SKIP")
                return 1
            st.update({"hash": cur, "last_run": now})
            save_state(a.job, st)
            log("%s RUN (변경 감지 n=%d)" % (a.job, n))
            print("CHANGED")
            return 0

        if a.mode == "anyfile":
            if any_file(a.roots, a.exclude):
                st["last_run"] = now
                save_state(a.job, st)
                print("HAS_FILE")
                return 0
            log("%s SKIP (파일 없음)" % a.job)
            print("SKIP")
            return 1

        if a.mode == "pg":
            v = pg_scalar(a.sql)
            try:
                num = int((v or "0").splitlines()[0])
            except Exception:
                num = 1  # 해석 불가 → 실행
            if num > 0:
                st["last_run"] = now
                save_state(a.job, st)
                log("%s RUN (sql=%s)" % (a.job, num))
                print("HAS_WORK=%d" % num)
                return 0
            log("%s SKIP (sql=0)" % a.job)
            print("SKIP")
            return 1

        if a.mode == "http":
            cur = http_hash(a.url, a.key)
            old = st.get("hash")
            if old is None:
                st.update({"hash": cur, "last_run": now, "init": True})
                save_state(a.job, st)
                log("%s INIT http" % a.job)
                print("INIT")
                return 0
            if cur == old:
                st["skips"] = st.get("skips", 0) + 1
                save_state(a.job, st)
                log("%s SKIP (http 동일)" % a.job)
                print("SKIP")
                return 1
            st.update({"hash": cur, "last_run": now})
            save_state(a.job, st)
            log("%s RUN (http 변경)" % a.job)
            print("CHANGED")
            return 0

        if a.mode == "glob":
            cur, n = glob_hash(a.glob)
            old = st.get("hash")
            if old is None:
                st.update({"hash": cur, "last_run": now, "init": True})
                save_state(a.job, st)
                log("%s INIT glob n=%d" % (a.job, n))
                print("INIT")
                return 0
            if cur == old:
                st["skips"] = st.get("skips", 0) + 1
                save_state(a.job, st)
                log("%s SKIP (glob 동일, n=%d)" % (a.job, n))
                print("SKIP")
                return 1
            st.update({"hash": cur, "last_run": now})
            save_state(a.job, st)
            log("%s RUN (glob 변경 n=%d)" % (a.job, n))
            print("CHANGED")
            return 0

    except Exception as ex:
        # fail-open: 판단이 안 되면 작업을 그대로 돌린다
        log("%s ERROR %s: %s → 실행" % (a.job, type(ex).__name__, str(ex)[:200]))
        print("ERROR_RUN")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
