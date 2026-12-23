#!/usr/bin/env python3
"""뉴토끼 만화/웹툰: 회차 목록은 캐시(/tmp/kr3_toon_listing_<kind>_<wid>.json), URL 만 뽑는다.

  python3 kr3_toon_urls.py <manhwa|webtoon> <wid> --limit N [--skip-json F] [--refresh] [--listing-only]
출력: {"title","total","eps":[{num,eid,title,urls|error}]}
"""
import argparse, base64, hashlib, hmac, json, os, re, socket, sys, time

_orig = socket.getaddrinfo
def _gai(host, port, family=0, type=0, proto=0, flags=0):
    return _orig(host, port, socket.AF_INET, type, proto, flags)
socket.getaddrinfo = _gai

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")
BASE = "https://newtoki1.org"

def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")

def new_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    s.cookies.set("ntk_pid", os.urandom(16).hex(), domain="newtoki1.org")
    s.cookies.set("ntk_fp", os.urandom(16).hex(), domain="newtoki1.org")
    return s

def listing(s, kind, wid, cache_path, refresh=False):
    if not refresh and os.path.exists(cache_path):
        try:
            j = json.load(open(cache_path))
            if j.get("eps"):
                return j["title"], [tuple(x) for x in j["eps"]]
        except Exception:
            pass
    items = {}
    ep = 1
    title = None
    while True:
        url = f"{BASE}/{kind}/{wid}" + (f"?epage={ep}" if ep > 1 else "")
        r = s.get(url, timeout=25)
        if r.status_code != 200:
            break
        h = r.text
        if title is None:
            m = re.search(r"<title>([^<]*)", h)
            if m:
                title = m.group(1).split(" - ")[0].strip()
        for blk in re.findall(r'<li class="list-item".*?</li>', h, re.S):
            m = re.search(r'href="/%s/%s/(\d+)"' % (kind, wid), blk)
            if not m:
                continue
            eid = m.group(1)
            mn = re.search(r'class="wr-num"[^>]*>\s*([0-9.]+)\s*<', blk)
            mt = re.search(r'class="item-subject"[^>]*>\s*(.*?)\s*</a>', blk, re.S)
            et = re.sub(r"<[^>]+>", "", mt.group(1)).strip() if mt else ""
            mt_num = re.search(r"(\d+(?:\.\d+)?)\s*화", et)
            if mt_num:
                num = mt_num.group(1)
            elif mn:
                num = mn.group(1)
            else:
                num = ""
            items[eid] = (num, eid, et)
        pages = [int(x) for x in re.findall(r'epage=(\d+)', h)]
        if not pages or ep >= max(pages):
            break
        ep += 1
        time.sleep(0.25)
    def key(t):
        try:
            return (float(t[0]), t[1])
        except Exception:
            return (999999, t[1])
    # 같은 화수 중복은 최신 eid(큰 값)만 남긴다
    best = {}
    for num, eid, et in items.values():
        k = num if num else "x_" + eid
        if k not in best or eid > best[k][1]:
            best[k] = (num, eid, et)
    eps = sorted(best.values(), key=key)
    json.dump({"title": title, "eps": eps}, open(cache_path, "w"), ensure_ascii=False)
    return title, eps

def urls_for(s, kind, wid, eid):
    path = f"/{kind}/{wid}/{eid}"
    r = s.get(BASE + path, timeout=25)
    if r.status_code != 200:
        return None, f"http_{r.status_code}"
    m = re.search(r'<script[^>]*id="theme-viewer-data"[^>]*>(.*?)</script>', r.text, re.S)
    if not m:
        return None, "no_viewer"
    cfg = json.loads(m.group(1))
    body = {"workId": cfg["sourceWorkId"], "episodeId": cfg["episodeId"],
            "token": cfg["token"], "nonce": b64u(os.urandom(24)), "proof": ""}
    headers = {"content-type": "application/json", "x-images-client": "viewer-v1",
               "Origin": BASE, "Referer": BASE + path}
    api = cfg.get("imageApiPath", "/api/manhwa-images")
    if api.startswith("/api/webtoon"):
        ri = s.post(BASE + "/api/nv-issue", json={},
                    headers={"Origin": BASE, "Referer": BASE + path}, timeout=25)
        nv = s.cookies.get("nv")
        if not nv:
            return None, f"nv_{ri.status_code}"
        body["proof"] = b64u(hmac.new(nv.encode(), (cfg["token"] + "." + body["nonce"]).encode(),
                                      hashlib.sha256).digest())
        headers["x-nv-session"] = nv
    rr = s.post(BASE + api, json=body, headers=headers, timeout=25)
    if rr.status_code != 200:
        return None, f"api_{rr.status_code}:{rr.text[:70]}"
    j = rr.json()
    if not j.get("ok") or not j.get("images"):
        return None, "api_not_ok"
    return [x["src"] for x in j["images"]], None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["manhwa", "webtoon"])
    ap.add_argument("wid")
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--skip-json", default="")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--listing-only", action="store_true")
    ap.add_argument("--filter-re", default="")
    a = ap.parse_args()
    cache = f"/tmp/kr3_toon_listing_{a.kind}_{a.wid}.json"
    done = set()
    if a.skip_json and os.path.exists(a.skip_json):
        done = set(json.load(open(a.skip_json)))
    s = new_session()
    title, eps = listing(s, a.kind, a.wid, cache, a.refresh)
    if a.filter_re:
        fr = re.compile(a.filter_re)
        eps = [e for e in eps if fr.search(e[2] or "")]
    out = {"title": title, "kind": a.kind, "wid": a.wid, "total": len(eps), "eps": []}
    if a.listing_only:
        print(json.dumps(out, ensure_ascii=False))
        return
    picked = 0
    for num, eid, et in eps:
        key = f"{a.kind}/{a.wid}/{eid}"
        if key in done:
            continue
        urls, err = urls_for(s, a.kind, a.wid, eid)
        if err:
            out["eps"].append({"num": num, "eid": eid, "title": et, "error": err})
        else:
            out["eps"].append({"num": num, "eid": eid, "title": et, "urls": urls})
        picked += 1
        if picked >= a.limit:
            break
        time.sleep(0.5)
    print(json.dumps(out, ensure_ascii=False))

if __name__ == "__main__":
    main()
