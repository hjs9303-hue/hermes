import sys
USAGE = """쓰는 법 (recognised-args-only, 261219-1222)
  python3 study_aa021_apply.py          면접 자료 적용
그 밖의 인자(--help 포함)는 쓰기 없이 이 도움말만 출력한다."""
if sys.argv[1:] in (["-h"], ["--help"]):
    print(USAGE); raise SystemExit(0)
if sys.argv[1:]:
    print(USAGE); print("잘못된 인자:", " ".join(sys.argv[1:]), file=sys.stderr); raise SystemExit(2)
import json,re,collections,pathlib,datetime
# 261220-247: 필요한 임시파일이 없으면 쓰기 전에 안내로 멈춘다(traceback 방지)
_need=["/tmp/aa021_kept.json","/tmp/aa021_extract/index.json"]
_missing=[x for x in _need if not pathlib.Path(x).exists()]
if _missing:
    print("면접 자료 적용에 필요한 임시파일이 없어요: "+", ".join(_missing),file=sys.stderr)
    print("자료 추출·선정 단계를 먼저 다시 돌린 뒤 실행해 주세요. 실제 면접자료는 건드리지 않았어요.",file=sys.stderr)
    raise SystemExit(2)
# 261220-1092: 없는 임시파일 대신 같은 폴더 정본 빌더 앞부분(CAT·classify)만 읽는다
exec(open(str(pathlib.Path(__file__).with_name("study_aa021_build.py"))).read().split("# dedupe")[0].split("cands=[]")[0])
# rebuild candidates using kept file instead
d=json.load(open("/tmp/aa021_kept.json")); kept=[tuple(x) for x in d["kept"]]; manual_cat=d["manual_cat"]
BAD=re.compile(r"포스코|생산기술|답변했을까요|여러분|합격준비|어떤 라인|을 받았을 때|무엇이 더 중요하다고 생각하나요\?$")
def ok(q):
    # 261220-1448: 글자 아닌 질문 하나에 전체 적용이 죽지 않게 그 항목만 거른다
    if not isinstance(q,str): return False
    if len(q)<14 or BAD.search(q): return False
    if re.match(r"^(을|를|이|가|은|는|에|의|로|으로)\s",q): return False
    if q.count("?")>2: return False
    return True
kept=[(re.sub(r"^\d+\s+","",q).strip(" +"),i) for q,i in kept if ok(q)]
PRIO=[17,0,10,25,27,26,3,11,15,32,29,28,21,4,6,5,31,16,22,23,19,14]
kept.sort(key=lambda x:(PRIO.index(x[1]) if x[1] in PRIO else 99))
# 261220-1288: 같은 질문이 카드로 겹쳐 나가지 않게 첫 것만 남긴다
_seen=set(); kept=[x for x in kept if not (x[0] in _seen or _seen.add(x[0]))]
sel=[]; per=collections.Counter()
for q,i in kept:
    if q in manual_cat and len(sel)<313:
        sel.append((q,i)); per[i]+=1
for q,i in kept:
    if q in manual_cat: continue
    if len(sel)>=313: break
    if per[i]>=60: continue
    sel.append((q,i)); per[i]+=1
print("selected",len(sel),"per_src",dict(per))
# 261220-444: 선정이 비면 기존 면접카드를 지우고 덮지 않는다
if not sel:
    print("선정된 면접 질문이 없어 기존 면접카드를 지키고 멈춰요",file=sys.stderr)
    raise SystemExit(2)
# expand classification fallback
def cat_of(q):
    c=manual_cat.get(q) or classify(q)
    if c=="etc":
        if re.search(r"경험|사례|극복|실패|실수|노력|성과|해결",q): c="experience"
        elif re.search(r"생각|의견|중요|차이|의미|필요",q): c="attitude"
        elif re.search(r"어떻게|대처|행동|하겠|할 것",q): c="team"
    return c
print(collections.Counter(cat_of(q) for q,i in sel))
rows=json.load(open("/tmp/aa021_extract/index.json")); name={r['i']:pathlib.Path(r['name']).name for r in rows}
NAS=pathlib.Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
iv=json.load(open(NAS/"study_interview.json"))
# 261220-1288: 선정이 기존 카드의 절반 미만이면 부분 자료로 보고 덮지 않는다
_existing_aa021=sum(1 for _arr in (iv.get("situations") or [], iv.get("pressure") or []) for _c in _arr if isinstance(_c,dict) and str(_c.get("id","")).startswith("aa021-"))
if _existing_aa021>=50 and len(sel)*2<_existing_aa021:
    print("선정이 기존 면접카드보다 크게 줄어서 기존 자료를 지키고 멈춰요",file=sys.stderr); raise SystemExit(2)
iv["situations"]=[x for x in iv["situations"] if not str(x.get("id","")).startswith("aa021-")]
iv["pressure"]=[x for x in iv["pressure"] if not str(x.get("id","")).startswith("aa021-")]
base_sit=len(iv["situations"]); base_pre=len(iv["pressure"])
new_cards=[]
for n,(q,i) in enumerate(sel,1):
    c=cat_of(q); key,label,kw,intent,frame,ban=CAT[c]
    kind="sit" if c in ("safety","passenger") or (c in ("ethics","team","work") and re.search(r"어떻게|대처|행동|상황|지시|갈등|난동|민원",q)) else "pre"
    src=name[i]
    origin="부산교통공사 자료" if i==17 else ("코레일 자료 — 부산교통공사 기준으로 바꿔 연습" if re.search(r"코레일|한국철도",src+q) else "공기업·철도 면접 자료")
    # 261220-1215: 상세 출처에 내부 파일명을 넣지 않는다(화면에 그대로 보임)
    card={"no":0,"id":f"aa021-{n:03d}","title":q[:64],"situation":q,"intent":intent,"frame":frame,"ban":ban,
      "detail":f"- **분류** — {label}\n- **출처** — {origin}\n- **연습 순서** — 30초 생각하고 결론 먼저, 근거 2가지, 운전직 연결로 1분 안에 마무리\n- **주의** — 가족·지인 현직 언급 금지, 들은 현장 경험을 본인 경험처럼 말하지 않기",
      "category":key}  # 261220-1288: 내부 파일명은 카드에 싣지 않는다
    new_cards.append((kind,card))
for kind,card in new_cards:
    arr=iv["situations"] if kind=="sit" else iv["pressure"]
    card["no"]=len(arr)+1; arr.append(card)
iv["totals"]={"situations":len(iv["situations"]),"pressure":len(iv["pressure"])}
iv["aa021"]={"added":len(new_cards),"base_situations":base_sit,"base_pressure":base_pre,
  "sources_read":32,"candidates":d["candidates"],"dup_removed":d["dup"],
  "excluded":"암호 걸린 파일 3개, 스캔본 운전직 상황문제 86쪽(글자 인식 후속), 응급조치·지적확인 매뉴얼, 타기관 팁",
  "updated_at":datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
# keywords
kwp=NAS/"study_interview_keywords.json"; kw=json.load(open(kwp))
old_items={}
for g in kw.get("groups",[]):
    for it in g.get("items",[]):
        if not str(it.get("id","")).startswith("aa021-"): old_items.setdefault(g["label"],[]).append(it)
label_map={"지원동기·자기소개":"motivation","경력·공백":"work","안전·비상대응":"safety","승객·민원":"passenger","운행·판단":"safety","공직윤리":"ethics","태도·압박":"attitude"}
groups=[]
for key,label,_,intent,frame,ban in CATS:
    items=[]
    for lab,its in old_items.items():
        if label_map.get(lab)==key: items+=its
    for kind,card in new_cards:
        if card["category"]==key:
            items.append({"id":card["id"],"kind":kind,"title":card["title"],"summary":card["frame"][:120]})
    if items: groups.append({"key":key,"label":label,"count":len(items),"items":items})
kw["groups"]=groups; kw["aa021"]=iv["aa021"]
_targets=[(NAS/"study_interview.json",iv),(NAS/"study_interview_keywords.json",kw),
  (pathlib.Path.home()/".hermes/services/runtime/dashboard/data/study_interview_keywords.json",kw),
  (pathlib.Path.home()/"hot_cache/nas_mirror/study/study_interview.json",iv),
  (pathlib.Path.home()/"hot_cache/nas_mirror/study/study_interview_keywords.json",kw)]
# 261220-944: 다섯 파일을 모두 임시파일로 먼저 쓴 뒤 교체해 중단 시 일부만 바뀌지 않게 한다
_staged=[]
for path,data in _targets:
    path.parent.mkdir(parents=True,exist_ok=True)
    _tmp=path.with_name(path.name+".tmp")
    _tmp.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding="utf-8")
    _staged.append((_tmp,path))
for _tmp,path in _staged:
    _tmp.replace(path)
    print("wrote",path,path.stat().st_size)
print("totals",iv["totals"],"groups",[(g["label"],g["count"]) for g in groups],"group_sum",sum(g["count"] for g in groups))
_rp=pathlib.Path("/tmp/aa021_result.json")
_rp.with_name(_rp.name+".tmp").write_text(json.dumps({"selected":len(sel),"per_src":{name[i]:c for i,c in per.items()},"by_cat":dict(collections.Counter(cat_of(q) for q,i in sel))},ensure_ascii=False),encoding="utf-8")
_rp.with_name(_rp.name+".tmp").replace(_rp)
