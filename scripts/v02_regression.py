"""Read-only queue by default. Explicit --close uses the existing strict verifier and resolver."""
import argparse,hashlib,json,os,subprocess,sys,time
from pathlib import Path
S=Path(__file__).resolve().parent
STATE=S.parent/'state'
PINS={"rc_6945940ac900": "5eb506ac4e92313c1ab2ec99f358289f7a17285ac8ce4aa4b8ab2cdceb97b140", "rc_cc213c8d68a2": "2fcb947e860cda26423d11110bf4efe39c646389eb157d109ef4a60c86f5ad53", "rc_512bf574faf1": "5963b0a69cdea5b5c2b3f37bdf18620d648675bb7d511efcc9c681b54f725ba8", "rc_d95fcbbb957a": "b6d3ffaa6867312934ed6348502d36a53be3c928a885d7422449ca2801a3f0cf"}
def require(ok):
    if not ok:raise ValueError("unverified")
def read(name):
    return json.loads((STATE/name).read_text())
def digest(p):
    require(p.is_file() and not p.is_symlink())
    return hashlib.sha256(p.read_bytes()).hexdigest()
def invoke(argv):
    p=subprocess.run(argv,capture_output=True,text=True,timeout=60,cwd=S)
    require(p.returncode==0 and not p.stderr.strip())
    return p.stdout.strip()
def case(cid):
    record,=[r for r in read("regression_cases.json")["cases"] if r["id"]==cid]
    require(record["status"]=="open" and record["ticket_id"]=="261227-455" and type(record["hits"]) is int)
    return record
def check_result(out,r,test):
    require(out.get("case_id")==r["id"] and out.get("status")=="PASS")
    for key,value in (("hits",r["hits"]),("recurrences",0),("tests_run",2)):
        require(type(out.get(key)) is int and out[key]==value)
    require(out.get("test_sha256")==digest(test)==PINS[r["id"]])
    require(out.get("target_sha256")==digest(S/"library_8zone_tagger.py"))
def _ce_loop(passed,cid,proof=None,evidence=""):
    """261230 L5-C 실배선: v02_regression → counterexample_loop_v1 (기본 0 · 롤백 COUNTEREXAMPLE_LOOP_V1=0 · 실패 무해)."""
    if os.getenv("COUNTEREXAMPLE_LOOP_V1","0").strip().lower() not in ("1","true","yes","on"):return None
    try:
        from zr_modules.counterexample_loop_v1 import CounterexampleLoop
        loop=CounterexampleLoop()
        if passed:
            loop.register_case(cid,cid,owner="v02_regression")
            return loop.close_with_proof(cid,author=str((proof or {}).get("source") or "v02_regression.case"),
                verifier="v02_regression.verify",test_sha256=str((proof or {}).get("test_sha256") or ""),
                rc=0,evidence=str(evidence)[:200])
        return loop.record_failure_event(cid,source="v02_regression.verify",evidence=str(evidence)[:200])
    except Exception:
        return None
def _verify_inner(cid,close=False):
    r=case(cid)
    test=S/"tests"/("test_v02_"+cid+".py")
    require(digest(test)==PINS[cid])
    cmd=["python3","-B",str(test)]
    out=json.loads(invoke(cmd))
    check_result(out,r,test)
    require(case(cid)==r)
    # 261230 L5-C 실배선(1줄 훅): 독립검증 PASS → 반례 폐루프 RESOLVED (COUNTEREXAMPLE_LOOP_V1=1 일 때만)
    _ce_loop(True,cid,{"test_sha256":out.get("test_sha256"),"source":r.get("source")},"v02 verify PASS "+cid)
    if not close:return "PASS"
    require(S==Path.home()/".hermes/scripts" and os.getenv("V02_RESOLVE","1")!="0")
    # These cases share a ticket key. Record and consume one scope at a time.
    tid=r["ticket_id"]
    started=time.time()
    invoke(["python3","-B",str(S/"policy_gate.py"),"--runtime-verify"," ".join(cmd),"--ticket",tid,"--scope",cid])
    proof=read("skill_to_gate_state.json")["runtime_receipts"][tid]
    require(proof["ts_epoch"]>=started and proof["scope"]==cid and proof["ticket"]==tid)
    require(proof["cmd"]==" ".join(cmd) and proof["verified"] is True and
            type(proof["rc"]) is int and proof["rc"]==0)
    require(json.loads(proof["tail"].strip())==out)
    check_result(out,r,test)
    require(case(cid)==r)
    reply=json.loads(invoke(["python3","-B",str(S/"zr_modules/qa_ratchet_guards.py"),
                         "resolve-regression","--case-id",cid,"--json"]))
    require(reply["ok"] is True and reply["id"]==cid)
    closed,=[c for c in read("regression_cases.json")["cases"] if c["id"]==cid]
    require(closed["status"]=="resolved" and closed["resolution"]["test_sha256"]==PINS[cid])
    return "RESOLVED"
def verify(cid,close=False):
    try:
        return _verify_inner(cid,close)
    except Exception as exc:
        # 261230 L5-C 실배선(1줄 훅): 검증 실패(HOLD) → 반례 폐루프 재발 이벤트 (COUNTEREXAMPLE_LOOP_V1=1 일 때만)
        _ce_loop(False,cid,evidence="%s: %s"%(type(exc).__name__,exc))
        raise
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--close",action="store_true")
    ap.add_argument("--case",choices=tuple(PINS))
    a=ap.parse_args()
    errors=0
    for cid in ([a.case] if a.case else list(PINS)):
        try:
            rows=[x for x in read("regression_cases.json")["cases"] if x["id"]==cid]
            if len(rows)==1 and rows[0]["status"]=="resolved":
                print(cid,"SKIP_ALREADY_RESOLVED")
                continue
            print(cid,verify(cid,a.close))
        except Exception as exc:
            errors+=1
            print(cid,"HOLD",type(exc).__name__)
    sys.exit(int(errors>0))
