#!/usr/bin/env python3
import sys
import argparse, datetime, json, re, urllib.parse, urllib.request
LAWS = ["철도안전법", "도시철도법", "지방공기업법", "철도산업발전기본법"]

def _valid_dates(html, today=None):
    """실제 달력에 있는 날짜만 남긴다. 연도는 올해 기준으로 넓게 본다 (261220-1132)."""
    base = (today or datetime.date.today()).year
    out = []
    for m in re.finditer(r"(20\d{2})\.\s*(\d{1,2})\.\s*(\d{1,2})", html):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            datetime.date(y, mo, d)
        except ValueError:
            continue
        if not (base - 3 <= y <= base + 1):
            continue
        out.append(m.group(0))
    return out

def main():
    ap = argparse.ArgumentParser(description="Check Korean law latest dates on law.go.kr")
    ap.add_argument("--law", default="")
    args = ap.parse_args()
    res = []
    for name in ([args.law] if args.law else LAWS):
        url = "https://www.law.go.kr/lsSc.do?menuId=1&subMenuId=15&query=" + urllib.parse.quote(name)
        try:
            html = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"}), timeout=10).read().decode("utf-8", errors="ignore")
            res.append({"law": name, "dates_seen": _valid_dates(html)[:4]})
        except Exception as e:
            res.append({"law": name, "error": str(e)})
    print(json.dumps(res, ensure_ascii=False, indent=2))
    # 261220-951: 조회 실패·날짜 없음은 성공 종료로 숨기지 않는다
    if any(("error" in r) or not r.get("dates_seen") for r in res):
        return 1
    return 0
if __name__ == "__main__": sys.exit(main())
