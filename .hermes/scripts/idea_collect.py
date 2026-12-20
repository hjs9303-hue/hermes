#!/usr/bin/env python3
"""소통 대화에서 좋은 아이디어를 제안함으로 수집 (중복 방지).
규칙: 제안/아이디어/하면 좋겠다/개선안 키워드 + 길이 30자 이상, 같은 내용 해시는 한 번만.
"""
import json, hashlib, os, re
from datetime import datetime
EV='/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl'
PROP='/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/제안함'
STATE='/home/fred9303/.hermes/runtime/idea_collect_state.json'
KW=re.compile(r'(아이디어|하면 좋|개선안|도입하면|자동화하면|제안해요|제안합니다)')
BAD=re.compile(r"(제안 검토|제안함|새 티켓|인수 요청|진행 기록|진행중|완료|선점|반납|차단|막힘|결재 검토가 움직였어요|실행팀 검토|총괄팀 검토|끝냈어요|보고서:|\[제안자동투입\])")
BAD_STATUS={"done","doing","running","blocked","block","queued","failed","start","assigned","completed","progress","in_progress","info","verified","verify","notice","alert"}
os.makedirs(PROP,exist_ok=True)
seen=set()
if os.path.exists(STATE):
    try: seen=set(json.load(open(STATE)))
    except Exception: seen=set()
# existing proposal hashes from filenames/content markers
for f in os.listdir(PROP):
    seen.add(hashlib.sha1(f.encode()).hexdigest()[:12])
made=0
try: lines=open(EV,encoding='utf-8',errors='replace').readlines()[-500:]
except Exception: lines=[]
for line in lines:
    try: e=json.loads(line)
    except Exception: continue
    if str(e.get("status") or "").strip().lower() in BAD_STATUS: continue
    txt=str(e.get('summary') or e.get('message') or '')
    if BAD.search(str(e.get("task") or "")): continue
    txt_clean=re.sub(r'[\w가-힣._-]+\.md','',txt)
    if len(txt)<30 or not KW.search(txt_clean) or BAD.search(txt): continue
    if e.get('source') in ('queue_board','queue_auto_verify','system'): continue
    h=hashlib.sha1(re.sub(r'\s+','',txt)[:200].encode()).hexdigest()[:12]
    if h in seen: continue
    seen.add(h)
    title=re.sub(r'[^\w가-힣 ]','',txt)[:40].strip().replace(' ','_') or '아이디어'
    fn=f"{datetime.now():%Y-%m-%d}_소통아이디어_{title}_{h}.md"
    body=f"---\ntitle: \"소통 아이디어: {title.replace('_',' ')}\"\nsource: \"소통 대화 자동 수집\"\nfrom: \"{e.get('source','')}\"\nts: \"{e.get('ts','')}\"\nhash: \"{h}\"\n---\n\n{txt}\n\n> 에이전트 대화에서 좋은 아이디어로 보여 제안함으로 옮겼어요. 총괄팀·실행팀 의견 칸에 판정을 남겨 주세요.\n"
    open(os.path.join(PROP,fn),'w',encoding='utf-8').write(body)
    made+=1
    if made>=5: break
json.dump(sorted(seen),open(STATE,'w'))
print('idea collected',made)
