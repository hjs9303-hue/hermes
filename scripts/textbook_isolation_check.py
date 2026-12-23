#!/usr/bin/env python3
"""261221-TB-ISO1 공부/투자 4중 물리 격리 검증기 (0토큰).
1) 라우트: routes/study.py 에 ict_/투자 import 없음, routes/investment.py 에 study_ 없음
2) 앱: study.html 에 ict_ 없음, invest.html 에 study_ 없음
3) 데이터: dashboard/data 에 ict_*.json 혼입 없음 (study_*.json 전용 자리)
4) localStorage: study.html 키에 ict_ 없음, invest.html 키에 study_ 없음
위반 시 textbook_failures.jsonl 에 5-Why 기록 + rc=7.
같은 패턴 2회 이상이면 00_자동누적_예방체크리스트.md 에 승격 1줄.
TEXTBOOK_ISO_V1=0 즉시 OFF. TB_ISO_ROOT 로 합성 루트 지정 가능.
"""
import datetime, json, os, re, sys
from pathlib import Path
HOME = Path.home()
ROOT = Path(os.environ.get("TB_ISO_ROOT") or HOME / ".hermes/services/runtime/dashboard")
FAILURES = Path(os.environ.get("TB_ISO_FAILURES") or HOME / ".hermes/data/zero_reports/textbook_failures.jsonl")
CHECKLIST = Path(os.environ.get("TB_ISO_CHECKLIST") or HOME / ".hermes/data/zero_reports/00_자동누적_예방체크리스트.md")

def read(p):
    try: return p.read_text(encoding="utf-8", errors="ignore")
    except OSError: return None

def check():
    v = []
    study_py = read(ROOT / "routes/study.py"); invest_py = read(ROOT / "routes/investment.py")
    study_html = read(ROOT / "study.html"); invest_html = read(ROOT / "invest.html")
    if study_py is None or invest_py is None or study_html is None or invest_html is None:
        return [("missing_file", "격리 대상 파일 없음: %s" % ROOT)]
    if re.search(r"\bict_|from routes\.investment|import investment", study_py): v.append(("route_study_ict", "routes/study.py 에 투자/ICT 참조"))
    if "study_" in invest_py: v.append(("route_invest_study", "routes/investment.py 에 study_ 참조"))
    if "ict_" in study_html: v.append(("app_study_ict", "study.html 에 ict_ 참조"))
    if "study_" in invest_html: v.append(("app_invest_study", "invest.html 에 study_ 참조"))
    data = ROOT / "data"
    if data.is_dir():
        mixed = [p.name for p in data.glob("ict_*.json")]
        if mixed: v.append(("data_mixed", "data/ 에 ict json 혼입: %s" % ",".join(mixed[:5])))
    for name, html, bad in (("study", study_html, "ict_"), ("invest", invest_html, "study_")):
        keys = re.findall(r"localStorage\.(?:getItem|setItem|removeItem)\(\s*[\"\x27]([^\"\x27]+)", html)
        hit = [k for k in keys if bad in k]
        if hit: v.append(("ls_" + name, "%s.html localStorage 키 침범: %s" % (name, ",".join(hit[:5]))))
    return v

def record(violations):
    FAILURES.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now().isoformat(timespec="seconds")
    counts = {}
    if FAILURES.is_file():
        for ln in FAILURES.read_text(encoding="utf-8", errors="ignore").splitlines():
            try: counts[json.loads(ln).get("pattern")] = counts.get(json.loads(ln).get("pattern"), 0) + 1
            except Exception: pass
    with FAILURES.open("a", encoding="utf-8") as f:
        for pat, detail in violations:
            counts[pat] = counts.get(pat, 0) + 1
            f.write(json.dumps({"ts": now, "pattern": pat, "detail": detail,
                "five_why": "왜 침범→공유 파일에 상대 도메인 참조 추가→왜 허용→기계 검증 없음→왜 없음→격리 규칙이 문서에만 있음→개선: 본 검증기 rc7 차단+반복 패턴 체크리스트 승격"},
                ensure_ascii=False) + "\n")
    for pat, detail in violations:
        if counts.get(pat, 0) >= 2 and CHECKLIST.is_file():
            line = "- [TB-ISO1 자동승격] 격리 위반 패턴 %s 반복(%d회): %s" % (pat, counts[pat], detail)
            txt = CHECKLIST.read_text(encoding="utf-8", errors="ignore")
            if pat not in txt:
                with CHECKLIST.open("a", encoding="utf-8") as f: f.write("\n" + line + "\n")

def main():
    if os.environ.get("TEXTBOOK_ISO_V1", "1") == "0":
        print("TB_ISO_OFF"); return 0
    v = check()
    if v:
        record(v)
        print("TB_ISO_FAIL rc=7 " + "; ".join("%s:%s" % x for x in v))
        return 7
    print("TB_ISO_OK 4중격리(라우트/앱/데이터/localStorage) 위반 0")
    return 0

if __name__ == "__main__":
    sys.exit(main())
