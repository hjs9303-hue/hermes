#!/usr/bin/env python3
"""5년 구조 다섯 축 0토큰 점검. 읽기만 한다."""
import os,sys
S="/mnt/nas_10tb/hermes/04_에이전트_협업/공유";Q=S+"/백로그_큐";H=os.path.expanduser("~/.hermes/scripts")
def has(p,s=""):
 return os.path.exists(p) and (s in open(p,errors="ignore").read() if s else True)
checks={
 "BOOT한장":has(S+"/BOOT.md","5년 구조 다섯 축"),
 "상태하나_거울":has(H+"/queue_db.py"),
 "입구_can_claim":has(H+"/queue_can_claim.py","def can_claim"),
 "결정장부":os.path.isdir(S+"/결정기록"),
 "성과3단":has(H+"/hourly_closeout_snapshot.py","최종완료"),
 "AA044대기":any("AA044" in n for n in os.listdir(Q+"/대기")),
}
for k,v in checks.items(): print(k,"OK" if v else "MISSING")
print("대기",len([n for n in os.listdir(Q+"/대기") if n.endswith(".md")]))
sys.exit(0 if all(checks.values()) else 1)
