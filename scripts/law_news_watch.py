#!/usr/bin/env python3
import json, os, sqlite3, sys
def main(db_paths=None):
    kws = ["부산교통공사", "철도안전법", "도시철도법", "철도산업발전기본법", "운전직"]
    found = []
    errors = []
    for dbp in (db_paths if db_paths is not None else ["/opt/stacks/investment-os/data/news.db", "/home/fred9303/.hermes/data/news.db"]):
        if os.path.exists(dbp):
            try:
                con = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=15)
                tbls = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                con.close()
                if not tbls:
                    errors.append({"db": dbp, "error": "표 없음"})
                else:
                    found.append({"db": dbp, "tables": tbls[:5]})
            except sqlite3.Error as e:
                errors.append({"db": dbp, "error": str(e)})
    # 261220-998: DB가 다 없거나 깨지면 ok:true 성공으로 숨기지 않는다
    ok = bool(found) and not errors
    print(json.dumps({"ok": ok, "keywords": kws, "dbs": found, "errors": errors}, ensure_ascii=False))
    return 0 if ok else 1
if __name__ == "__main__":
    # 261220-392: 도움말/오타 인자에도 뉴스 DB 조회이 돌지 않게 (호출처는 무인자)
    _args = sys.argv[1:]
    _usage = "사용법: law_news_watch.py  (무인자만 법령·뉴스 감시자 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    raise SystemExit(main())
