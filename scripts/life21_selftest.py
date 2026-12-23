import sys, importlib.util, tempfile, os, sqlite3, time
sys.path.insert(0,"/home/fred9303/.hermes/scripts")
import zero_routines as z, auto_queue_self_heal as h
errs=[]
from datetime import date
assert z.check_rclone_health(date(2026,12,21))==101
with tempfile.TemporaryDirectory() as td:
    db=os.path.join(td,"q.db"); c=sqlite3.connect(db, timeout=15); c.execute("create table t(x)"); c.commit(); c.close()
    a=os.path.join(td,"a"); b=os.path.join(td,"b"); os.makedirs(a); os.makedirs(b)
    open(os.path.join(a,"x.md"),"w").write("1"); open(os.path.join(b,"x.md"),"w").write("1")
    assert z.run_backup_rehearsal(db,a,b)["status"]=="OK"
    open(os.path.join(b,"y.md"),"w").write("2")
    assert z.run_backup_rehearsal(db,a,b)["status"]=="FAIL"
names=[f.__name__ for f in z.ROUTINES]
assert all(n in names for n in ("r74_lifecycle_dday","r35_one_min_board","r36_backup_rehearsal"))
joined="\n".join(names)
assert "r74_lifecycle_dday" in joined
assert h.retire_stale_items([], "/tmp/none")["status"] in ("DRYRUN","OFF")
print("LIFE21 SELFTEST PASS")
