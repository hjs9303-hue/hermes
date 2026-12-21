#!/usr/bin/env python3
import json, re, urllib.request
from pathlib import Path
from datetime import datetime

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
def get_html(u):
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "replace")

def post_browse(api_key, client_ver, token):
    u = f"https://www.youtube.com/youtubei/v1/browse?key={api_key}"
    body = json.dumps({"context": {"client": {"clientName": "WEB", "clientVersion": client_ver, "hl": "ko", "gl": "KR"}}, "continuation": token}).encode("utf-8")
    req = urllib.request.Request(u, data=body, headers={"User-Agent": UA, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))

def get_imgs(p):
    imgs = []
    att = p.get("backstageAttachment", {})
    if "backstageImageRenderer" in att:
        ts = att["backstageImageRenderer"].get("image", {}).get("thumbnails", [])
        if ts: imgs.append(ts[-1].get("url", ""))
    elif "postMultiImageRenderer" in att:
        for it in att["postMultiImageRenderer"].get("images", []):
            ts = it.get("backstageImageRenderer", {}).get("image", {}).get("thumbnails", [])
            if ts: imgs.append(ts[-1].get("url", ""))
    return [u for u in imgs if u]

html_p = get_html("https://www.youtube.com/@Team_Yonsei_Dent/posts")
api_key = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html_p).group(1)
cver = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html_p).group(1)
data_p = json.loads(re.search(r'var ytInitialData = (\{.*?\});</script>', html_p).group(1))

posts, seen_pid, p_conts, p_seen_tok = [], set(), [], set()
def walk_posts(obj, c_out):
    if isinstance(obj, dict):
        if "backstagePostRenderer" in obj:
            p = obj["backstagePostRenderer"]
            pid = p.get("postId", "")
            if pid and pid not in seen_pid:
                seen_pid.add(pid)
                txt = "".join(r.get("text", "") for r in p.get("contentText", {}).get("runs", []))
                pub = "".join(r.get("text", "") for r in p.get("publishedTimeText", {}).get("runs", []))
                posts.append({"post_id": pid, "url": f"https://www.youtube.com/post/{pid}", "published": pub, "text": txt, "images": get_imgs(p)})
        if "continuationCommand" in obj and "token" in obj["continuationCommand"]:
            c_out.append(obj["continuationCommand"]["token"])
        for v in obj.values(): walk_posts(v, c_out)
    elif isinstance(obj, list):
        for v in obj: walk_posts(v, c_out)

walk_posts(data_p, p_conts)
pp = 1
while p_conts and pp < 40:
    tok = p_conts.pop(0)
    if tok in p_seen_tok: continue
    p_seen_tok.add(tok); pp += 1
    nc = []; walk_posts(post_browse(api_key, cver, tok), nc); p_conts.extend(nc)

def collect_tab(tab):
    h = get_html(f"https://www.youtube.com/@Team_Yonsei_Dent/{tab}")
    m = re.search(r'var ytInitialData = (\{.*?\});</script>', h)
    if not m: return []
    d = json.loads(m.group(1))
    items, seen, conts, st = [], set(), [], set()
    def walk_v(obj, c_out):
        if isinstance(obj, dict):
            if "lockupViewModel" in obj:
                vm = obj["lockupViewModel"]; cid = vm.get("contentId", "")
                if cid and cid not in seen:
                    seen.add(cid)
                    ti = vm.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content", "")
                    u = f"https://www.youtube.com/playlist?list={cid}" if tab=="playlists" else f"https://www.youtube.com/watch?v={cid}"
                    items.append({"id": cid, "tab": tab, "title": ti, "url": u})
            elif "shortsLockupViewModel" in obj:
                vm = obj["shortsLockupViewModel"]
                up = vm.get("onTap", {}).get("innertubeCommand", {}).get("commandMetadata", {}).get("webCommandMetadata", {}).get("url", "")
                mi = re.search(r'/shorts/([A-Za-z0-9_-]{11})', up)
                if mi and mi.group(1) not in seen:
                    vid = mi.group(1); seen.add(vid)
                    ti = vm.get("overlayMetadata", {}).get("primaryText", {}).get("content", "")
                    items.append({"id": vid, "tab": tab, "title": ti, "url": f"https://www.youtube.com/shorts/{vid}"})
            if "continuationCommand" in obj and "token" in obj["continuationCommand"]:
                c_out.append(obj["continuationCommand"]["token"])
            for v in obj.values(): walk_v(v, c_out)
        elif isinstance(obj, list):
            for v in obj: walk_v(v, c_out)
    walk_v(d, conts); pg = 1
    while conts and pg < 35:
        tok = conts.pop(0)
        if tok in st: continue
        st.add(tok); pg += 1
        nc = []; walk_v(post_browse(api_key, cver, tok), nc); conts.extend(nc)
    return items

v_all = []
for tab in ("videos", "shorts", "streams"): v_all.extend(collect_tab(tab))
pls = collect_tab("playlists")

# Download community chart images to NAS & N100
img_dir = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/yt_community_posts/Team_Yonsei_Dent_images")
img_dir.mkdir(parents=True, exist_ok=True)
saved_imgs = 0
for p in posts:
    local_files = []
    for idx, iu in enumerate(p["images"]):
        fn = f"{p['post_id']}_{idx}.jpg"
        fp = img_dir / fn
        if not fp.exists():
            try:
                req = urllib.request.Request(iu, headers={"User-Agent": UA})
                fp.write_bytes(urllib.request.urlopen(req, timeout=15).read())
            except Exception:
                continue
        local_files.append(str(fp))
        saved_imgs += 1
    p["local_images"] = local_files

payload = {
    "handle": "@Team_Yonsei_Dent",
    "channel_id": "UCK_A1dhzL1BXt0_rbiw32ZQ",
    "title": "치과 아저씨의 투자 스케일링(Team_Yonsei_Dent)",
    "fetched_at": datetime.now().isoformat(timespec="seconds"),
    "community_posts_count": len(posts),
    "community_images_downloaded": saved_imgs,
    "videos_count": len(v_all),
    "playlists_count": len(pls),
    "playlists": pls,
    "community_posts": posts,
    "videos": v_all,
}
for d in [Path.home() / ".hermes/data/yt_community_posts", Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/yt_community_posts")]:
    d.mkdir(parents=True, exist_ok=True)
    (d / "Team_Yonsei_Dent_full.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"DONE_YONSEI_DENT: videos={len(v_all)} posts={len(posts)} imgs={saved_imgs}")
