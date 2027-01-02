#!/usr/bin/env python3
import json, os, re, glob, datetime, collections

T = "/home/fred9303/.hermes/knowledge/textbooks"
G = "/home/fred9303/.hermes/governance/knowledge/YOUTUBE"
STATE = os.path.join(T, ".textbook_state.json")
OUT = "/home/fred9303/news-pipe/yt_index.json"
VID_RE = re.compile(r"/([A-Za-z0-9_-]{11})\.md$")

def read_head(path, n=4000):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(n)
    except Exception:
        return ""

def parse_fm(head):
    if not head.startswith("---"):
        return {}
    end = head.find("\n---", 3)
    if end < 0:
        return {}
    d = {}
    for line in head[3:end].splitlines():
        m = re.match(r'^([A-Za-z_가-힣]+):\s*(.*)$', line.strip())
        if m:
            d[m.group(1)] = m.group(2).strip().strip('"')
    return d

BOLD = {
    "title": re.compile(r'\*\*원본 영상 제목\*\*:\s*(.+)'),
    "channel": re.compile(r'\*\*채널\*\*:\s*(.+)'),
    "upload_date": re.compile(r'\*\*게시일\*\*:\s*(.+)'),
    "classification": re.compile(r'\*\*분류\*\*:\s*(.+)'),
}

def parse_bold(head):
    d = {}
    for k, rx in BOLD.items():
        m = rx.search(head)
        if m:
            d[k] = m.group(1).strip()
    return d

files = []
for dp, _, fns in os.walk(T):
    for fn in fns:
        if fn.endswith(".md") and VID_RE.search(os.path.join(dp, fn)):
            files.append(os.path.join(dp, fn))

state = {}
if os.path.exists(STATE):
    try:
        state = json.load(open(STATE, encoding="utf-8"))
    except Exception as e:
        print("state read fail:", e)

gov = {}
for p in glob.glob(os.path.join(G, "*.md")):
    vid = os.path.basename(p)[:-3]
    if len(vid) == 11:
        gov[vid] = parse_fm(read_head(p))

items = []
for p in sorted(files):
    head = read_head(p)
    fm = parse_fm(head)
    if not fm.get("title"):
        fm.update({k: v for k, v in parse_bold(head).items() if v})
    vid = fm.get("video_id") or os.path.basename(p)[:-3]
    dur, ch = "", fm.get("channel", "")
    g = gov.get(vid, {})
    if g:
        raw = g.get("metadata", "")
        if raw:
            try:
                md = json.loads(raw)
                dur = str(md.get("duration") or "")
                ch = ch or str(md.get("channel") or "")
            except Exception:
                pass
        if not dur:
            dur = str(g.get("duration") or "")
    st = state.get(vid, {})
    vstat = st.get("status") or ""
    if vstat == "completed":
        vstat = "생성완료"
    elif vstat == "failed":
        vstat = "실패:" + str(st.get("failed_stage") or "")
    elif vstat:
        vstat = str(vstat)
    else:
        vstat = "상태기록없음"
    archived = ("/archive/" in p) or ("/.archive/" in p) or ("/quarantine/" in p) if os.environ.get("YT_INDEX_FIX_V1", "1") != "0" else (("/archive/" in p) or ("/quarantine/" in p))
    try:
        created = datetime.datetime.fromtimestamp(os.path.getmtime(p)).astimezone().isoformat(timespec="seconds")
    except Exception:
        created = ""
    items.append({
        "video_id": vid,
        "title": fm.get("title", ""),
        "channel": ch,
        "duration": dur,
        "created_at": created,
        "textbook_path": p,
        "verify_status": vstat,
        "classification": fm.get("classification", ""),
        "archived": archived,
    })

items.sort(key=lambda it: (it["archived"], it["textbook_path"]))
seen, uniq = set(), []
for it in items:
    if it["video_id"] in seen:
        continue
    seen.add(it["video_id"]); uniq.append(it)

live = [i for i in uniq if not i["archived"]]
arch = [i for i in uniq if i["archived"]]

os.makedirs(os.path.dirname(OUT), exist_ok=True)
doc = {
    "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "source": "실물 교재 md 기준 (state JSON 은 22건 중 19건 경로 낡음)",
    "count": len(uniq),
    "count_live": len(live),
    "count_archived": len(arch),
    "items": uniq,
}
tmp = OUT + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(doc, f, ensure_ascii=False, indent=1)
os.replace(tmp, OUT)

print("md 파일:", len(files), "| 중복제거:", len(uniq), "| 현행:", len(live), "| 보관:", len(arch))
print("출력:", OUT, os.path.getsize(OUT), "bytes")
print("verify_status:", dict(collections.Counter(i["verify_status"] for i in uniq)))
print("빈 title:", sum(1 for i in uniq if not i["title"]), "| duration 있음:", sum(1 for i in uniq if i["duration"]))
print("분류:", dict(collections.Counter(i["classification"] for i in uniq)))


# --- 대시보드 화면용 yt_index.js 도 이어서 갱신 (261217-9996 이 만든 변환기) ---
import subprocess as _sp, sys as _sys
_r = _sp.run(["/usr/bin/python3", "/home/fred9303/.hermes/services/runtime/dashboard/yt_index.py"],
             capture_output=True, text=True, timeout=120)
print("[yt_index.js]", (_r.stdout or _r.stderr).strip()[:300])
