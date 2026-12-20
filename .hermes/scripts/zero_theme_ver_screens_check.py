#!/usr/bin/env python3
import os,hashlib,re,sys
base=os.path.expanduser("~/.hermes/services/runtime/dashboard")
ok=True
for name in ["design-theme.css","design-theme.js"]:
    h=hashlib.md5(open(base+"/static/shared/"+name,"rb").read()).hexdigest()[:8]
    for fn in ["news2.html"]:
        txt=open(base+"/"+fn,encoding="utf-8",errors="ignore").read()
        refs=re.findall(re.escape(name)+r"\?v=([0-9a-z]+)",txt)
        good=(refs==[h])
        print(fn,name,refs,"expected",h,"OK" if good else "NG")
        ok=ok and good
print("theme ver screens", "ok" if ok else "FAIL")
sys.exit(0 if ok else 1)
