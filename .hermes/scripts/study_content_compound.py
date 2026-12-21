"""261221-STUDY-LOOP-B EXP1/FIG1/LAW1 0토큰 연결. STUDY_LOOP_V1=0 비활성. overlay 본체 무수정, sidecar만 기록."""
import json,os,re,pathlib,sys
DATA=pathlib.Path.home()/".hermes/services/runtime/dashboard/data"
def enabled(): return os.environ.get("STUDY_LOOP_V1","1")!="0"
def auto_explain(concept):
    body=re.sub(r"[#*\[\]]","",str(concept.get("body_md") or "")).strip()
    text=("개념사전 요약: "+str(concept.get("title") or "")+". "+body)
    if len(text)<120: text=text+" 핵심 기준을 먼저 떠올리고 선택지에서 기준과 다른 표현을 지우는 순서로 풀면 됩니다."
    return text[:260] if len(text)>=120 else text.ljust(120,".")
def fig_match(q,diagrams):
    best=None
    for d in diagrams:
        if d.get("unverified"): continue
        kws=[k for k in (d.get("keywords") or []) if isinstance(k,str) and len(k)>=2]
        hit=sum(1 for k in kws if k in q)
        if hit>=2 and (best is None or hit>best[0]): best=(hit,d.get("diagram_id") or d.get("id") or d.get("file"))
    return best[1] if best and best[1] else None
def law_badge(q):
    # 시행일 확정 정보가 없는 조문은 배지 금지(가짜 최신 방지). 2027-05-15 시행 표기가 있는 경우만.
    if "2027-05-15" in q and ("법령" in q or "조문" in q or "시행" in q):
        return {"badge":"최신 개정","summary":"2027-05-15 시행 조문 기준"}
    return None
def build(overlay,concepts,diagrams):
    out={}
    for qid,v in overlay.items():
        if not isinstance(v,dict): continue
        q=str(v.get("q_display") or "")
        rec={}
        cand=[c for c in concepts if str(c.get("title") or "") and any(w in q for w in re.split(r"[^가-힣a-zA-Z0-9]+",str(c.get("title"))) if len(w)>=3)]
        if cand:
            ex=auto_explain(cand[0])
            if 120<=len(ex)<=260: rec["auto_explain"]=ex;rec["explain_badge"]="개념사전 요약"
        fid=fig_match(q,diagrams)
        if fid: rec["diagram_id"]=fid
        law=law_badge(q)
        if law: rec.update(law)
        if rec: out[qid]=rec
    return out
def main():
    if not enabled(): print("STUDY_LOOP_V1=0 disabled");return
    ov=json.loads((DATA/"study_jinri_overlay.json").read_text(encoding="utf-8"))
    co=json.loads((DATA/"study_jinri_concepts.json").read_text(encoding="utf-8")).get("concepts") or []
    try:
        dg=json.loads((DATA/"study_diagram_wave_index.json").read_text(encoding="utf-8"))
        diagrams=dg if isinstance(dg,list) else (dg.get("items") or dg.get("diagrams") or [])
    except Exception: diagrams=[]
    out=build(ov,co,diagrams)
    stats={"overlay":len(ov),"concepts":len(co),"diagrams":len(diagrams),"linked":len(out),
           "exp":sum(1 for v in out.values() if "auto_explain" in v),
           "fig":sum(1 for v in out.values() if "diagram_id" in v),
           "law":sum(1 for v in out.values() if "badge" in v)}
    print(json.dumps(stats,ensure_ascii=False))
    if "--write" in sys.argv:
        (DATA/"study_content_compound.json").write_text(json.dumps({"ticket":"261221-STUDY-LOOP-B","stats":stats,"items":out},ensure_ascii=False,indent=1),encoding="utf-8")
        print("wrote sidecar")
def selftest():
    ov={"q1":{"q_display":"기계적 성질 문제"},"q2":{"q_display":"법령 조문 2027-05-15 시행"},"q3":{"q_display":"무관"}}
    co=[{"title":"기계적 성질","body_md":"힘이 들어가면 기계적 성질로 분류한다."}]
    dg=[{"diagram_id":"d1","keywords":["기계적","성질"]},{"diagram_id":"d2","keywords":["기계적"]}]
    out=build(ov,co,dg)
    assert 120<=len(out["q1"]["auto_explain"])<=260 and out["q1"]["diagram_id"]=="d1"
    assert out["q2"]["badge"]=="최신 개정" and "q3" not in out
    print("SELFTEST_PASS")
if __name__=="__main__":
    selftest() if "--selftest" in sys.argv else main()
