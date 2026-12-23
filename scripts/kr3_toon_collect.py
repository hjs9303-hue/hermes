#!/usr/bin/env python3
"""뉴토끼(newtoki1.org) 만화(manhwa)·웹툰(webtoon) 회차 이미지 수집기 (2026-12-20).

사용:
  python3 kr3_toon_collect.py list <manhwa|webtoon> <work_id>
  python3 kr3_toon_collect.py collect <manhwa|webtoon> <work_id> [--limit N] [--sleep S] [--dir D] [--ep-from N] [--log F]

저장: <dir>/<제목>/<0000화>_<eid>/_manifest.json + 001.jpg ...
      <dir> 기본값 /mnt/nas_10tb/hermes/05_만화/뉴토끼
"""
import argparse, base64, hashlib, hmac, json, os, re, socket, subprocess, sys, time
from pathlib import Path

_orig = socket.getaddrinfo
def _gai(host, port, family=0, type=0, proto=0, flags=0):
    return _orig(host, port, socket.AF_INET, type, proto, flags)
socket.getaddrinfo = _gai

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")
BASE = "https://newtoki1.org"
DEFAULT_DIR = "/mnt/nas_10tb/hermes/05_만화/뉴토끼"
LOCK = "/tmp/kr3_toon_collect.lock"
BLOCK_MARK = "자동 수집으로"

def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")

def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]+', "_", s).strip()

def new_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    s.cookies.set("ntk_pid", os.urandom(16).hex(), domain="newtoki1.org")
    s.cookies.set("ntk_fp", os.urandom(16).hex(), domain="newtoki1.org")
    return s

def get(s, url, **kw):
    kw.setdefault("timeout", 40)
    r = s.get(url, **kw)
    if BLOCK_MARK in r.text[:400]:
        raise RuntimeError("BLOCKED_BY_SITE")
    return r

def get_listing(s, kind, wid):
    """[(num, eid, title)] 오래된 화부터 정렬 안 함(페이지 순)."""
    items = {}
    ep = 1
    title = None
    while True:
        url = f"{BASE}/{kind}/{wid}" + (f"?epage={ep}" if ep > 1 else "")
        r = get(s, url)
        if r.status_code != 200:
            break
        h = r.text
        if title is None:
            m = re.search(r"<title>([^<]*)", h)
            if m:
                title = m.group(1).split(" - ")[0].strip()
        # li.list-item 블록마다 파싱
        for blk in re.findall(r'<li class="list-item".*?</li>', h, re.S):
            m = re.search(r'href="/%s/%s/(\d+)"' % (kind, wid), blk)
            if not m:
                continue
            eid = m.group(1)
            mn = re.search(r'class="wr-num"[^>]*>\s*([0-9.]+)\s*<', blk)
            mt = re.search(r'class="item-subject"[^>]*>\s*(.*?)\s*</a>', blk, re.S)
            etitle = re.sub(r"<[^>]+>", "", mt.group(1)).strip() if mt else ""
            if mn:
                num = mn.group(1)
            else:
                m2 = re.search(r"(\d+(?:\.\d+)?)\s*화", etitle)
                num = m2.group(1) if m2 else ""
            items[eid] = (num, eid, etitle)
        pages = [int(x) for x in re.findall(r'epage=(\d+)', h)]
        if not pages or ep >= max(pages):
            break
        ep += 1
        time.sleep(1.0)
    # 정렬: 화수 숫자 오름차순
    def key(t):
        try:
            return (float(t[0]), t[1])
        except Exception:
            return (999999, t[1])
    return title, sorted(items.values(), key=key)

def fetch_cfg(s, kind, wid, eid):
    r = get(s, f"{BASE}/{kind}/{wid}/{eid}")
    if r.status_code != 200:
        return None, f"http_{r.status_code}"
    m = re.search(r'<script[^>]*id="theme-viewer-data"[^>]*>(.*?)</script>', r.text, re.S)
    if not m:
        return None, "no_viewer_data"
    return json.loads(m.group(1)), None

def image_list(s, kind, wid, eid, cfg):
    path = f"/{kind}/{wid}/{eid}"
    body = {"workId": cfg["sourceWorkId"], "episodeId": cfg["episodeId"],
            "token": cfg["token"], "nonce": b64u(os.urandom(24)), "proof": ""}
    headers = {"content-type": "application/json", "x-images-client": "viewer-v1",
               "Origin": BASE, "Referer": BASE + path}
    if cfg.get("imageApiPath", "").startswith("/api/webtoon"):
        # 웹툰은 nv 세션(HMAC proof) 필요
        ri = s.post(BASE + "/api/nv-issue", json={},
                    headers={"Origin": BASE, "Referer": BASE + path}, timeout=30)
        nv = s.cookies.get("nv") or (ri.cookies.get("nv") if ri is not None else None)
        if not nv:
            return None, f"nv_issue_{ri.status_code}"
        msg = (cfg["token"] + "." + body["nonce"]).encode()
        body["proof"] = b64u(hmac.new(nv.encode(), msg, hashlib.sha256).digest())
        headers["x-nv-session"] = nv
    r = s.post(BASE + cfg.get("imageApiPath", "/api/manhwa-images"), json=body,
               headers=headers, timeout=30)
    if r.status_code == 401:
        return None, "session_401:" + r.text[:80]
    if r.status_code == 429:
        return None, "pace_429"
    if r.status_code != 200:
        return None, f"api_{r.status_code}"
    j = r.json()
    if not j.get("ok") or not j.get("images"):
        return None, "api_not_ok:" + str(j)[:80]
    return [x["src"] for x in j["images"]], None

def curl_get(url, out):
    """이미지 서버(apitk.peertrk.com)는 requests TLS 가 리셋돼 curl --interface 0.0.0.0 로 받는다."""
    for attempt in range(3):
        r = subprocess.run(["curl", "-4", "-s", "-o", out, "--interface", "0.0.0.0",
                            "-w", "%{http_code} %{content_type}", "--max-time", "40",
                            "-A", UA, "-e", BASE + "/", url],
                           capture_output=True, text=True, timeout=60)
        code = (r.stdout.split() or ["0"])[0]
        if code == "200" and os.path.exists(out) and os.path.getsize(out) > 500:
            with open(out, "rb") as f:
                if f.read(2) == b"\xff\xd8":
                    return True, None
        time.sleep(2 + attempt * 2)
    return False, f"curl_{r.stdout.strip()[:40]}"

def do_collect(kind, wid, limit=0, sleep=3.0, outdir=DEFAULT_DIR, ep_from=None, log_path=""):
    def log(msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        if log_path:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    lock = Path(LOCK)
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime < 3600:
            os.kill(int(lock.read_text() or 0), 0)
            log("ALREADY_RUNNING")
            return 3
    except Exception:
        pass
    lock.write_text(str(os.getpid()))

    s = new_session()
    try:
        title, eps = get_listing(s, kind, wid)
    except RuntimeError as e:
        log(f"ERR {e}")
        return 6
    log(f"work {kind}/{wid} title={title} eps={len(eps)}")
    if not eps:
        return 2
    wdir = Path(outdir) / safe_name(title or f"{kind}_{wid}")

    ok = fail = skip = 0
    for num, eid, etitle in eps:
        if ep_from and num and _numv(num) < ep_from:
            continue
        edir = wdir / f"{_numlabel(num)}_{eid}"
        mfile = edir / "_manifest.json"
        if mfile.exists():
            try:
                mj = json.loads(mfile.read_text(encoding="utf-8"))
                if mj.get("complete") and mj.get("count", 0) > 0:
                    skip += 1
                    continue
            except Exception:
                pass
        try:
            cfg, err = fetch_cfg(s, kind, wid, eid)
        except RuntimeError as e:
            log(f"STOP {e}")
            return 6
        if err:
            fail += 1
            log(f"FAIL cfg {num}화 {eid} {err}")
            continue
        urls, err = image_list(s, kind, wid, eid, cfg)
        if err:
            if err.startswith("pace_429") or "BLOCK" in err:
                log(f"STOP {err} at {num}화")
                return 4
            fail += 1
            log(f"FAIL list {num}화 {eid} {err}")
            continue
        edir.mkdir(parents=True, exist_ok=True)
        got = 0
        bad = []
        for i, u in enumerate(urls, 1):
            out = str(edir / f"{i:03d}.jpg")
            good, err = curl_get(u, out)
            if good:
                got += 1
            else:
                bad.append(i)
                log(f"FAIL img {num}화 p{i:03d} {err}")
            time.sleep(0.4)
        complete = (got == len(urls) and got > 0)
        mfile.write_text(json.dumps({
            "kind": kind, "work_id": wid, "episode_id": eid, "number": num,
            "title": etitle or cfg.get("title"), "count": got, "expected": len(urls),
            "bad_pages": bad, "complete": complete, "ts": time.time(),
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        if complete:
            ok += 1
        else:
            fail += 1
        log(f"ep {num}화 {eid} images={got}/{len(urls)} {'OK' if complete else 'PARTIAL'}")
        if limit and (ok + fail) >= limit:
            break
        time.sleep(sleep)
    log(f"DONE {title} ok={ok} fail={fail} skip={skip}")
    return 0 if fail == 0 else 1

def _numv(num):
    try:
        return float(num)
    except Exception:
        return 0.0

def _numlabel(num):
    try:
        f = float(num)
        if f == int(f):
            return f"{int(f):04d}"
        return f"{f:06.1f}"
    except Exception:
        return (num or "0000").zfill(4)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "collect"])
    ap.add_argument("kind", choices=["manhwa", "webtoon"])
    ap.add_argument("wid")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=3.0)
    ap.add_argument("--dir", default=DEFAULT_DIR)
    ap.add_argument("--ep-from", type=int, default=None)
    ap.add_argument("--log", default="")
    a = ap.parse_args()
    if a.cmd == "list":
        s = new_session()
        title, eps = get_listing(s, a.kind, a.wid)
        print(f"{title} eps={len(eps)} first={eps[0][0] if eps else None} last={eps[-1][0] if eps else None}")
        for e in eps[:3] + eps[-3:]:
            print(" ", e)
        return 0
    return do_collect(a.kind, a.wid, a.limit, a.sleep, a.dir, a.ep_from, a.log)

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
