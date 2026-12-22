import glob,os,re,collections,time,json
ROOT="/home/fred9303/.hermes/local_queue/백로그_큐"
DASH=os.path.expanduser("~/.hermes/services/runtime/dashboard")
STATES=("대기","진행중","보류","완료")
OWNERS={"pickle","pickle_2","pickle_3","pickle_4","muse","muse_2","keyring","keyring_2","keyring_3","keyring_4","keyring_5","queuing","queuing_2","hermes","hermes_2","nvidia_team","gemini","미분류"}
def stage_badge(s):
    st = re.search(r'^stage:\s*"?([^\n"]+)"?', s, re.M)
    tr = re.search(r'^tier:\s*"?([^\n"]+)"?', s, re.M)
    parts = []
    if st and st.group(1).strip():
        parts.append(st.group(1).strip())
    if tr and tr.group(1).strip() == "light":
        parts.append("가벼움")
    return ("[" + "·".join(parts) + "] ") if parts else ""

def title(s):
    m=re.search(r"^title:\s*\"?(.{0,70})",s,re.M); return (m.group(1).strip().strip('"') if m else "(제목 없음)")
def proj(f,st):
    try:
        s=open(f,encoding="utf-8",errors="replace").read(1500)
    except FileNotFoundError:
        return None  # 다른 에이전트가 그 사이 티켓을 옮김(경합)
    m=re.search(r"^project:\s*\"?([^\"\n]+)",s,re.M)
    if m and m.group(1).strip(): return m.group(1).strip()
    try:
        import queue_board as _qb2
        return _qb2.auto_tag_ticket(title(s), "", os.path.basename(f))
    except Exception:
        pass
    rel=os.path.relpath(os.path.dirname(f),f"{ROOT}/{st}")
    if rel!=".":
        first=rel.split("/")[0]
        if first not in OWNERS: return first
    return "미지정"
cnt=collections.defaultdict(collections.Counter); items=collections.defaultdict(list); recent=[]
for st in STATES:
    for f in glob.glob(f"{ROOT}/{st}/**/*.md",recursive=True):
        if ".bak" in f: continue
        try:
            s=open(f,encoding="utf-8",errors="replace").read(1200)
        except FileNotFoundError:
            continue
        p=proj(f,st)
        if p is None:
            continue
        cnt[p][st]+=1
        if st in ("대기","보류"):
            w="대기" if st=="대기" else "보류"
            items[p].append({"w":w,"t":stage_badge(s)+title(s)})
        elif st=="진행중":
            items[p].append({"w":"진행","t":stage_badge(s)+title(s)})
        if st=="완료":
            try: mt=os.path.getmtime(f)
            except: mt=0
            recent.append((mt,title(s)))
recent.sort(reverse=True)
rows=[]
for p,c in cnt.items():
    j,w,h=c["진행중"],c["대기"],c["보류"]
    state="진행" if j>0 else ("막힘" if (w>0 and h>w) else ("대기" if w>0 else ("멈춤" if h>0 else "완료")))
    its=sorted(items.get(p,[]),key=lambda x:{"진행":0,"대기":1,"보류":2}[x["w"]])[:4]
    rows.append({"name":p,"state":state,"running":j,"wait":w,"hold":h,"done":c["완료"],"items":its})
rows.sort(key=lambda r:({"막힘":0,"진행":1,"대기":2,"멈춤":3,"완료":4}[r["state"]],-(r["wait"]+r["hold"])))
payload={"updated":time.strftime("%Y-%m-%dT%H:%M"),"projects":rows,
         "recent":[{"t":t,"h":time.strftime("%H:%M",time.localtime(mt))} for mt,t in recent[:12]]}
open(os.path.join(DASH,"projects_state.json"),"w",encoding="utf-8").write(json.dumps(payload,ensure_ascii=False,indent=1))
print("프로젝트",len(rows),"최근완료",len(payload["recent"]))
