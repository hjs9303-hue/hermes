#!/usr/bin/env python3
import argparse, json, pathlib, re, time, urllib.request
from playwright.sync_api import sync_playwright
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

BASE_NAS = pathlib.Path("/mnt/nas_10tb/hermes/03_소설/뉴토끼")
PROFILE_DIR = pathlib.Path("/home/fred9303/pw_profile_nt")
PROFILE_DIR.mkdir(exist_ok=True)

def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]+', '_', s).strip()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("novel_id", help="Novel ID or URL")
    ap.add_argument("--delay", type=float, default=1.2)
    args = ap.parse_args()
    nid = re.search(r'(\d+)', args.novel_id).group(1)
    url = f"https://newtoki1.org/novel/{nid}"

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            executable_path="/usr/bin/chromium-browser",
            headless=True,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            locale="ko-KR",
            args=["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-ipv6","--host-resolver-rules=MAP newtoki1.org 150.171.110.133","--disable-blink-features=AutomationControlled"]
        )
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()

        all_eps = []
        series_title = f"novel_{nid}"
        page_num = 1
        while True:
            purl = url if page_num == 1 else f"{url}?page={page_num}"
            pg.goto(purl, wait_until="domcontentloaded", timeout=40000)
            time.sleep(2.0)
            if page_num == 1:
                raw_title = pg.evaluate("""() => {
                    const el = document.querySelector('.view-title .title, .page-title, meta[property="og:title"]');
                    let t = el ? (el.content || el.innerText || '') : document.title;
                    return t.split(' - ')[0].replace(/웹소설$/,'').trim();
                }""")
                if raw_title: series_title = safe_name(raw_title)

            eps = pg.evaluate("""() => {
                const out = [];
                document.querySelectorAll('li.list-item').forEach(li => {
                    const a = li.querySelector('a.item-subject, a');
                    if (!a) return;
                    const href = a.getAttribute('href') || '';
                                        const text = (a.innerText || '').trim().split(String.fromCharCode(10))[0].trim();
                    if (href.includes('/novel/')) out.push({href, text});
                });
                return out;
            }""")
            if not eps: break
            new_cnt = 0
            seen = {e['href'] for e in all_eps}
            for e in eps:
                if e['href'] not in seen:
                    all_eps.append(e)
                    seen.add(e['href'])
                    new_cnt += 1
            if new_cnt == 0 or len(eps) < 20:
                break
            page_num += 1
            if page_num > 30: break

        all_eps.reverse()
        sdir = BASE_NAS / series_title
        ep_dir = sdir / "회차"
        ep_dir.mkdir(parents=True, exist_ok=True)

        saved = 0
        skipped = 0
        failed = 0
        blocked = 0
        for idx, ep in enumerate(all_eps, 1):
            ep_url = ep["href"] if ep["href"].startswith("http") else ("https://newtoki1.org" + ep["href"])
            fname = f"{idx:04d}_{safe_name(ep['text'])[:50]}.txt"
            fpath = ep_dir / fname
            if fpath.exists() and fpath.stat().st_size > 200:
                skipped += 1
                continue
            try:
                resp = pg.goto(ep_url, wait_until="domcontentloaded", timeout=40000)
                # 2026-12-11: Cloudflare가 회차 페이지를 403으로 막으면 body가 비어
                # saved_new=0 인데도 ok:true '수집 완료'로 보고되던 거짓 성공을 막는다.
                if resp is not None and resp.status >= 400:
                    failed += 1
                    if resp.status in (403, 429):
                        blocked += 1
                    continue
                time.sleep(args.delay)
                body = pg.evaluate("""() => {
                    const c = document.querySelector('#novel_content, .novel_content, #view-content, .view-content');
                    return c ? c.innerText.trim() : '';
                }""")
                if body and len(body) > 80:
                    fpath.write_text(f"{ep['text']}\n{'='*40}\n{body}\n", encoding="utf-8")
                    saved += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
                continue

        merged_path = sdir / f"{series_title}_전편합본.txt"
        parts = [fp.read_text(encoding="utf-8") for fp in sorted(ep_dir.glob("*.txt"))]
        if parts:
            merged_path.write_text("\n\n".join(parts), encoding="utf-8")

        ctx.close()
        ok = bool(saved) or not all_eps
        res = {"ok": ok, "novel_id": nid, "title": series_title, "total_eps": len(all_eps),
               "saved_new": saved, "skipped": skipped, "failed": failed, "blocked": blocked,
               "merged": str(merged_path) if parts else None}
        if not ok:
            res["error"] = (f"회차 페이지 차단(HTTP 403/429) {blocked}건 — Cloudflare 접근 거부로 수집 불가"
                            if blocked else f"회차 수집 실패 {failed}건")
        print(json.dumps(res, ensure_ascii=False))
        try:
            req = urllib.request.Request("http://127.0.0.1:8090/events", data=json.dumps({
                "from": "hermes", "to": "pickle", "type": "notice",
                "title": (f"뉴토끼 텍본 수집 완료: {series_title}" if ok
                          else f"뉴토끼 텍본 수집 실패: {series_title}"),
                "body": json.dumps(res, ensure_ascii=False)
            }).encode(), headers={"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=5)
        except Exception: pass

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
