#!/usr/bin/env python3
"""공부방 추천 음악 주간 갱신 — 유튜브에서 공부 BGM 과 인기곡 모음을 받아 NAS 폴더에 채운다.

- 카테고리 1: 공부 집중 BGM (빗소리 ASMR · 클래식 피아노 · 로파이 · 장작불)
- 카테고리 2: 최신 인기곡 TOP (멜론 TOP100 / 최신 인기가요 모음 영상의 오디오)

yt-dlp 로 검색하고, googlevideo 는 Range(4MB) 청크로 받아야 빠르다(전체 요청은 30KB/s로 조인다).
받은 파일은 20분으로 잘라 .m4a 로 저장하고, 지난주 파일은 지운다.

systemd: study-music-weekly.timer (매주 월 05:10)
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

NAS = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/공부방_음악")
BGM_DIR = NAS / "추천_BGM"
CHART_DIR = NAS / "인기곡"
LOG = Path("/home/fred9303/.hermes/logs/study_music_refresh.log")
YTDLP = "/home/fred9303/.hermes/hermes-agent/.venv/bin/yt-dlp"
NODE = "/home/fred9303/.local/bin/node"
BASE = [YTDLP, "--no-warnings", "--no-playlist", "--js-runtimes", "node:" + NODE,
        "--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"]

CAP_SEC = 900  # 15분

BGM_JOBS = [
    ("bgm_rain", "빗소리 ASMR 잠 잘오는 비 소리 1시간", ["빗소리", "비", "rain"]),
    ("bgm_piano", "클래식 피아노 드뷔시 달빛 쇼팽 녹턴 1시간", ["피아노", "piano", "클래식", "달빛", "녹턴"]),
    ("bgm_lofi", "lofi study music 1 hour", ["lofi", "lo-fi", "study"]),
    ("bgm_fire", "장작불 모닥불 소리 ASMR 1시간", ["장작", "모닥불", "campfire", "fire"]),
]
CHART_JOBS = [
    ("chart_01", "멜론 TOP100 최신 인기가요 모음 2026", ["멜론", "top100", "인기가요", "가요", "차트"]),
    ("chart_02", "최신 인기 가요 모음 듣기 2026", ["인기가요", "가요", "최신", "모음"]),
]


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))


def run(args, timeout=180):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def search(q, keywords, min_dur=600, max_dur=14400):
    out = run(BASE + ["--flat-playlist", "--dump-single-json", "ytsearch6:" + q], 150)
    try:
        data = json.loads(out.stdout or "{}")
    except ValueError:
        return []
    cands = []
    for e in (data.get("entries") or []):
        if not e or not e.get("id"):
            continue
        dur = int(e.get("duration") or 0)
        if not (min_dur <= dur <= max_dur):
            continue
        title = e.get("title") or ""
        score = sum(1 for k in keywords if k.lower() in title.lower())
        if score == 0:
            continue
        cands.append((score, dur, e))
    cands.sort(key=lambda x: (-x[0], -x[1]))
    return [c[2] for c in cands]


def fetch(vid, name, out_dir, cap=CAP_SEC):
    info = run(BASE + ["-j", "-f", "ba[acodec^=mp4a][abr<=144]/ba[acodec^=mp4a]/ba/bestaudio",
                       "https://www.youtube.com/watch?v=" + vid], 150)
    try:
        d = json.loads((info.stdout or "{}").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None, (info.stderr or "no info")[-160:]
    url = d.get("url")
    if not url:
        return None, "no stream url"
    dur = float(d.get("duration") or cap)
    cut_sec = int(min(dur, cap))
    want = int(cut_sec * 18000) + 262144
    out_dir.mkdir(parents=True, exist_ok=True)
    work = Path("/tmp/study_music_work")
    work.mkdir(parents=True, exist_ok=True)
    tmp = work / (name + ".part.m4a")
    got = 0
    CH = 4 * 1024 * 1024
    with tmp.open("wb") as f:
        pos = 0
        while pos < want:
            end = min(pos + CH, want) - 1
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                                       "Range": "bytes=%d-%d" % (pos, end)})
            with urllib.request.urlopen(req, timeout=60) as r:
                n = 0
                while True:
                    chunk = r.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
                    n += len(chunk)
            got += n
            pos += CH
            if n < CH // 2:
                break
    if got < 200000:
        tmp.unlink(missing_ok=True)
        return None, "too small"
    final = out_dir / (name + ".m4a")
    cutf = work / (name + ".m4a")
    # NAS(SMB) 위에서 바로 변환하면 느리므로 로컬(/tmp)에서 AAC 로 다시 인코딩하고 마지막에 옮긴다.
    res = run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-t", str(cut_sec), "-vn",
               "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(cutf)], 900)
    if res.returncode != 0 or not cutf.is_file() or cutf.stat().st_size < 100000:
        tmp.unlink(missing_ok=True)
        return None, "ffmpeg failed: %s" % (res.stderr or "")[-120:]
    import shutil
    shutil.move(str(cutf), str(final))
    tmp.unlink(missing_ok=True)
    (out_dir / (name + ".json")).write_text(json.dumps({
        "title": d.get("title") or name,
        "artist": d.get("uploader") or d.get("channel") or "YouTube",
        "video_id": vid,
        "source": "https://www.youtube.com/watch?v=" + vid,
        "week": time.strftime("%Y-%m-%d"),
        "duration": cut_sec,
        "kind": "bgm" if out_dir == BGM_DIR else "chart",
        "icon": "🎧" if out_dir == BGM_DIR else "🎵",
    }, ensure_ascii=False), encoding="utf-8")
    return final, None


def refresh(jobs, out_dir, label):
    keep = set()
    failed = []
    for name, q, kw in jobs:
        try:
            cands = search(q, kw)
        except Exception as exc:  # noqa: BLE001
            log("%s search fail %s: %s" % (label, name, exc))
            continue
        ok = False
        for c in cands[:3]:
            try:
                f, err = fetch(c["id"], name, out_dir)
            except Exception as exc:  # noqa: BLE001
                f, err = None, str(exc)[:120]
            if f:
                keep.add(f.name)
                keep.add(name + ".json")
                log("%s OK %s <- %s (%s)" % (label, f.name, c["id"], (c.get("title") or "")[:50]))
                ok = True
                break
            log("%s fail %s %s: %s" % (label, name, c["id"], err))
        if not ok:
            failed.append(name)
            # 실패한 항목은 지난주 파일을 지우지 않는다 (빈자리로 보이는 것 방지).
            keep.add(name + ".m4a")
            keep.add(name + ".json")
            log("%s !! %s all candidates failed" % (label, name))
    # 지난주 파일 정리(이번에 받은 것만 남김)
    if keep:
        for p in out_dir.glob("*"):
            if p.is_file() and p.name not in keep:
                try:
                    p.unlink()
                except OSError:
                    pass
    return failed


def main():
    t0 = time.time()
    log("=== refresh start ===")
    bgm_failed = refresh(BGM_JOBS, BGM_DIR, "BGM")
    chart_failed = refresh(CHART_JOBS, CHART_DIR, "CHART")
    failed = bgm_failed + chart_failed
    log("=== refresh done in %.0fs failed=%s ===" % (time.time() - t0, failed))
    print("done", round(time.time() - t0, 1), "s", "failed", failed)
    if not failed:
        return 0
    # 261221-402: 차트(유튜브 인기곡)만 실패한 경우는 '건너뜀'이다.
    #  - 유튜브가 403/검색 0건으로 막히면 차트만 매번 실패해 유닛이 영원히 실패로 남고,
    #    총괄 자동복구가 같은 유닛을 계속 재시작해 같은 에러가 반복된다(실측 04:41~05:00 5회).
    #  - 공부 BGM 은 정상 갱신됐으므로 화면은 멀쩡하다. 지난주 차트 파일도 지우지 않는다(refresh 가 keep).
    #  - exit 75(TEMPFAIL)는 systemd 드롭인 SuccessExitStatus=75 로 '건너뜀' 처리한다.
    if not bgm_failed and chart_failed:
        log("=== SKIP: chart sources blocked, keep last week's chart (%s) ===" % chart_failed)
        print("skip-chart", chart_failed)
        return 75
    return 1


if __name__ == "__main__":
    sys.exit(main())
