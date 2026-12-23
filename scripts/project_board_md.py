import json,time,os,sys
USAGE="사용법: project_board_md.py  (인자 없음: 프로젝트 상태판 갱신)"
def _cell(v):
    return str(v if v is not None else "").replace("|","/").replace("\n"," ")
def main(state_path=None,out_path=None):
    p=state_path or os.path.expanduser("~/.hermes/services/runtime/dashboard/projects_state.json")
    try:
        with open(p,encoding="utf-8") as f: d=json.load(f)
    except Exception:
        d={}
    # 261220-273: 상태자료 모양이 깨져도 상태판 갱신 전체가 죽지 않게 방어
    if not isinstance(d,dict): d={}
    updated=d.get("updated") if isinstance(d.get("updated"),str) else ""
    projects=d.get("projects") if isinstance(d.get("projects"),list) else []
    out=["# 프로젝트 상태판 (자동 생성)","",updated.replace("T"," ")+" 갱신","","| 상태 | 프로젝트 | 진행중 | 대기 | 보류 | 완료 |","|---|---|---:|---:|---:|---:|"]
    n=0
    for r in projects:
        if not isinstance(r,dict): continue
        out.append(f"| {_cell(r.get('state'))} | {_cell(r.get('name'))} | {_cell(r.get('running',0))} | {_cell(r.get('wait',0))} | {_cell(r.get('hold',0))} | {_cell(r.get('done',0))} |")
        n+=1
    dest=out_path or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/프로젝트_상태판.md"
    with open(dest,"w",encoding="utf-8") as f: f.write("\n".join(out)+"\n")
    print("md 갱신", n)
    return n
if __name__=="__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    if len(sys.argv)==1:
        main()
    elif len(sys.argv)==2 and sys.argv[1] in ("-h","--help"):
        print(USAGE)
    else:
        print(USAGE,file=sys.stderr); sys.exit(2)
