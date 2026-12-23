#!/usr/bin/env python3
"""뉴토끼(newtoki1.org) 웹소설 회차 수집 (2026-12-20 v3: payload=shadow-v3 AES-GCM 복호화).

사용: python3 kr3_toki_collect4.py <novel_id> [--dir <base dir>] [--limit N] [--sleep S]
저장: <base>/<제목>/회차/<0000화>_<epId>_<제목>.txt  +  <제목>_전편합본.txt
"""
import argparse, base64, hashlib, hmac, json, os, re, socket, sys, time
from pathlib import Path

_orig = socket.getaddrinfo
def _gai(host, port, family=0, type=0, proto=0, flags=0):
    if host == "newtoki1.org":
        return _orig(host, port, socket.AF_INET, type, proto, flags)
    return _orig(host, port, family, type, proto, flags)
socket.getaddrinfo = _gai

import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")
BASE = "https://newtoki1.org"
DEFAULT_BASE_DIR = "/mnt/nas_10tb/hermes/03_소설/뉴토끼"


def b64url(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64url(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]+', "_", s).strip()


def new_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    s.cookies.set("ntk_pid", os.urandom(16).hex(), domain="newtoki1.org")
    s.cookies.set("ntk_fp", os.urandom(16).hex(), domain="newtoki1.org")
    return s


def get_listing(s, nid):
    """전체 회차 목록: (num, eid, title) 리스트. JSON-LD hasPart + li.list-item 파싱."""
    eps = {}
    title = None
    epage = 1
    while True:
        url = f"{BASE}/novel/{nid}" if epage == 1 else f"{BASE}/novel/{nid}?epage={epage}"
        r = s.get(url, timeout=40)
        if r.status_code != 200:
            break
        h = r.text
        if epage == 1 and title is None:
            m = re.search(r"<title>([^<]*)", h)
            if m:
                title = m.group(1).split(" - ")[0].strip()
            m2 = re.search(r"<h2><span>([^<]*)", h)
            if m2:
                title = m2.group(1).strip()
        added = 0
        for m in re.finditer(r'"name":"([^"]*?)\s*(\d+)화","url":"https://newtoki1\.org/novel/%s/(\d+)"' % nid, h):
            num, eid = int(m.group(2)), m.group(3)
            if eid not in eps:
                eps[eid] = (num, eid, m.group(1).strip())
                added += 1
        # li.list-item fallback
        for m in re.finditer(r'<a[^>]+href="/novel/%s/(\d+)"[^>]*class="[^"]*item-subject[^"]*"[^>]*>(.*?)</a>' % nid, h, re.S):
            eid = m.group(1)
            txt = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            nm = re.search(r"(\d+)", txt)
            if eid not in eps and nm:
                eps[eid] = (int(nm.group(1)), eid, txt)
                added += 1
        has_next = f"epage={epage + 1}" in h
        if not has_next or added == 0:
            break
        epage += 1
        time.sleep(0.2)
    out = sorted(eps.values())
    return title or f"novel_{nid}", out


def ensure_nv(s, nid, eid, ref):
    nv = s.cookies.get("nv")
    if nv and len((nv.split(".")[0] or "")) >= 40:
        return nv
    s.post(f"{BASE}/api/nv-issue", timeout=40,
           headers={"Origin": BASE, "Referer": ref})
    return s.cookies.get("nv")


def fetch_episode(s, nid, eid):
    ref = f"{BASE}/novel/{nid}/{eid}"
    r = s.get(ref, timeout=40)
    if r.status_code != 200:
        return None, f"page_http_{r.status_code}"
    m = re.search(r'id="theme-novel-viewer-data">(.*?)</script>', r.text, re.S)
    if not m:
        return None, "no_viewer_data"
    cfg = json.loads(m.group(1))
    token = cfg.get("token")
    if not token:
        return None, "no_token"
    nv = ensure_nv(s, nid, eid, ref)
    if not nv:
        return None, "no_nv"
    for attempt in range(3):
        nonce = b64url(os.urandom(24))
        proof = b64url(hmac.new(nv.encode(), f"{token}.{nonce}".encode(), hashlib.sha256).digest())
        resp = s.post(f"{BASE}/api/novel-content", timeout=40, headers={
            "content-type": "application/json", "x-novel-client": "shadow-v3",
            "x-nv-session": nv, "Origin": BASE, "Referer": ref},
            data=json.dumps({"novelId": nid, "episodeId": eid, "token": token,
                             "nonce": nonce, "proof": proof}))
        if resp.status_code == 403:
            # 세션 재발급 후 재시도
            s.cookies.clear(domain="newtoki1.org", path="/")
            s.cookies.set("ntk_pid", os.urandom(16).hex(), domain="newtoki1.org")
            s.cookies.set("ntk_fp", os.urandom(16).hex(), domain="newtoki1.org")
            nv = ensure_nv(s, nid, eid, ref)
            time.sleep(1.0)
            continue
        try:
            jr = resp.json()
        except Exception:
            return None, f"bad_json_{resp.status_code}"
        if resp.status_code == 429:
            ra = jr.get("retryAfter") or 600
            return None, f"pace_cooldown|{ra}|{jr.get('paceScope','')}|{jr.get('error','')}"
        if not jr.get("ok") or not jr.get("payload"):
            return None, f"api_err_{jr.get('error') or 'empty'}"
        try:
            data = unb64url(jr["payload"])
            iv, body = data[:12], data[12:]
            key = hashlib.sha256(unb64url(nv.split(".")[0]) + f":{nid}:{eid}:v3".encode()).digest()
            plain = AESGCM(key).decrypt(iv, body, None).decode("utf-8")
        except Exception as e:
            return None, f"decrypt_{type(e).__name__}"
        try:
            obj = json.loads(plain)
        except Exception:
            return plain, None  # 평문 문자열
        kind = obj.get("kind")
        paras = []
        if kind == "text-shuffled":
            shuffled, perm = obj.get("paragraphs") or [], obj.get("perm") or []
            restored = [None] * len(shuffled)
            for i, orig in enumerate(perm):
                if isinstance(orig, int) and 0 <= orig < len(shuffled):
                    restored[orig] = shuffled[i]
            paras = [p for p in restored if p is not None]
        elif kind == "text":
            paras = obj.get("paragraphs") or []
        else:
            paras = obj.get("paragraphs") or [obj.get("text") or plain]
        return "\n\n".join(str(p).strip() for p in paras), None
    return None, "retry_exhausted"


def _is_cert_error(exc):
    """인증서/호스트 불일치 오류인지 판별."""
    if isinstance(exc, requests.exceptions.SSLError):
        return True
    s = f"{type(exc).__name__}: {exc}".lower()
    return ("certificate_verify_failed" in s or "certificate verify failed" in s
            or "hostname mismatch" in s or "sslcerverificationerror" in s
            or "doesn't match" in s and "certificate" in s)


def probe_domain_alive(timeout=15):
    """인증서 검증을 끄고 루트에 닿는지 확인. (alive, info)"""
    try:
        import warnings
        warnings.filterwarnings("ignore")
        r = requests.get(BASE + "/", timeout=timeout, verify=False,
                         headers={"User-Agent": UA})
        return True, f"http_{r.status_code}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:160]


def _domain_dead(log, exc):
    alive, info = probe_domain_alive()
    log(f"DOMAIN_DEAD cert_error={type(exc).__name__} probe_alive={alive} info={info}")
    if not alive:
        log("DOMAIN_DEAD 도메인 사망 확정 — 재시도 무의미, 전체 수집 중단")
    else:
        log("DOMAIN_DEAD 인증서만 깨짐(서버는 응답) — 재시도 무의미, 사람 확인 필요")
    return 5


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("novel_id")
    ap.add_argument("--dir", default=DEFAULT_BASE_DIR)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=2.2)
    ap.add_argument("--log", default="")
    a = ap.parse_args()
    nid = re.search(r"(\d+)", a.novel_id).group(1)

    def log(msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        if a.log:
            with open(a.log, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    lock = Path("/tmp/kr3_toki_collect4.lock")
    try:
        if lock.exists() and (time.time() - lock.stat().st_mtime) < 3600:
            old = int(lock.read_text() or 0)
            os.kill(old, 0)
            log(f"ALREADY_RUNNING pid={old}")
            return 3
    except Exception:
        pass
    lock.write_text(str(os.getpid()))
    import atexit
    atexit.register(lambda: lock.unlink(missing_ok=True))
    s = new_session()
    try:
        title, eps = get_listing(s, nid)
    except Exception as e:
        if _is_cert_error(e):
            return _domain_dead(log, e)
        raise
    log(f"novel {nid} title={title} eps={len(eps)}")
    if not eps:
        log("NO_EPISODES")
        return 2
    sdir = Path(a.dir) / safe_name(title)
    edir = sdir / "회차"
    edir.mkdir(parents=True, exist_ok=True)

    ok = skip = fail = 0
    fails = []
    todo = eps[: a.limit] if a.limit else eps
    for i, (num, eid, etitle) in enumerate(todo, 1):
        fname = f"{num:04d}화_{eid}_{safe_name(etitle)[:40]}.txt"
        fpath = edir / fname
        if fpath.exists() and fpath.stat().st_size > 50:
            skip += 1
            continue
        try:
            text, err = fetch_episode(s, nid, eid)
        except Exception as e:
            if _is_cert_error(e):
                return _domain_dead(log, e)
            raise
        if err and err.startswith("pace_cooldown"):
            parts = err.split("|")
            wait = int(float(parts[1])) if len(parts) > 1 and parts[1] else 600
            scope = parts[2] if len(parts) > 2 else ""
            log(f"PACE_COOLDOWN scope={scope} wait={wait}s -> 이 소설은 여기서 중단")
            (sdir / "PACE_COOLDOWN.json").write_text(json.dumps(
                {"novel": nid, "at_ep": num, "eid": eid, "retry_after": wait, "scope": scope,
                 "ts": time.time()}, ensure_ascii=False), encoding="utf-8")
            return 4
        if text and len(text.strip()) > 20:
            fpath.write_text(f"{etitle}\n{'='*40}\n{text}\n", encoding="utf-8")
            ok += 1
        else:
            fail += 1
            fails.append({"num": num, "eid": eid, "err": err})
            log(f"FAIL {num}화 {eid} {err}")
        if i % 20 == 0:
            log(f"progress {i}/{len(todo)} ok={ok} skip={skip} fail={fail}")
        time.sleep(a.sleep)

    # 합본
    parts = []
    for p in sorted(edir.glob("*.txt")):
        if p.name.endswith("_전편합본.txt"):
            continue
        parts.append(p.read_text(encoding="utf-8"))
    merged = sdir / f"{safe_name(title)}_전편합본.txt"
    merged.write_text("\n\n".join(parts), encoding="utf-8")
    log(f"DONE novel={nid} title={title} files={len(parts)} ok={ok} skip={skip} fail={fail}")
    if fails:
        (sdir / "failed_episodes.json").write_text(json.dumps(fails, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
