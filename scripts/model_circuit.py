#!/usr/bin/env python3
"""모델 제한 차단기. 연속 실패가 임계값을 넘으면 쿨다운 동안 쉼. 쿨다운이 끝나면 첫 성공(단일 프로브)에서 자동 복귀.
사용: model_circuit.py fail 모델 / success 모델 / check 모델 / pick 모델1 모델2...
설정: governance/architecture/hermes_5y_contract.yaml 의 llm.model_circuit_breaker 를 정본으로 읽는다(없으면 기본값)."""
import json,pathlib,re,sys,time
HOME=pathlib.Path.home()
P=HOME/'.hermes/runtime/model_circuit.json'
C=HOME/'.hermes/governance/architecture/hermes_5y_contract.yaml'
DEFAULT={'cooldown_seconds':180,'failure_threshold':2}
def contract():
 cfg=dict(DEFAULT)
 try:
  t=C.read_text()
  i=t.find('model_circuit_breaker')
  if i>=0:
   blk=t[i:i+300]
   m=re.search(r'cooldown_seconds:\s*(\d+)',blk)
   if m:cfg['cooldown_seconds']=int(m.group(1))
   m=re.search(r'failure_threshold:\s*(\d+)',blk)
   if m:cfg['failure_threshold']=int(m.group(1))
 except Exception:pass
 return cfg
def load():
 try:return json.loads(P.read_text())
 except Exception:return {}
def save(d):P.parent.mkdir(parents=True,exist_ok=True);P.write_text(json.dumps(d,ensure_ascii=False))
def main():
 if len(sys.argv)==2 and sys.argv[1]=='contract':
  c=contract();print(f"cooldown_seconds={c['cooldown_seconds']} failure_threshold={c['failure_threshold']} recovery=single_probe_then_reset");return 0
 if len(sys.argv)<3:print('사용법 확인');return 2
 cmd,models=sys.argv[1],sys.argv[2:];d=load();now=time.time();cfg=contract()
 if cmd=='fail':
  m=models[0];r=d.get(m,{'fails':0,'until':0})
  if r.get('until',0) and r['until']<=now:r={'fails':0,'until':0}
  r['fails']+=1
  if r['fails']>=cfg['failure_threshold']:r['until']=now+cfg['cooldown_seconds']
  d[m]=r;save(d);print(m,'실패',r['fails'],'쉼까지',int(max(0,r['until']-now)),'초');return 0
 if cmd=='success':d[models[0]]={'fails':0,'until':0};save(d);print(models[0],'정상');return 0
 if cmd=='check':
  r=d.get(models[0],{});left=int(max(0,r.get('until',0)-now))
  # 리셋은 실제 성공(success)에서만 한다 — 쿨다운이 끝나면 한 번 다시 시도해 보고, 성공해야 실패 횟수가 0이 된다.
  print(models[0],'사용가능' if left==0 else f'쉼 {left}초');return 0 if left==0 else 1
 if cmd=='pick':
  for m in models:
   if d.get(m,{}).get('until',0)<=now:print(m);return 0
  print('사용 가능한 모델 없음');return 1
 if cmd=='failpick':
  # 실패를 기록하고 곧바로 다음 쓸 수 있는 모델을 내놓는다(예비 모델 즉시 우회).
  m=models[0];r=d.get(m,{'fails':0,'until':0})
  if r.get('until',0) and r['until']<=now:r={'fails':0,'until':0}
  r['fails']+=1
  if r['fails']>=cfg['failure_threshold']:r['until']=now+cfg['cooldown_seconds']
  d[m]=r;save(d)
  for n in models[1:]:
   if d.get(n,{}).get('until',0)<=now:print(n);return 0
  print('사용 가능한 모델 없음');return 1
 return 2
if __name__=='__main__':sys.exit(main())
