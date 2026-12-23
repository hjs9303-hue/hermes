#!/usr/bin/env python3
"""261223-LIB-4TB-NOVEL-COMIC verify — 서가 카탈로그(seoga_catalog.db) 도메인 하드 분리 확인.

읽기 전용. 4TB 지우/텍본 -> novel, 만화나 소설 -> comic 편입 수, WAL, invest 0건,
공부앱/투자 색인 DB 에 두 폴더 경로 0건(혼입 0)을 본다.
"""
import os, sqlite3, sys

DB = os.path.expanduser("~/.hermes/data/seoga_catalog.db")
if not os.path.isfile(DB):
    print("seoga_catalog.db 없음:", DB); sys.exit(1)

c = sqlite3.connect(DB, timeout=20)
jm = c.execute("PRAGMA journal_mode").fetchone()[0]
counts = dict(c.execute("SELECT domain, COUNT(*) FROM catalog GROUP BY domain").fetchall())
invest = counts.get("invest", 0)
bad = c.execute("SELECT COUNT(*) FROM catalog WHERE path LIKE '%/인우%' OR lower(path) LIKE '%/flag%'").fetchone()[0]
novel_ok = counts.get("novel", 0) >= 79
comic_ok = counts.get("comic", 0) >= 24282

# 혼입 0: 공부앱·투자 색인 DB 에 두 폴더 경로가 없어야 한다
other = [
    "/home/fred9303/.hermes/data/nvme_fts_index.db",
    "/home/fred9303/.hermes/private/invest-library/study_jiwoo.db",
    "/home/fred9303/.hermes/hot_cache/study_jiwoo.db",
]
leak = 0
for db in other:
    if not os.path.isfile(db):
        continue
    try:
        cc = sqlite3.connect(db, timeout=10)
        tabs = [r[0] for r in cc.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for t in tabs:
            cols = [r[1] for r in cc.execute('PRAGMA table_info("%s")' % t)]
            for col in cols:
                for p in ("지우/텍본", "만화나 소설"):
                    try:
                        leak += cc.execute('SELECT COUNT(*) FROM "%s" WHERE CAST("%s" AS TEXT) LIKE ?' % (t, col), ("%" + p + "%",)).fetchone()[0]
                    except Exception:
                        pass
        cc.close()
    except Exception:
        pass

print("journal_mode=%s counts=%s invest=%d badpath=%d leak=%d" % (jm, counts, invest, bad, leak))
ok = (jm.lower() == "wal") and novel_ok and comic_ok and invest == 0 and bad == 0 and leak == 0
print("SE0GA_CATALOG_OK" if ok else "SE0GA_CATALOG_FAIL")
sys.exit(0 if ok else 1)
