import os, re, collections, datetime, sys, json
B="/home/fred9303/.hermes/local_queue/백로그_큐"
OUT="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/2026-12-19_프로젝트통합_선행후행_점검.md"
KEYS=[("공부",["study","공부","NCS","함정카드","OX"]),("교번",["shift","교번","다이아"]),("음악",["music","음악","뮤직"]),("투자",["invest","투자","무한매수"]),("대시보드",["dashboard","대시보드","collab","협업관제"]),("구조",["queue","큐","구조","타이머","잠금","선점","자동화","0토큰"]),("지원",["선작업","지원","헤르메스","엔비디아"])]
def parse(p):
    d={}
    try: txt=open(p,encoding="utf-8",errors="ignore").read(4000)
    except: return d
    m=re.match(r"---\n(.*?)\n---",txt,re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k,v=line.split(":",1); d[k.strip()]=v.strip().strip('"').strip("'")
    d["_file"]=os.path.basename(p); return d
def proj(d):
    s=(d.get("project","")+" "+d.get("title","")+" "+d.get("target_file","")+" "+d["_file"]).lower()
    for name,ks in KEYS:
        if any(k.lower() in s for k in ks): return name
    return "기타"
def load(sub):
    out=[]
    root=os.path.join(B,sub)
    for dp,_,fs in os.walk(root):
        if "보류_중복정리" in dp: continue
        for f in fs:
            if f.endswith(".md") and ".bak" not in f: out.append(parse(os.path.join(dp,f)))  # 261220-1738C 백업 사본은 세지 않는다
    return out

def instruction_audit():
    p=os.path.expanduser('~/.hermes/instruction_ticket_audit.jsonl'); total=has=urgent_missing=0
    try:
        for line in open(p,encoding='utf-8'):
            try: r=json.loads(line)
            except Exception: continue
            total+=1; has+=bool(r.get('has_ticket')); urgent_missing+=bool(r.get('urgent') and not r.get('has_ticket'))
    except OSError: pass
    return total,has,total-has,urgent_missing
USAGE="사용법: queue_project_audit.py [--help]  (무인자=큐 프로젝트 점검 후 조사지도 보고서 작성)"
def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"],["--help"]):
        print(USAGE); return 0
    if args:
        print(USAGE,file=sys.stderr); return 2
    # 261220-1313: 없는 큐를 0건 보고서로 덮고 성공위장하지 않는다
    _missing=[s for s in ("대기","보류","완료") if not os.path.isdir(os.path.join(B,s))]
    if _missing:
        print("프로젝트점검 실패: 큐 폴더가 없어요:",B,_missing,file=sys.stderr); return 1
    wait,hold,done=load("대기"),load("보류"),load("완료")
    # 261220-1738C: 전부 0건이면 옛 보고서를 덮지 않고 실패한다
    if not wait and not hold and not done:
        print("프로젝트점검 실패: 큐 티켓이 전부 0건이에요",file=sys.stderr); return 1
    done_ids={d.get("id") for d in done if d.get("id")}
    groups=collections.Counter(proj(d) for d in wait)
    umbrella=[d for d in wait if re.search(r"총괄|대표|우산",d.get("title","")+d["_file"])]
    blocked=[]
    for d in wait:
        dep=d.get("depends_on","")
        ids=re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+",dep)
        miss=[i for i in ids if i not in done_ids]
        if miss: blocked.append((d.get("id","?"),miss,d.get("ready","")))
    titles=collections.Counter(re.sub(r"\W+","",d.get("title","")) for d in wait if d.get("title"))
    dups=sum(1 for v in titles.values() if v>1)
    now=datetime.datetime.now().strftime("%Y-%m-%d %H:%M KST")
    lines=[f"# 프로젝트 통합·선행후행 점검 ({now}, 261219-QINT, muse_3_4)","","읽기 전용 점검이다. 삭제·이동 없이 묶음과 막힌 후행만 센다. 새 타이머 없이 기존 조율 점검에서 이 스크립트를 한 번 돌리면 된다.","","## 대기 프로젝트별 묶음"]
    for k,v in groups.most_common(): lines.append(f"- {k}: {v}건")
    lines+=["",f"대기 {len(wait)}건 · 보류 {len(hold)}건 · 대표/총괄 의심 {len(umbrella)}건 · 같은 제목 중복 묶음 {dups}개","","## 선행 미완료 후행 (준비 완료로 보이면 안 됨)"]
    for i,miss,ready in blocked[:30]: lines.append(f"- {i}: 선행 {','.join(miss)} 미완료, ready={ready or '미표시'}")
    if not blocked: lines.append("- 없음")
    lines+=["","## 대표/총괄 의심 (실행 폴더에 넣지 말 것)"]
    for d in umbrella[:30]: lines.append(f"- {d.get('id','?')} {d.get('title','')[:60]}")
    if not umbrella: lines.append("- 없음")
    try:
        open(OUT,"w",encoding="utf-8").write("\n".join(lines)+"\n")
    except OSError as e:
        print(f"프로젝트점검 실패: 보고서 쓰기 실패 {e}",file=sys.stderr); return 1
    _it,_ih,_im,_iu=instruction_audit(); print(f"instruction_total={_it} with_ticket={_ih} missing={_im} urgent_missing={_iu} ratio={(_ih/_it if _it else 0):.1%}"); print(f"wait={len(wait)} hold={len(hold)} groups={dict(groups)} umbrella={len(umbrella)} blocked_dep={len(blocked)} dup_title_groups={dups}")
    print("report="+OUT)
    return 0
if __name__=="__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
