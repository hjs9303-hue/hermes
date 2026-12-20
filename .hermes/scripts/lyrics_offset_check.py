#!/usr/bin/env python3
"""라이브·방송 영상 곡의 가사 밀림(lyrics_offset_sec)을 오디오로 다시 재서 확인한다.

왜 필요한가
  유튜브 라이브·방송 영상은 원곡과 길이가 달라, 원곡 기준 가사 시간을 그대로 쓰면
  가사가 어긋난다. 영상 곡에 저장된 밀림 값이 실제 오디오에서 잰 값과 같은지
  사람이 매번 손으로 맞춰 보지 않아도 되도록, 두 오디오를 크로마로 비교해
  구간마다 밀림을 재고 저장값·가사 API 응답과 대조한다.

쓰는 법
  python3 lyrics_offset_check.py --video J9DlrnNlgfE --ref n7ePZLn9_lQ
  python3 lyrics_offset_check.py --video J9DlrnNlgfE --ref n7ePZLn9_lQ --json
  python3 lyrics_offset_check.py --video J9DlrnNlgfE --ref n7ePZLn9_lQ --windows 10 --tolerance 0.5

  --video   검사할 영상 곡 id (music_metadata.json 의 키)
  --ref     비교 기준이 되는 원곡 id (길이가 다른 쪽이 영상이어야 한다)
  --api     가사 API 주소 (기본 http://127.0.0.1:8082)
  --audio   오디오 폴더 (기본 .../dashboard/data/study_yt)
  --meta    music_metadata.json 경로 (기본 /mnt/nas_10tb/music/music_metadata.json)
  --windows 창 개수 (기본 8)
  --tolerance 초 (기본 0.5)

종료 코드  0 = 저장값과 실측이 맞음, 1 = 어긋남(가사가 틀어질 수 있음), 2 = 검사 불가
"""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

import numpy as np

SR = 11025
N_FFT = 2048          # 185ms
HOP = 512             # 46ms
FMIN, FMAX = 80.0, 4000.0
WINDOW_SEC = 12.0


def decode_mono(path):
    """m4a/wav → 11kHz 모노 float32. ffmpeg 로 풀어 numpy 로 읽는다."""
    with tempfile.NamedTemporaryFile(suffix=".raw", delete=False) as tmp:
        raw = tmp.name
    try:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", path, "-ac", "1", "-ar", str(SR),
             "-f", "s16le", raw],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        data = np.fromfile(raw, dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        if os.path.exists(raw):
            os.unlink(raw)
    return data


def chroma(y):
    """프레임별 12차원 크로마(음높이 성분). 각 프레임을 L2 정규화한다."""
    if len(y) < N_FFT:
        return np.zeros((0, 12), dtype=np.float32)
    n_frames = 1 + (len(y) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n_frames)[:, None]
    frames = y[idx] * np.hanning(N_FFT)[None, :]
    spec = np.abs(np.fft.rfft(frames, axis=1))
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / SR)
    band = (freqs >= FMIN) & (freqs <= FMAX)
    f = freqs[band]
    # 12음계: A4=440Hz 기준 반음 거리 → 피치 클래스
    semi = np.round(12 * np.log2(f / 440.0)).astype(int)
    pc = np.mod(semi, 12)
    out = np.zeros((n_frames, 12), dtype=np.float32)
    for k in range(12):
        cols = np.where(pc == k)[0]
        if len(cols):
            out[:, k] = spec[:, band][:, cols].sum(axis=1)
    # 저에너지(무음) 프레임은 버리기 위해 정규화만 하고 0으로 둔다
    norm = np.linalg.norm(out, axis=1, keepdims=True)
    out = np.divide(out, np.maximum(norm, 1e-9))
    out[norm.ravel() < 1e-6] = 0.0
    return out


def lag_score(ref_c, vid_c, t0_frame, lag_frames, win_frames):
    """ref 의 t0 구간과 vid 의 t0+lag 구간 크로마를 프레임별로 곱해 평균낸다."""
    a = ref_c[t0_frame:t0_frame + win_frames]
    s = t0_frame + lag_frames
    if s < 0 or s + win_frames > len(vid_c):
        return -1.0
    b = vid_c[s:s + win_frames]
    n = min(len(a), len(b))
    if n <= 0:
        return -1.0
    a, b = a[:n], b[:n]
    # 둘 다 0인 프레임(무음)은 빼고 센다
    alive = (np.linalg.norm(a, axis=1) > 0) & (np.linalg.norm(b, axis=1) > 0)
    if alive.sum() < 10:
        return -1.0
    return float((a[alive] * b[alive]).sum(axis=1).mean())


def measure(ref_c, vid_c, windows):
    win_frames = int(WINDOW_SEC * SR / HOP)
    step = SR / HOP
    max_lag = int(90 * step)
    out = []
    for t0 in windows:
        t0_frame = int(t0 * step)
        best_lag, best = None, -1.0
        # 0.25초 간격으로 훑고, 그 주변을 프레임 단위로 다듬는다
        coarse = int(0.25 * step)
        for lag in range(0, max_lag + 1, coarse):
            sc = lag_score(ref_c, vid_c, t0_frame, lag, win_frames)
            if sc > best:
                best, best_lag = sc, lag
        for lag in range(max(0, best_lag - coarse), min(max_lag, best_lag + coarse) + 1):
            sc = lag_score(ref_c, vid_c, t0_frame, lag, win_frames)
            if sc > best:
                best, best_lag = sc, lag
        out.append({"t0": round(t0, 2),
                    "lag": round(best_lag / step, 2),
                    "score": round(best, 3)})
    return out


def api_check(api, artist, title, duration):
    q = urllib.parse.urlencode({"artist": artist, "title": title, "duration": duration})
    url = api.rstrip("/") + "/api/study/audio/lyrics?" + q
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            d = json.loads(r.read().decode())
    except Exception as exc:
        return {"ok": False, "error": f"가사 API 호출 실패: {exc}"}
    # 261220-424: 사전이 아닌 응답·목록이 아닌 가사는 깨진 응답으로 판정한다
    if not isinstance(d, dict):
        return {"ok": False, "error": "가사 API 응답 모양이 깨졌어요", "issues": ["응답 모양 깨짐"], "n": 0, "first": None, "last": None, "shift": None, "source": None}
    syn = d.get("synced") if isinstance(d.get("synced"), list) else []
    issue = []
    if not d.get("ok"):
        issue.append("가사 없음")
    if not syn:
        issue.append("시간 붙은 가사 0줄")
    else:
        times = []
        for x in syn:
            if isinstance(x, (list, tuple)) and x:
                try:
                    v = float(x[0])
                except (TypeError, ValueError):
                    continue
                if math.isfinite(v):
                    times.append(v)
        if len(times) < len(syn):
            issue.append("깨진 가사 시간 있음")
        if any(times[i] > times[i + 1] + 0.01 for i in range(len(times) - 1)):
            issue.append("가사 시간이 뒤로 가지 않음")
        # 261220-909: 깨진 영상 길이는 traceback 대신 깨진 응답으로 판정
        try:
            _dur = float(duration) if duration else None
            if _dur is not None and not math.isfinite(_dur):
                raise ValueError
        except (TypeError, ValueError):
            _dur = None
            issue.append("영상 길이가 깨짐")
        if _dur and times and times[-1] > _dur + 1.0:
            issue.append("마지막 가사가 영상 길이를 넘음")
        if times and times[0] < 0:
            issue.append("첫 가사 시간이 음수")
    return {"ok": not issue, "issues": issue,
            "n": len(syn),
            "first": round(times[0], 2) if syn and 'times' in locals() and times else None,
            "last": round(times[-1], 2) if syn and 'times' in locals() and times else None,
            "shift": d.get("shift"), "source": d.get("source")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--audio", default="/home/fred9303/.hermes/services/runtime/dashboard/data/study_yt")
    ap.add_argument("--meta", default="/mnt/nas_10tb/music/music_metadata.json")
    ap.add_argument("--api", default="http://127.0.0.1:8082")
    ap.add_argument("--windows", type=int, default=8)
    ap.add_argument("--tolerance", type=float, default=0.5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    # 261220-424: 창 0개·음수나 무한한 허용오차는 검사 불가(rc2)로 또렷이 막는다
    if args.windows < 1 or not math.isfinite(args.tolerance) or args.tolerance < 0:
        print("[검사 불가] --windows는 1 이상, --tolerance는 0 이상 숫자여야 합니다")
        return 2
    try:
        with open(args.meta, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"[검사 불가] 곡 자료를 읽지 못했습니다: {exc}")
        return 2
    songs = d.get("songs") if isinstance(d, dict) and "songs" in d else d
    # 261220-909: 곡목록이 목록·사전이 아니면 검사 불가로 막는다
    if not isinstance(songs, (list, dict)):
        print("[검사 불가] 곡 자료 모양이 깨졌습니다")
        return 2
    def get(sid):
        if isinstance(songs, dict):
            v = songs.get(sid)
            return v if isinstance(v, dict) else {}
        for s in songs:
            if isinstance(s, dict) and s.get("id") == sid:
                return s
        return {}

    vid, ref = get(args.video), get(args.ref)
    if not vid or not ref:
        print(f"[검사 불가] metadata 에서 곡을 찾지 못했습니다: video={bool(vid)} ref={bool(ref)}")
        return 2
    toff = vid.get("lyrics_offset_sec")
    vdur = vid.get("duration_sec") or vid.get("duration")
    rdur = ref.get("duration_sec") or ref.get("duration")

    vpath = os.path.join(args.audio, args.video + ".m4a")
    rpath = os.path.join(args.audio, args.ref + ".m4a")
    for p in (vpath, rpath):
        if not os.path.exists(p):
            print(f"[검사 불가] 오디오 파일이 없습니다: {p}")
            return 2

    try:
        vid_y, ref_y = decode_mono(vpath), decode_mono(rpath)
    except Exception as exc:
        # 261220-909: 오디오를 풀지 못하면 traceback 대신 검사 불가
        print(f"[검사 불가] 오디오를 읽지 못했습니다: {exc}")
        return 2
    vid_c, ret_c = chroma(vid_y), chroma(ref_y)
    ref_sec = len(ref_y) / SR
    # 비교 구간: 기준 곡의 앞뒤를 조금 남기고 고르게 뽑는다
    margin = 6.0
    usable = max(0.0, ref_sec - 2 * margin - WINDOW_SEC)
    if usable <= 0:
        print(f"[검사 불가] 기준 곡이 너무 짧습니다: {ref_sec:.1f}초")
        return 2
    windows = [margin + usable * (i / max(1, args.windows - 1)) for i in range(args.windows)] \
        if args.windows > 1 else [margin + usable / 2]
    res = measure(ret_c, vid_c, windows)

    lags = [x["lag"] for x in res]
    spread = max(lags) - min(lags)
    mean = sum(lags) / len(lags)
    api = api_check(args.api, vid.get("artist") or "", vid.get("title") or "", vdur or "")

    problems = []
    if spread > args.tolerance:
        problems.append(f"구간별 밀림이 최대 {spread:.2f}초 차이로 흔들림")
    if toff is None:
        problems.append(f"영상 곡에 저장된 밀림 값이 없음(실측 {mean:.2f}초)")
    else:
        try:
            toff_num = float(toff)
            if not math.isfinite(toff_num):
                raise ValueError
        except (TypeError, ValueError):
            problems.append(f"저장된 밀림 값이 깨짐: {toff!r}")
        else:
            if abs(toff_num - mean) > args.tolerance:
                problems.append(f"저장된 밀림 {toff_num:.2f}초 vs 실측 {mean:.2f}초")
    if api.get("ok") is False:
        problems.append("가사 API: " + ", ".join(api.get("issues") or [api.get("error", "실패")]))

    report = {
        "video_id": args.video, "ref_id": args.ref,
        "title": vid.get("title"), "video_dur": vdur, "ref_dur": rdur,
        "stored_offset": toff, "measured_mean": round(mean, 2),
        "measured_spread": round(spread, 2), "windows": res, "api": api,
        "verdict": "ok" if not problems else "mismatch", "problems": problems,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"곡: {report['title']} ({vdur}초) / 기준 {ref.get('title')} ({rdur}초)")
        print(f"저장된 밀림: {toff}  실측 평균: {mean:.2f}초  구간 흔들림: {spread:.2f}초")
        for w in res:
            print(f"  {w['t0']:6.1f}초 구간 → 밀림 {w['lag']:.2f}초 (점수 {w['score']})")
        print(f"가사 API: {api.get('n')}줄, 첫 {api.get('first')}초, 끝 {api.get('last')}초, "
              f"shift {api.get('shift')}, source {api.get('source')}")
        print("판정: " + ("맞음 — 저장값과 실측이 같고 가사 시간이 온전함" if not problems
                         else "어긋남 — " + " / ".join(problems)))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
