"""study_audio.quality — 음질 변환·음량 정규화

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
import hashlib
import json
import os
import re
import subprocess
import threading
def quality_key(q):
    q = (q or "").strip().lower()
    return q if q in QUALITY_KEYS else "high"


def quality_norm(norm):
    return str(norm or "").strip().lower() in ("1", "true", "on", "yes")


def _quality_fingerprint(fp):
    try:
        st = fp.stat()
    except OSError:
        return None
    return "%s|%d|%d" % (str(fp), st.st_size, int(st.st_mtime))


def _quality_cache_path(fp, q, norm):
    raw = _quality_fingerprint(fp)
    if raw is None:
        return None
    key = hashlib.md5(("%s|%s|%d" % (raw, q, 1 if norm else 0)).encode("utf-8")).hexdigest()[:20]
    return QUALITY_CACHE_DIR / ("%s_%s%s.m4a" % (key, q, "_norm" if norm else ""))


def _quality_prune():
    try:
        files = [(p.stat().st_mtime, p.stat().st_size, p) for p in QUALITY_CACHE_DIR.glob("*.m4a")]
    except OSError:
        return
    total = sum(s for _, s, _ in files)
    if total <= QUALITY_CACHE_MAX_BYTES:
        return
    for _, s, p in sorted(files):
        try:
            p.unlink()
        except OSError:
            pass
        total -= s
        if total <= QUALITY_CACHE_MAX_BYTES * 0.85:
            break


def _loud_load():
    if QUALITY_LOUD_CACHE["data"] is None:
        try:
            d = json.loads(QUALITY_LOUD_FILE.read_text(encoding="utf-8"))
            QUALITY_LOUD_CACHE["data"] = d if isinstance(d, dict) else {}
        except Exception:
            QUALITY_LOUD_CACHE["data"] = {}
    return QUALITY_LOUD_CACHE["data"]


def _loud_save():
    try:
        QUALITY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = QUALITY_LOUD_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(QUALITY_LOUD_CACHE["data"], ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, QUALITY_LOUD_FILE)
    except OSError:
        pass


def quality_loudness(fp):
    """곡의 평균 음량(LUFS)과 가장 큰 소리(True Peak)를 재서 기억해요."""
    raw = _quality_fingerprint(fp)
    if raw is None:
        return None
    with QUALITY_LOUD_LOCK:
        rec = _loud_load().get(raw)
        if isinstance(rec, dict) and rec.get("i") is not None:
            return rec
    try:
        out = subprocess.run([FFMPEG_BIN, "-hide_banner", "-nostats", "-i", str(fp), "-vn",
                              "-af", "ebur128=peak=true", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=180)
        tail = (out.stderr or "")[-4000:]
        mi = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", tail)
        mp = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", tail)
        if not mi:
            return None
        rec = {"i": float(mi[-1]), "tp": float(mp[-1]) if mp else None}
    except Exception:
        return None
    with QUALITY_LOUD_LOCK:
        _loud_load()[raw] = rec
        _loud_save()
    return rec


def _quality_build_job(fp, q, norm, target, ev):
    """백그라운드에서 고른 음질 파일을 만들어요. 끝나면 ev 를 세워 대기하던 요청을 깨워요."""
    try:
        kbps = QUALITY_KEYS[q]["kbps"] or QUALITY_NORM_KBPS["high"]
        try:
            QUALITY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        tmp = target.with_name(target.stem + ".part.m4a")
        cmd = [FFMPEG_BIN, "-v", "error", "-y", "-i", str(fp), "-vn",
               "-c:a", "aac", "-b:a", "%dk" % kbps, "-movflags", "+faststart", "-f", "mp4"]
        if norm:
            rec = quality_loudness(fp)
            if rec and rec.get("i") is not None:
                gain = QUALITY_TARGET_I - float(rec["i"])
                gain = max(-24.0, min(12.0, gain))
                cmd += ["-af", "volume=%.2fdB,alimiter=limit=%.2f:level=0:attack=5:release=50"
                        % (gain, QUALITY_LIMIT)]
        cmd.append(str(tmp))
        try:
            subprocess.run(cmd, check=True, timeout=300,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if tmp.stat().st_size > 0:
                os.replace(tmp, target)
                _quality_prune()
        except Exception:
            try:
                tmp.unlink()
            except OSError:
                pass
    finally:
        ev.set()
        with QUALITY_LOCK:
            QUALITY_LOCKS.pop(str(target), None)


def quality_transcode(fp, q, norm, wait=4.0):
    """고른 음질 파일을 돌려줘요.

    - 이미 만들어 뒀으면 바로 그 파일.
    - 없으면 만들어요. wait 초까지만 기다리고, 그 안에 안 끝나면 None(=원본으로 재생).
      만드는 일은 뒤에서 계속되니 다음 재생부터는 바로 나와요.
    - wait=None 이면 다 될 때까지, wait=0 이면 만들기만 걸어 두고 바로 돌아와요(미리 만들기).
    """
    q = quality_key(q)
    if q == "high" and not norm:
        return None
    target = _quality_cache_path(fp, q, norm)
    if target is None:
        return None
    if target.is_file() and target.stat().st_size > 0:
        try:
            os.utime(target, None)  # 최근에 쓴 파일로 표시(오래된 것부터 지움)
        except OSError:
            pass
        return target
    with QUALITY_LOCK:
        ev = QUALITY_LOCKS.get(str(target))
        if ev is None:
            ev = threading.Event()
            QUALITY_LOCKS[str(target)] = ev
            threading.Thread(target=_quality_build_job,
                             args=(fp, q, norm, target, ev), daemon=True).start()
    if wait == 0:
        return None
    ev.wait(300 if wait is None else max(0.0, float(wait)))
    if target.is_file() and target.stat().st_size > 0:
        return target
    return None


def quality_stats():
    n, total = 0, 0
    try:
        for p in QUALITY_CACHE_DIR.glob("*.m4a"):
            try:
                n += 1
                total += p.stat().st_size
            except OSError:
                pass
    except OSError:
        pass
    return {"files": n, "bytes": total, "max_bytes": QUALITY_CACHE_MAX_BYTES}
