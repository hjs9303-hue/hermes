import sys
USAGE = """쓰는 법 (recognised-args-only, 261219-1226)
  python3 study_aa021_build.py          면접 자료 빌드
그 밖의 인자(--help 포함)는 쓰기 없이 이 도움말만 출력한다."""
if sys.argv[1:] in (["-h"], ["--help"]):
    print(USAGE); raise SystemExit(0)
if sys.argv[1:]:
    print(USAGE); print("잘못된 인자:", " ".join(sys.argv[1:]), file=sys.stderr); raise SystemExit(2)
import pathlib,re,json,collections,hashlib,os
# 261220-987: 시험에서 실제 자료를 건드리지 않게 경로만 바꿀 수 있다(기본값은 기존과 같음)
EXTRACT_DIR=pathlib.Path(os.environ.get('AA021_EXTRACT_DIR','/tmp/aa021_extract'))
KEPT_PATH=pathlib.Path(os.environ.get('AA021_KEPT_PATH','/tmp/aa021_kept.json'))
# 261220-345: 추출 목록이 없거나 깨지면 traceback으로 죽거나 결과를 덮지 말고 FAIL로 알린다
try:
    rows=json.load(open(EXTRACT_DIR/"index.json"))
except Exception as e:
    print("FAIL 추출 목록을 읽지 못해 기존 결과를 지키고 멈춰요:",type(e).__name__)
    raise SystemExit(1)
if not isinstance(rows,list):
    print("FAIL 추출 목록 모양이 깨져 기존 결과를 지키고 멈춰요")
    raise SystemExit(1)
# 261220-1461: 추출 번호가 목록·참값이면 전체가 죽거나 1번으로 읽히지 않게 그 항목만 거르고, 문자열 숫자는 숫자로 맞춘다
name={}
for _r in rows:
    if not isinstance(_r,dict): continue
    _i=_r.get('i')
    if isinstance(_i,bool): continue
    if isinstance(_i,str) and _i.strip().isdigit(): _i=int(_i.strip())
    if isinstance(_i,int): name[_i]=str(_r.get('name') or '')
INCLUDE={0,3,4,5,6,10,11,15,16,17,19,21,22,23,25,26,27,28,29,31,32}
# categories: key,label,keywords,intent,frame,ban
CATS=[
 ("safety","안전·비상대응","안전 사고 비상 화재 연기 탈선 제동 신호 관제 방호 출입문 끼임 쓰러진 응급 119 대피 안개 절연 고장 비상정차 위험 지적확인 환호","안전을 정시성보다 앞에 두는지, 보고와 초동조치 순서를 아는지 본다","안전 확보(정차·통제 요청) → 관제·상부 급보 → 현장 확인과 초동조치 → 승객 안내 → 기록과 재발 방지","정시성·민원을 이유로 확인 없이 운행을 계속하거나, 보고를 뒤로 미루는 답"),
 ("passenger","승객·민원","승객 고객 민원 난동 취객 불만 항의 서비스 친절 장애인 노인 약자 안내방송","승객을 대하는 태도와 현장에서 갈등을 키우지 않는 순서를 본다","안전 거리 확보 → 공감하고 사실 확인 → 가능한 조치와 소요시간 안내 → 역무·관제 연계 → 기록","승객과 말다툼하거나, 확인되지 않은 약속으로 상황을 넘기는 답"),
 ("ethics","공직윤리·원칙","윤리 원칙 규정 부조리 비리 청렴 선물 금품 불법 눈감아 부당 지시 법 규율 정직 양심 파업 노조","규정과 조직 지시가 부딪힐 때 어디에 서는지 본다","위법·안전 위반은 따르지 않음 → 근거를 갖춰 정중히 확인 요청 → 공식 통로로 보고·기록 → 대안 제시","시키는 대로 하겠다는 답, 반대로 감정적으로 거부만 하는 답"),
 ("team","조직·협업·갈등","갈등 동료 팀 협업 상사 기관사 후배 선배 구성원 리더 조직생활 반대 성향 협력","함께 일하는 사람과 부딪힐 때 풀어가는 방식을 본다","상대 입장 확인 → 공동 목표 제시 → 역할과 기준 합의 → 실행 후 피드백","상대 탓만 하거나, 갈등을 피하려고 혼자 떠안는 답"),
 ("motivation","지원동기·직무이해","지원동기 지원 동기 왜 우리 공사 부산교통공사 코레일 한국철도 직무 기관사 운전직 입사 포부 계획 자기소개 소개 추천","왜 이 기관·이 직무인지, 오래 다닐 이유가 있는지 본다","계기 한 가지 → 직무 이해(안전·교대·책임) → 준비한 것 → 입사 후 기여 순서로 두괄식","어디에나 붙는 칭찬, 가족·지인 현직 언급, 다른 기관과 바꿔도 되는 답"),
 ("experience","경험·문제해결","경험 극복 실패 실수 어려웠 성취 노력 해결 위기 도전 성과 개선 아이디어 창의 효율","경험을 구조화해 말하고 배운 점을 직무에 연결하는지 본다","상황 한 줄 → 내 역할과 행동 → 결과(숫자) → 배운 점 → 운전직 적용","남의 경험처럼 말하거나, 결과 없이 과정만 길게 늘어놓는 답"),
 ("attitude","태도·압박·인성","성격 장점 단점 취미 스트레스 압박 포기 끈기 성실 책임감 자부심 존경 멘토 가치관 인생 좌우명 싫어하는","압박 속에서도 태도가 흔들리지 않는지, 자기 인식이 있는지 본다","결론 먼저 → 근거 경험 한 가지 → 직무에서 어떻게 나타나는지 → 짧은 마무리","단점을 장점으로만 포장하거나, 준비한 문장을 그대로 외워 읽는 답"),
 ("work","근무조건·현장적응","교대 야간 야근 휴무 근무 퇴근 출근 스케줄 일정 변경 근무지 전근 지방 순환 보람 적응 공백 나이 경력","교대·야간·현장 근무를 감당할 준비가 됐는지 본다","근무 형태를 정확히 안다고 확인 → 생활 관리 방법 → 어려울 때 공식 절차로 조정 요청","조건을 가볍게 여기거나, 개인 사정으로 근무 변경을 요구하는 답"),
 ("corp","기관·사회이슈","적자 무임 경영 재정 혁신 디지털 인공지능 환경 탄소 인구 고령화 저출산 정책 사회 문제점 해결방안 발표","기관 현안을 자기 말로 설명하고 대안을 제시하는지 본다","현황 한 줄 → 원인 2가지 → 현장에서 할 수 있는 대안 → 기대 효과와 한계","신문 제목만 나열하거나, 비용·안전을 빼고 이상만 말하는 답"),
 ("etc","그 밖의 질문","","질문의 의도를 파악해 두괄식으로 답하는지 본다","결론 먼저 → 근거 2가지 → 직무 연결 → 마무리","질문과 다른 답을 길게 하거나, 모르는 것을 아는 척하는 답"),
]
def classify(q):
    q=str(q or '')
    best=("etc",0)
    for key,label,kw,*_ in CATS[:-1]:
        s=sum(2 if w in q else 0 for w in kw.split())
        if s>best[1]: best=(key,s)
    return best[0]
CAT={c[0]:c for c in CATS}
JUNK=re.compile(r"합격준비|가볼까요|저작권|무단|페이지|목차|참고문헌|그림입니다|원본 그림|http|www\.|@|전화|휴대전화 번호|주민|생년월일")
def clean(s):
    s=str(s or '').replace("\x00"," ").replace("�","")
    s=re.sub(r"\s+"," ",s).strip(" -–—·•▪▣ㄴ")
    s=re.sub(r"^(Q|질문)\s*\d*\s*[).:：]\s*","",s)
    s=re.sub(r"^\d+\s*[-.]\s*\d*\s*[).]\s*","",s)
    s=re.sub(r"^\d+\s*[).]\s*","",s)
    return s.strip()
cands=[]  # q, source_i
_missing=[]
for i in sorted(INCLUDE):
    try:
        t=(EXTRACT_DIR/f"{i:02d}.txt").read_text(encoding="utf-8",errors="ignore")
    except OSError:
        _missing.append(i)
        continue  # 261220-345: 빠진 글 파일 하나에 빌드 전체가 죽지 않게 건너뛴다
    # 261220-1420: 빈 파일·공백뿐인 파일도 누락으로 센다(수동 질문만으로 덮지 않게)
    if not t.strip():
        _missing.append(i)
        continue
    # 261220-1050: 질문 수집이 누락 가드 뒤 도달 불가 코드로 밀려 수동 24건만 남던 것을 복원
    # join wrapped lines for situation blocks handled separately
    for line in t.splitlines():
        line=clean(line)
        if line.endswith("?") and 12<=len(line)<=190 and not JUNK.search(line):
            # drop answer-internal rhetorical from books: keep if question-like
            cands.append((line,i))
    # numbered non-? questions in specific files
    if i in (17,25,26,27,28,32,3):
        for m in re.finditer(r"(?:^|\n)\s*\d+\s*[).]\s*([^\n]{18,190}?(?:말해보시오|답해보시오|설명하시오|말해\s?주세요|어떻게\s?[^\n]{0,60}?(?:것인가|하겠는가|할 것인가|대처할 것인가))\.?)",t):
            q=clean(m.group(1))
            if not JUNK.search(q): cands.append((q,i))
# 261220-987: 추출 파일이 절반 넘게 빠지면 수동 질문만으로 기존 선정을 덮지 않는다
if len(_missing)*2>len(INCLUDE):
    print("FAIL 추출 파일이 대량으로 빠져 기존 선정을 지키고 멈춰요: %d/%d 누락"%(len(_missing),len(INCLUDE)))
    raise SystemExit(1)
# manual situation blocks (paraphrased titles, situation summarized from source headings)
manual=[
 ("운행 중 상용제동을 잡을 때마다 비상제동이 걸려 반복 정차하고, 뒤 열차가 지장을 받아 회복 운전을 독려받는 상황이면 어떻게 대처하겠는가?",0,"safety"),
 ("선로작업자가 없는데도 작업자 주의 경고가 반복 송출돼 지연이 쌓인 구간에서, 오늘도 같은 경고가 울리면 어떻게 판단하겠는가?",0,"safety"),
 ("화물열차 운행 중 비상제동으로 정차했고 제동관 압력이 급강하했으며, 뒤쪽 화차가 분기기 부근에서 탈선했다는 무전을 받으면 어떻게 대처하겠는가?",0,"safety"),
 ("터널 안 상구배 절연구간에 견인력 부족으로 정차해 시야 확보와 현장 출동이 어려운 상황이면 어떻게 대처하겠는가?",0,"safety"),
 ("신호장치 오류로 두 번 비상제동이 걸렸는데 기관사가 장치를 차단하고 가까운 역까지 가서 조치하자고 하면 어떻게 하겠는가?",0,"safety"),
 ("운행 중 무언가와 부딪치는 소리가 났고 선로변 자재와 접촉한 것 같다는 무전을 받았는데, 세우면 출퇴근 시간대 지연이 큰 상황이면 어떻게 하겠는가?",10,"safety"),
 ("한강철교 한가운데서 비상제동으로 멈추고 출입문 대표등이 꺼진 것을 발견했으며 승객이 많이 타고 있는 상황이면 초동조치와 보고를 어떤 순서로 하겠는가?",10,"safety"),
 ("출입문 끼임 사고를 예방하기 위한 방안을 근거와 함께 발표해 보시오.",19,"corp"),
 ("지하철 노인 승객 사고를 예방할 수 있는 방법을 발표해 보시오.",19,"corp"),
 ("1분 자기소개를 해 보시오. 준비한 소개 말고 다른 소개가 있는가?",14,"motivation"),
 ("입사 후 포부와 자기계발 계획을 말해 보시오.",14,"motivation"),
 ("화물열차 화차에 문제가 생겼는데 기관사는 운전을 봐야 하고, 확인하러 간 본인이 원인을 파악하지 못하는 상황이면 어떻게 하겠는가?",25,"safety"),
 ("한 번밖에 경험하지 못한 업무에 투입돼 비상 대처 자신이 없는데, 근무 변경은 부서 전체 일정 변경이 필요한 상황이면 어떻게 하겠는가?",25,"work"),
 ("한 번만 운행해 본 구간을 맡게 된 신입이 비상 대처를 걱정하는데 노선 변경은 전체 일정 변경이 필요한 상황이면 어떻게 하겠는가?",25,"work"),
 ("승객 옷이 출입문에 끼었고 문을 열려면 정차해야 하는데 다음 역이 멀어 정시성 영향이 크고 승객이 항의하는 상황이면 어떻게 행동하겠는가?",25,"safety"),
 ("운행 중 냉방이 고장 나 승객이 쓰러졌고, 관제는 안전거리 유지로 잠시 멈췄다 출발하라고 하는 상황이면 어떻게 대처하겠는가?",25,"safety"),
 ("지적확인 환호응답을 크게 하라는 기관사와 작게 하거나 하지 말라는 기관사가 번갈아 있는 상황이면 본인은 어떻게 하겠는가?",25,"safety"),
 ("교대 대기 중 고객이 쓰러져 있고 역무원이 오려면 몇 분 걸리며 주변에는 취객만 있는 상황이면 어떻게 하겠는가?",25,"passenger"),
 ("금단현상으로 업무 집중이 어려운 상사와 함께 근무하게 됐고 실제로 집중하지 못하는 모습을 보면 어떻게 행동하겠는가?",25,"team"),
 ("출무 때 특이사항이 없었는데 운행 중 안개가 짙어져 앞이 보이지 않고 관제도 상황을 모르는 상황이면 어떻게 대처하겠는가?",25,"safety"),
 ("교통약자 현황과 역사 안 이동 문제점을 분석하고 해결방안을 발표해 보시오.",19,"corp"),
 ("무인전동차에 대한 본인의 생각과 기관사의 역할을 말해 보시오.",19,"corp"),
 ("전동차 안 온도로 승객 불편 민원이 늘어나는 문제의 해결방안을 발표해 보시오.",19,"corp"),
 ("운행 중 급제동 사고가 발생했을 때 기관사로서 승객 대처 방안을 발표해 보시오.",19,"safety"),
]
for q,i,c in manual: cands.append((q,i))
manual_cat={q:c for q,i,c in manual}
# dedupe exact normalized + near
def norm(q): return re.sub(r"[^가-힣a-z0-9]","",q.lower())
def toks(q): return set(re.findall(r"[가-힣]{2,}",q))
seen=[]; kept=[]; dup=0
for q,i in cands:
    n=norm(q)
    if len(n)<10: continue
    tk=toks(q); isdup=False
    for kq,ki,kn,kt in seen:
        if n==kn: isdup=True; break
        if tk and kt and len(tk&kt)/max(1,min(len(tk),len(kt)))>=0.86 and abs(len(q)-len(kq))<40:
            isdup=True; break
    if isdup: dup+=1; continue
    seen.append((q,i,n,tk)); kept.append((q,i))
print("candidates",len(cands),"kept",len(kept),"dup_removed",dup)
cnt=collections.Counter(); srccnt=collections.Counter()
for q,i in kept:
    cnt[manual_cat.get(q) or classify(q)]+=1; srccnt[i]+=1
print("by_cat",dict(cnt))
print("by_src",{name.get(i,"")[:28]:c for i,c in sorted(srccnt.items())})
for q,i in kept[:15]: print("-",manual_cat.get(q) or classify(q),q[:100],"|",name.get(i,"")[:30])
# 261220-987: 기존 선정의 절반 미만으로 줄면 덮지 않고, 쓸 때도 임시파일 뒤 교체한다
try:
    _old_kept=len(json.load(open(KEPT_PATH,encoding="utf-8")).get("kept") or [])
except Exception:
    _old_kept=0
if _old_kept and len(kept)*2<_old_kept:
    print("FAIL 선정이 기존의 절반 미만으로 줄어 기존 선정을 지키고 멈춰요: %d->%d"%(_old_kept,len(kept)))
    raise SystemExit(1)
_tmp=KEPT_PATH.with_name(KEPT_PATH.name+".tmp")
with open(_tmp,"w",encoding="utf-8") as _f:
    json.dump({"kept":kept,"manual_cat":manual_cat,"dup":dup,"candidates":len(cands)},_f,ensure_ascii=False)
os.replace(_tmp,KEPT_PATH)
