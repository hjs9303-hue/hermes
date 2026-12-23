# -*- coding: utf-8 -*-
"""261221-STUDY-LOOP-C 최종 검증: 파일·마커·빌드·데이터·기능·OFF 확인"""
import os, json, subprocess, hashlib
D = os.path.expanduser("~/.hermes/services/runtime/dashboard")
JS = os.path.join(D, "static/study_modules/js/study_loop_ui.js")
HTML = os.path.join(D, "study.html")
SD = os.path.join(D, "static/study_modules/data")
res = []
def chk(name, cond, detail=""):
    res.append((name, bool(cond), detail)); print(("PASS " if cond else "FAIL ") + name + (" | " + str(detail)[:120] if detail else ""))

src = open(JS, encoding="utf-8").read()
chk("study_loop_ui.js 존재", os.path.getsize(JS) > 10000, os.path.getsize(JS))
for m in ["_slTermSpans", "_slTermHtml", "_slTermifyProblem", "_slTtsBuild", "_slPaceCalc", "_slPacePaint", "STUDY_LOOP_V1"]:
    chk("JS 마커 " + m, m in src)
html = open(HTML, encoding="utf-8").read()
chk("study.html 인라인 study_loop_ui.js", "study_loop_ui.js" in html and "sl-term-pop" in html, len(html))
chk("study.html STUDY-LOOP-C 표식", "261221-STUDY-LOOP-C" in html)
r = subprocess.run(["node", "--check", JS], capture_output=True, timeout=60)
chk("node --check", r.returncode == 0, r.stderr.decode()[:100])
r = subprocess.run(["python3", os.path.join(D, "study_src/build.py"), "--check"], capture_output=True, text=True, timeout=60)
chk("build --check match", "match=True" in r.stdout and "guard=ok" in r.stdout, r.stdout.strip()[-90:])
for f in ["study_term_dict.json", "study_loop_pace.json", "study_compound_metrics.json"]:
    p = os.path.join(SD, f)
    chk("데이터 " + f, os.path.exists(p) and os.path.getsize(p) > 50, os.path.getsize(p) if os.path.exists(p) else 0)
td = json.load(open(os.path.join(SD, "study_term_dict.json"), encoding="utf-8"))
chk("용어 사전 1000+", td.get("count", 0) >= 1000, td.get("count"))
chk("2글자 이하 없음", all(len(k) >= 3 for k in td["terms"]))
chk("굽힘응력 포함", "굽힘응력" in td["terms"])
pc = json.load(open(os.path.join(SD, "study_loop_pace.json"), encoding="utf-8"))
chk("pace tier1 744", pc["tier_active"]["1"] == 744, pc["tier_active"])
chk("pace 시험일", pc.get("exam_date") == "2027-05-15")
mt = json.load(open(os.path.join(D, "data/study_compound_metrics.json"), encoding="utf-8"))
for k in ["오답_재발률", "1단계_활성", "auto_explain_복구수", "diagram_id_매칭수", "tts_청취수", "용어_탭수"]:
    chk("metrics " + k, k in mt, mt.get(k))
# OFF
chk("OFF 스위치 구현", "window.STUDY_LOOP_V1 === 0" in src)
# 라이브 200
import urllib.request
for u in ["/study-app", "/study-app/static/study_modules/js/study_loop_ui.js", "/study-app/static/study_modules/data/study_term_dict.json"]:
    try:
        code = urllib.request.urlopen("http://127.0.0.1:8082" + u, timeout=10).getcode()
    except Exception as e:
        code = str(e)[:40]
    chk("200 " + u, code == 200, code)
npass = sum(1 for _, ok, _ in res if ok)
print("VERDICT %s pass=%d fail=%d" % ("OK" if npass == len(res) else "FAIL", npass, len(res) - npass))
