#!/usr/bin/env python3
import argparse, json, os, sqlite3, sys, time
DB = "/home/fred9303/hot_cache/wrong_answers.db"
def get_db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=15)
    c.execute("CREATE TABLE IF NOT EXISTS wrongs (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, exam TEXT, qno INTEGER, subject TEXT, topic TEXT, note TEXT)")
    return c
def main():
    ap = argparse.ArgumentParser(description="Track exam wrong answers and weak subjects")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--exam", required=True); a.add_argument("--qno", type=int, required=True)
    a.add_argument("--subject", required=True); a.add_argument("--topic", default=""); a.add_argument("--note", default="")
    sub.add_parser("stats")
    args = ap.parse_args()
    # 261220-196: 잘못된 오답이 통계를 오염시키지 않게 쓰기 전에 거부
    if args.cmd == "add":
        args.exam = args.exam.strip(); args.subject = args.subject.strip()
        if args.qno < 1 or not args.exam or not args.subject:
            print(json.dumps({"ok": False, "error": "시험명·과목은 비울 수 없고 문제번호는 1 이상이어야 해요"}, ensure_ascii=False), file=sys.stderr)
            return 2
    if args.cmd == "stats":
        # stats는 읽기만 한다: DB 없음·깨짐을 빈 DB 생성+total 0 성공으로 숨기지 않는다
        if not os.path.exists(DB):
            print(json.dumps({"ok": False, "error": "오답 기록 DB가 없어 통계를 낼 수 없어요"}, ensure_ascii=False), file=sys.stderr)
            return 1
        try:
            c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
            rows = c.execute("SELECT subject, COUNT(*) FROM wrongs GROUP BY subject ORDER BY 2 DESC").fetchall()
            c.close()
        except sqlite3.Error as e:
            print(json.dumps({"ok": False, "error": "오답 기록을 읽지 못했어요: %s" % type(e).__name__}, ensure_ascii=False), file=sys.stderr)
            return 1
        print(json.dumps({"total": sum(r[1] for r in rows), "by_subject": rows}, ensure_ascii=False))
        return 0
    try:
        c = get_db()
        c.execute("INSERT INTO wrongs (ts,exam,qno,subject,topic,note) VALUES (?,?,?,?,?,?)", (time.strftime("%Y-%m-%d %H:%M"), args.exam, args.qno, args.subject, args.topic, args.note))
        c.commit(); c.close()
    except sqlite3.Error as e:
        print(json.dumps({"ok": False, "error": "오답 기록을 저장하지 못했어요: %s" % type(e).__name__}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True}))
    return 0
if __name__ == "__main__": sys.exit(main())
