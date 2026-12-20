import pathlib, re, sys
b=pathlib.Path.home()/".hermes/services/runtime/dashboard/shift_src/modules"
n=sum(len(re.findall(r"^function handoverHTML",p.read_text(errors="ignore"),re.M)) for p in b.glob("*.js"))
d=sum(len(re.findall(r"^function diaHandoverHTML",p.read_text(errors="ignore"),re.M)) for p in b.glob("*.js"))
live=(pathlib.Path.home()/".hermes/services/runtime/dashboard/shift.html").read_text(errors="ignore")
print("handoverHTML",n,"diaHandoverHTML",d,"live_dia",live.count("function diaHandoverHTML"))
sys.exit(0 if n==1 and d==1 and live.count("function diaHandoverHTML")==1 else 1)
