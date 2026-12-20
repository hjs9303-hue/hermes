import io,os,json,sys,re
SHARE="/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
SRC=os.path.join(SHARE,"project_link_20261217.py")
code=io.open(SRC,encoding="utf-8").read()
ok=True
def chk(cond,msg):
    global ok
    print(("PASS " if cond else "FAIL ")+msg)
    if not cond: ok=False
for pj in ("PJ19","PJ20","PJ21","PJ22"):
    chk(f'"{pj}":' in code, f"PJ_LABELS 에 {pj} 라벨 있음")
chk(code.count('^26\\d{4}-(PJ\\d+)$')==2, "대표 인식 정규식이 날짜 무관(2곳)")
chk('261217-{b[' not in code, "261217 고정 대표 매칭 제거")
idx=os.path.join(SHARE,"프로젝트_색인.json")
j=json.load(io.open(idx,encoding="utf-8"))
ps=j["projects"]
chk(len(ps)==22, f"색인 프로젝트 22개 (실제 {len(ps)})")
chk(sum(p["대기"]+p["진행중"]+p["완료"]+p["보류"] for p in ps)==j["total"], f"프로젝트 합 == total({j['total']})")
have={p["pj"] for p in ps}
for pj in ("PJ19","PJ20","PJ21","PJ22"):
    chk(pj in have, f"색인에 {pj} 카드 있음")
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
