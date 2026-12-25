#!/usr/bin/env python3
"""news_summary_daily.py — 뉴스 요약 테이블(news_summary)을 실제 수집분으로 채운다.

배경(2026-12-13 키링4 조사): news_summary 테이블은 2026-07-22 이후 5개월간 새 행이
없었다. 코드베이스 전체를 훑어도 이 테이블에 INSERT 하는 코드가 남아 있지 않다
(쓰던 파이프라인이 사라졌고, 화면·브리핑은 raw_news 를 직접 읽어서 아무도 몰랐다).
그래서 이 스크립트가 raw_news 의 실제 제목만으로 일별 요약 행을 만든다.

원칙
- 지어내지 않는다. raw_news 에 있는 제목만 인용한다.
- 멱등(idempotent). 같은 날짜 행이 이미 있으면 건너뛴다. --force 로만 덮어쓴다.
- 기존 행은 지우지 않는다.

사용
  python3 news_summary_daily.py              # 비어 있는 날짜만 채운다
  python3 news_summary_daily.py --days 30    # 최근 30일 범위
  python3 news_summary_daily.py --today      # 오늘 하루만 갱신
"""
import argparse
import os
import sys
from datetime import date, datetime, timedelta

ENV_PATH = "/home/fred9303/.hermes/runtime/config/db5434.env"


def _env(path=None):
    out = {}
    with open(path or ENV_PATH, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def build_summary(cur, day):
    cur.execute("select count(*) from raw_news where (collected_at AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Seoul')::date=%s", (day,))
    _row = cur.fetchone()
    total = _row[0] if _row else 0
    if not total:
        return None
    cur.execute(
        """select title from raw_news
           where (collected_at AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Seoul')::date=%s
             and coalesce(length(btrim(title)),0) >= 12
           order by collected_at desc limit 40""",
        (day,),
    )
    picked = []
    for _r in cur.fetchall() or []:
        title = _r[0] if _r else None
        t = " ".join(title.split()) if isinstance(title, str) else ""
        if t and t not in picked:
            picked.append(t)
        if len(picked) >= 5:
            break
    if not picked:
        # 261220-1308: 빈 요약행을 넣으면 멱등 검사에 걸려 이후 실제 요약을 막는다
        return None
    head = f"📊 {day.isoformat()} 수집 뉴스 요약 ({total}건)"
    return "\n\n".join([head] + [f"{i}. {t[:160]}" for i, t in enumerate(picked, 1)])


def main(argv=None, env_path=None):
    ap = argparse.ArgumentParser()
    def _days(v):
        # 261220-1810B: 거대한 --days로 날짜 계산·DB 조회가 폭주하지 않게 상한을 둔다
        n=int(v)
        if n<1 or n>366: raise argparse.ArgumentTypeError("--days는 1~366 사이여야 합니다")
        return n
    ap.add_argument("--days", type=_days, default=7, help="최근 며칠 범위(기본 7)")
    ap.add_argument("--today", action="store_true", help="오늘 하루만")
    ap.add_argument("--force", action="store_true", help="이미 있는 날짜도 다시 만든다")
    args = ap.parse_args(argv)

    # 261220-1810B: 설정 누락은 traceback이 아니라 설정 오류로 또렷이 실패한다
    try:
        e = _env(env_path)
    except OSError as exc:
        print(f"DB 설정 파일을 읽지 못했어요: {exc}", file=sys.stderr)
        return 2
    missing = [k for k in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD") if not e.get(k)]
    if missing:
        print(f"DB 설정이 빠져 있어요: {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        import psycopg2
    except ImportError:
        print("psycopg2 없음", file=sys.stderr)
        return 2

    # 261220-1842B: 연결 실패도 traceback이 아니라 실패 코드로 알린다
    try:
        conn = psycopg2.connect(host=e["DB_HOST"], port=e["DB_PORT"], dbname=e["DB_NAME"],
                                user=e["DB_USER"], password=e["DB_PASSWORD"])
    except Exception as exc:
        print(f"뉴스 일별요약 DB 연결 실패: {exc}", file=sys.stderr)
        return 1
    try:
        return _run(conn, args)
    except Exception as exc:
        # 261220-1810B: 중간 실패는 되돌리고 연결을 닫아 반쪽 요약을 남기지 않는다
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"뉴스 일별요약 실패: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def _run(conn, args):
    cur = conn.cursor()
    # 261224: DB 세션 TimeZone 이 Etc/UTC 라 raw_news.collected_at 은 UTC 시각(NOW())으로 들어간다.
    # date(collected_at) 은 UTC 날짜라 KST 00:00~09:00 사이 date.today()(KST) 와 어긋나
    # 매시간 '전 기간 수집 0건' rc=1 이 났다. KST 날짜로 바꿔 맞춘다.

    if args.today:
        days = [date.today()]
    else:
        today = date.today()
        days = [today - timedelta(days=i) for i in range(args.days - 1, -1, -1)]

    added = skipped = empty = 0
    for day in days:
        cur.execute("select count(*) from news_summary where date(created_at)=%s", (day,))
        _row = cur.fetchone()
        if _row and _row[0] and not args.force:
            skipped += 1
            continue
        text = build_summary(cur, day)
        if not text:
            if day == date.today():
                skipped += 1  # 261226: 00시대 --today 는 아직 수집 전(0건) — 실패로 보지 않는다
            else:
                empty += 1
            continue
        stamp = datetime.combine(day, datetime.min.time()).replace(hour=23) if day < date.today() else datetime.now()
        if args.force:
            cur.execute("delete from news_summary where date(created_at)=%s", (day,))
        cur.execute("insert into news_summary (summary, created_at) values (%s, %s)", (text, stamp))
        added += 1
    conn.commit()

    cur.execute("select count(*), max(created_at) from news_summary")
    _row = cur.fetchone()
    total, latest = (_row[0], _row[1]) if _row and len(_row) > 1 else (0, None)
    print(f"added={added} skipped={skipped} empty={empty} rows={total} latest={latest}")
    if empty and not added and not skipped:
        print("전 기간 수집 0건: 수집 중단 의심", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
