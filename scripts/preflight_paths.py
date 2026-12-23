#!/usr/bin/env python3
"""시작 전 경로·실행환경 검사. 사용: preflight_paths.py [추가경로...] [--no-registry]

핵심 경로·모듈에 더해 경로 등록표(hermes_canonical_paths.py)의 고정 경로도 함께 확인한다.
경로 등록표가 없으면 건너뛰고 그 사실을 한 줄로 남긴다(실패로 보지 않는다).
"""
import importlib.util, pathlib, sys
CORE=[pathlib.Path.home()/'.hermes/scripts/queue_board.py',pathlib.Path.home()/'.hermes/scripts/factory_supervisor.py',pathlib.Path('/home/fred9303/.hermes/local_queue/백로그_큐'),pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl')]
MODULES=['sqlite3','json','pathlib']
REGISTRY_MODULE='hermes_canonical_paths'
def registry_paths():
 """경로 등록표(hermes_canonical_paths)의 Path 상수를 (이름, 경로)로 돌려준다. 없으면 None."""
 try:
  spec=importlib.util.find_spec(REGISTRY_MODULE)
 except Exception:
  return None
 if spec is None:
  return None
 try:
  mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
 except Exception as e:
  print(f'경고 등록표 로드 실패 {REGISTRY_MODULE}: {e}')
  return None
 out=[]
 for name in dir(mod):
  if not name.isupper():
   continue
  v=getattr(mod,name)
  if isinstance(v,pathlib.Path):
   out.append((name,v))
 return out
def main(argv):
 import sys as _nas_sys
 if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
     _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
 from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
 _ensure_nas_mounted("/mnt/nas_10tb")
 args=[a for a in argv if not a.startswith('--')]
 use_registry='--no-registry' not in argv
 bad=[]; total=0
 for p in CORE+[pathlib.Path(x).expanduser() for x in args]:
  total+=1
  ok=p.exists();print(('OK ' if ok else '없음 ')+str(p))
  if not ok:bad.append(str(p))
 for m in MODULES:
  total+=1
  ok=importlib.util.find_spec(m) is not None;print(('OK 모듈 ' if ok else '없음 모듈 ')+m)
  if not ok:bad.append(m)
 reg=registry_paths() if use_registry else None
 if reg is None:
  if use_registry:
   print(f'건너뜀 등록표 {REGISTRY_MODULE} 없음')
 else:
  for name,p in reg:
   total+=1
   ok=p.exists();print(('OK 등록표 ' if ok else '없음 등록표 ')+f'{name}={p}')
   if not ok:bad.append(f'{name}={p}')
  print(f'등록표 {REGISTRY_MODULE} 경로 {len(reg)}건 검사')
 print(f'결과: 검사 {total}건, 실패 {len(bad)}건')
 return 1 if bad else 0
if __name__=='__main__':sys.exit(main(sys.argv[1:]))
