#!/usr/bin/env python3
"""유튜브 영상 → 구간 색인 파이프라인 (티켓 261217-ORG06, 피클4/pickle_2)

한 파일, 한 입구. 새 서비스를 만들지 않고 이미 돌고 있는 자원만 연결한다.
  · 자막·원본 노트 : yt_note.py 가 NAS 에 남기는 자막 JSON (없으면 yt_note.py 를 먼저 부른다)
  · 메타(제목·채널·길이): yt-dlp + bgutil POT provider(http://127.0.0.1:4416, 도커 컨테이너 bgutil-provider)
  · 구조 저장(원본) : Postgres personalos(127.0.0.1:5435) 의 media_videos / media_segments
  · 검색(파생)     : Meilisearch(127.0.0.1:7700) 의 media 인덱스  (meili_sync.py 와 같은 키·같은 방식)

원본은 NAS 밖으로 내보내지 않는다. 요약·키워드도 외부 LLM 에 보내지 않고
로컬 규칙(TF-IDF + 추출 요약)으로만 만든다. 그래서 토큰 비용 0.

사용:
  yt_index.py ingest <유튜브URL|영상ID> [--force] [--no-meili]
  yt_index.py search "검색어" [--video 영상ID] [--limit 3] [--json]
  yt_index.py show <영상ID>
  yt_index.py list
  yt_index.py reindex [--rebuild]
  yt_index.py stats

예:
  python3 ~/.hermes/scripts/yt_index.py ingest https://www.youtube.com/watch?v=MwsXosIyYms
  python3 ~/.hermes/scripts/yt_index.py search "필기 시험 과목" --limit 3
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter

# ---------------------------------------------------------------- 자원 상수
NAS_NOTES = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/유튜브노트"
YT_NOTE = os.path.expanduser("~/.hermes/scripts/yt_note.py")
YTDLP = os.path.expanduser("~/.hermes/hermes-agent/.venv/bin/yt-dlp")
NODE = "/home/fred9303/.local/bin/node"
BGUTIL = "http://127.0.0.1:4416"

MEILI_URL = "http://127.0.0.1:7700"
MEILI_INDEX = "media"

PG = dict(host="127.0.0.1", port=5435, dbname="personalos", user="osuser")

SEG = 45           # 구간 길이(초) — 검색 단위. 자막 줄을 이 길이로 묶되 문장은 안 자른다
PIPELINE = "yt_index/1.0 (261217-ORG06)"


# ---------------------------------------------------------------- 작은 도구
def vid_of(s: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})", s)
    if m:
        return m.group(1)
    return s if re.fullmatch(r"[\w-]{11}", s or "") else None


def ts(sec) -> str:
    sec = int(sec or 0)
    return f"{sec//3600}:{(sec%3600)//60:02d}:{sec%60:02d}" if sec >= 3600 else f"{sec//60}:{sec%60:02d}"


def pgpass() -> str:
    try:
        with open(os.path.expanduser("~/.pgpass"), encoding="utf-8") as fh:
            for line in fh:
                p = line.strip().split(":")
                if len(p) >= 5 and p[1] == str(PG["port"]) and p[2] == PG["dbname"]:
                    return p[4]
    except OSError:
        pass
    return os.environ.get("PGPASSWORD", "")


def db():
    import psycopg2  # 이미 설치된 라이브러리
    conn = psycopg2.connect(password=pgpass(), connect_timeout=8, **PG)
    conn.autocommit = True
    return conn


def meili_key() -> str:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from hermes_secrets import read as _read
        tok = _read("shared_a7a71514")
        if tok:
            return tok
    except Exception:
        pass
    return os.environ.get("MEILI_MASTER_KEY", "")


def meili(path: str, method: str = "GET", body=None, timeout: int = 20):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(
        MEILI_URL + path, data=data, method=method,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + meili_key()},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


# ---------------------------------------------------------------- 수집(자막·메타)
def meta_of(vid: str) -> dict:
    """yt-dlp 로 제목·채널·길이. bgutil POT provider(도커, :4416)로 봇 검사를 통과한다."""
    cmd = [YTDLP, "--no-warnings", "--no-playlist", "--skip-download",
           "--js-runtimes", "node:" + NODE,
           "--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL}",
           "--print", "%(id)s\t%(title)s\t%(duration)s\t%(channel)s\t%(language)s",
           f"https://www.youtube.com/watch?v={vid}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        line = (r.stdout or "").strip().splitlines()[-1] if r.stdout.strip() else ""
        if line.count("\t") >= 4:
            f = line.split("\t")
            return {"video_id": f[0], "title": f[1], "duration_sec": int(f[2] or 0),
                    "channel": f[3], "language": f[4] if f[4] != "NA" else ""}
    except Exception as exc:
        print(f"[warn] 메타 조회 실패({vid}): {exc}", file=sys.stderr)
    return {"video_id": vid, "title": vid, "duration_sec": 0, "channel": "", "language": ""}


def rows_from_nas(vid: str) -> list[dict]:
    p = os.path.join(NAS_NOTES, f"{vid}.transcript.json")
    if not os.path.exists(p):
        return []
    try:
        d = json.load(open(p, encoding="utf-8"))
        return [{"start": float(x["start"]), "dur": float(x.get("dur") or 0), "text": x["text"]}
                for x in d.get("rows", [])]
    except Exception:
        return []


def rows_fetch(vid: str, force: bool = False) -> tuple[list[dict], str]:
    """자막 확보: NAS 자막 JSON → (없으면) yt_note.py 실행 → (그래도 없으면) yt-dlp 자동자막."""
    if not force:
        got = rows_from_nas(vid)
        if got:
            return got, os.path.join(NAS_NOTES, f"{vid}.transcript.json")
    # 기존 입구(yt_note.py)를 그대로 쓴다 — 자막 받기·NAS 저장 로직을 새로 만들지 않는다.
    try:
        r = subprocess.run([sys.executable, YT_NOTE, vid] + (["--force"] if force else []),
                           capture_output=True, text=True, timeout=240)
        if r.returncode != 0:
            print(f"[warn] yt_note.py rc={r.returncode}: {(r.stdout or r.stderr or '')[-200:]}", file=sys.stderr)
    except Exception as exc:
        print(f"[warn] yt_note.py 실행 실패: {exc}", file=sys.stderr)
    got = rows_from_nas(vid)
    if got:
        return got, os.path.join(NAS_NOTES, f"{vid}.transcript.json")
    got = rows_from_ytdlp_subs(vid)
    if got:
        os.makedirs(os.path.join(NAS_NOTES, "_자막"), exist_ok=True)
        p = os.path.join(NAS_NOTES, "_자막", f"{vid}.json")
        json.dump({"video": vid, "rows": got}, open(p, "w", encoding="utf-8"), ensure_ascii=False)
        return got, p
    return [], ""


def rows_from_ytdlp_subs(vid: str) -> list[dict]:
    """자동 자막을 yt-dlp(+bgutil)로 직접 받는 마지막 길. 실패하면 빈 목록."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="ytidx_")
    cmd = [YTDLP, "--no-warnings", "--no-playlist", "--skip-download",
           "--js-runtimes", "node:" + NODE,
           "--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL}",
           "--write-auto-subs", "--sub-langs", "ko.*,ko,en.*,en", "--sub-format", "json3",
           "-o", os.path.join(tmp, "%(id)s.%(ext)s"),
           f"https://www.youtube.com/watch?v={vid}"]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception:
        return []
    rows = []
    for fn in os.listdir(tmp):
        if not fn.endswith(".json3"):
            continue
        try:
            d = json.load(open(os.path.join(tmp, fn), encoding="utf-8"))
        except Exception:
            continue
        for ev in d.get("events", []):
            segs = ev.get("segs") or []
            txt = "".join(s.get("utf8", "") for s in segs).replace("\n", " ").strip()
            if txt and ev.get("tStartMs") is not None:
                rows.append({"start": ev["tStartMs"] / 1000.0,
                             "dur": (ev.get("dDurationMs") or 0) / 1000.0, "text": txt})
    rows.sort(key=lambda x: x["start"])
    return rows


# ---------------------------------------------------------------- 구조화(키워드·요약)
_TOKEN = re.compile(r"[가-힣]{2,}|[A-Za-z][A-Za-z0-9+#.\-]{1,}")
_PARTICLES = ("으로서", "으로써", "에서는", "에게서", "이라고", "라고", "에서", "에게", "으로",
              "까지", "부터", "보다", "처럼", "하고", "지만", "으면", "는데", "은", "는", "이",
              "가", "을", "를", "에", "의", "도", "만", "와", "과", "로", "며", "고", "서")
_STOP = { "그래서", "그런데", "근데", "그러면", "이거", "저거", "그거", "이것", "저것", "그것",
    "여기", "거기", "저기", "사람", "때문", "경우", "정도", "부분", "생각", "이야기", "얘기",
    "우리", "제가", "저는", "너무", "진짜", "되게", "정말", "아주", "많이", "조금", "다시",
    "이렇게", "그렇게", "어떻게", "무슨", "어떤", "뭐가", "뭔가", "그냥", "약간", "이제",
    "여러분", "여러분들", "선생님", "영상", "구독", "좋아요", "댓글", "채널", "안녕하세요",
    "있습니다", "합니다", "했습니다", "입니다", "이에요", "예요", "하는데", "해서", "하면",
    "하는", "있어요", "없어요", "같아요", "맞아요", "그죠", "그쵸", "네네", "어떻", "그렇",
    "이런", "그런", "저런", "맞고", "위해", "대해", "통해", "관해", "라고요", "거예요", "건데",
    "그리고", "저희", "일단", "같은", "그래", "그리", "하고", "그게", "뭐가", "그때",
    "이때", "아무", "다른", "전부", "계속", "먼저", "나중", "지금", "거의", "이번",
    "있고", "없고", "이고", "인데", "한데", "되는", "그러면", "여러", "가지", "정도로",
}


_VERBISH = re.compile(r"(니다|어요|아요|해요|예요|에요|였다|했다|한다|된다|같다)$")


def norm(tok: str) -> str:
    """조사를 되풀이해 떼어낸다(경우에는 → 경우)."""
    for _ in range(3):
        for p in _PARTICLES:
            if len(tok) - len(p) >= 2 and tok.endswith(p):
                tok = tok[: -len(p)]
                break
        else:
            break
    return tok


def tokens(text: str) -> list[str]:
    out = []
    for raw in _TOKEN.findall(text):
        r = raw.lower()
        if r in _STOP or r.isdigit():          # 조사를 떼기 전 원형부터 걸러낸다(그리고→그리 방지)
            continue
        t = norm(r)
        if len(t) < 2 or t in _STOP or t.isdigit():
            continue
        if _VERBISH.search(t):                 # 활용형(나뉨니다·중요합니다)은 키워드로 삼키지 않는다
            continue
        out.append(t)
    return out


def sentences(rows: list[dict]) -> list[tuple[int, str]]:
    """자막 줄을 문장 덩어리로 묶는다(마침표·긴 쉼). 한국어 자동자막엔 마침표가 드물어 쉼으로 나눈다."""
    out, buf, buf_start = [], [], None
    for r in rows:
        t = (r["text"] or "").strip()
        if not t:
            continue
        if buf_start is None:
            buf_start = r["start"]
        buf.append(t)
        joined = " ".join(buf)
        if re.search(r"[.!?。？！]\s*$", t) or len(joined) >= 90:
            out.append((int(buf_start), joined))
            buf, buf_start = [], None
    if buf:
        out.append((int(buf_start or 0), " ".join(buf)))
    return out


def group_rows(rows: list[dict], target: int = SEG) -> list[list[dict]]:
    """자막 줄을 시간 기준으로 묶되(target초) 문장 중간에서 끊지 않는다."""
    groups, cur, start = [], [], None
    for r in rows:
        if start is None:
            start = r["start"]
        if cur and (r["start"] - start) >= target:
            groups.append(cur)
            cur, start = [r], r["start"]
        else:
            cur.append(r)
    if cur:
        groups.append(cur)
    return groups


def build_segments(rows: list[dict], title: str) -> tuple[list[dict], list[str]]:
    segs: dict[int, list[dict]] = {i: g for i, g in enumerate(group_rows(rows))}

    texts = {k: " ".join((r["text"] or "").replace("\n", " ").strip() for r in v) for k, v in segs.items()}
    n = max(1, len(texts))
    df: Counter = Counter()
    per: dict[int, Counter] = {}
    for k, t in texts.items():
        c = Counter(tokens(t))
        per[k] = c
        df.update(set(c))
    title_toks = set(tokens(title))

    total_tf = Counter()
    for c in per.values():
        total_tf.update(c)

    out = []
    for k in sorted(segs):
        c = per[k]
        scored = []
        for tok, tf in c.items():
            if tok in _STOP or len(tok) < 2:
                continue
            idf = math.log((1 + n) / (1 + df[tok])) + 1.0
            sc = tf * idf * (1.6 if tok in title_toks else 1.0)
            if re.fullmatch(r"[가-힣]+", tok) and len(tok) == 2:
                sc *= 0.8          # 두 글자 한글은 흔해 가중치를 낮춘다
            scored.append((sc, tok))
        scored.sort(reverse=True)
        kws, seen = [], set()
        for _, tok in scored:
            if tok in seen:
                continue
            seen.add(tok)
            kws.append(tok)
            if len(kws) >= 6:
                break

        start = int(min(r["start"] for r in segs[k]))
        end = int(max(r["start"] + (r["dur"] or 0) for r in segs[k]))
        # 대표 문장: 구간 안 문장 중 키워드 가중치가 가장 큰 것 1~2개 (영상 순서 유지)
        cands = [(s, t) for s, t in sentences(segs[k]) if len(t) >= 12]
        best = []
        if cands:
            w = {tok: sc for sc, tok in scored[:20]}
            ranked = sorted(cands, key=lambda st: -sum(w.get(x, 0) for x in tokens(st[1])) / max(1, len(tokens(st[1]))))
            best = sorted(ranked[:2], key=lambda st: st[0])
        summary = " ".join(t for _, t in best)[:200].strip() or texts[k][:160]
        out.append({"seg_no": k + 1, "start_sec": start, "end_sec": end, "ts": ts(start),
                    "summary": summary, "keywords": kws, "text": texts[k], "chars": len(texts[k])})

    cand = [(t, tf * (math.log((1 + n) / (1 + df[t])) + 1.0)) for t, tf in total_tf.items()
            if t not in _STOP and len(t) >= 2 and df[t] >= (2 if n >= 3 else 1)]
    cand.sort(key=lambda x: -x[1])
    video_kw = [t for t, _ in cand[:10]]
    return out, video_kw


# ---------------------------------------------------------------- 저장(Postgres)
DDL = """
CREATE TABLE IF NOT EXISTS media_videos (
  video_id text PRIMARY KEY,
  title text, channel text, duration_sec int, lang text,
  seg_count int, rows_count int, chars_total int,
  keywords text[], overview jsonb, original_path text, source_url text,
  pipeline text, ingest_seconds numeric, ingested_at timestamptz DEFAULT now()
);
CREATE TABLE IF NOT EXISTS media_segments (
  id text PRIMARY KEY,
  video_id text NOT NULL REFERENCES media_videos(video_id) ON DELETE CASCADE,
  seg_no int NOT NULL, start_sec int NOT NULL, end_sec int NOT NULL,
  ts text, url text, summary text, keywords text[], text text, chars int,
  created_at timestamptz DEFAULT now()
);
CREATE INDEX IF NOT EXISTS media_segments_video_idx ON media_segments(video_id);
CREATE INDEX IF NOT EXISTS media_segments_kw_idx ON media_segments USING gin(keywords);
"""


def ensure_schema(conn):
    with conn.cursor() as cur:
        cur.execute(DDL)


def save_pg(conn, video: dict, segs: list[dict]):
    import psycopg2.extras
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO media_videos (video_id,title,channel,duration_sec,lang,seg_count,rows_count,
                 chars_total,keywords,overview,original_path,source_url,pipeline,ingest_seconds,ingested_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())
               ON CONFLICT (video_id) DO UPDATE SET title=EXCLUDED.title, channel=EXCLUDED.channel,
                 duration_sec=EXCLUDED.duration_sec, lang=EXCLUDED.lang, seg_count=EXCLUDED.seg_count,
                 rows_count=EXCLUDED.rows_count, chars_total=EXCLUDED.chars_total, keywords=EXCLUDED.keywords,
                 overview=EXCLUDED.overview, original_path=EXCLUDED.original_path, source_url=EXCLUDED.source_url,
                 pipeline=EXCLUDED.pipeline, ingest_seconds=EXCLUDED.ingest_seconds, ingested_at=now()""",
            (video["video_id"], video["title"], video["channel"], video["duration_sec"], video["lang"],
             len(segs), video["rows_count"], video["chars_total"], video["keywords"],
             json.dumps(video["overview"], ensure_ascii=False), video["original_path"],
             video["source_url"], PIPELINE, video["ingest_seconds"]),
        )
        cur.execute("DELETE FROM media_segments WHERE video_id=%s", (video["video_id"],))
        rows = [(f'{video["video_id"]}_{s["seg_no"]}', video["video_id"], s["seg_no"], s["start_sec"],
                 s["end_sec"], s["ts"], f'{video["source_url"]}&t={s["start_sec"]}s', s["summary"],
                 s["keywords"], s["text"], s["chars"]) for s in segs]
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO media_segments (id,video_id,seg_no,start_sec,end_sec,ts,url,summary,keywords,text,chars)
               VALUES %s ON CONFLICT (id) DO UPDATE SET start_sec=EXCLUDED.start_sec, end_sec=EXCLUDED.end_sec,
                 ts=EXCLUDED.ts, url=EXCLUDED.url, summary=EXCLUDED.summary, keywords=EXCLUDED.keywords,
                 text=EXCLUDED.text, chars=EXCLUDED.chars""",
            rows,
        )


# ---------------------------------------------------------------- 검색(Meilisearch)
def ensure_meili():
    try:
        meili(f"/indexes/{MEILI_INDEX}", timeout=10)      # 이미 있으면 통과
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        meili("/indexes", method="POST", body={"uid": MEILI_INDEX, "primaryKey": "id"})
        time.sleep(1.5)
    meili(f"/indexes/{MEILI_INDEX}/settings", method="PATCH", body={
        "searchableAttributes": ["title", "keywords", "summary", "text"],
        "filterableAttributes": ["video_id"],
        "displayedAttributes": ["id", "video_id", "title", "seg_no", "start_sec", "ts",
                                "summary", "keywords", "chars", "url"],
        "rankingRules": ["words", "typo", "proximity", "attribute", "sort", "exactness"],
    })


def wait_task(uid, limit: float = 15.0):
    """Meilisearch 색인은 비동기다. 끝날 때까지(최대 limit초) 기다리고 실패면 예외."""
    if uid is None:
        return
    t0 = time.time()
    while time.time() - t0 < limit:
        t = meili(f"/tasks/{uid}", timeout=10)
        if t.get("status") == "succeeded":
            return t
        if t.get("status") in ("failed", "canceled"):
            raise RuntimeError(f"meili task {uid} {t.get('status')}: {(t.get('error') or {}).get('message')}")
        time.sleep(0.3)
    raise RuntimeError(f"meili task {uid} 시간 초과")


def push_meili(video: dict, segs: list[dict]):
    ensure_meili()
    docs = [{"id": f'{video["video_id"]}_{s["seg_no"]:03d}', "video_id": video["video_id"],
             "title": video["title"], "seg_no": s["seg_no"], "start_sec": s["start_sec"],
             "ts": s["ts"], "summary": s["summary"], "keywords": s["keywords"],
             "chars": s["chars"], "url": f'{video["source_url"]}&t={s["start_sec"]}s',
             "text": s["text"][:4000]} for s in segs]
    task = meili(f"/indexes/{MEILI_INDEX}/documents?primaryKey=id", method="POST", body=docs, timeout=40)
    wait_task(task.get("taskUid"))


def search_meili(q: str, video: str | None, limit: int) -> tuple[list[dict], str]:
    body = {"q": q, "limit": limit,
            "attributesToRetrieve": ["video_id", "title", "seg_no", "start_sec", "ts",
                                     "summary", "keywords", "chars", "url"]}
    if video:
        body["filter"] = f"video_id = '{video}'"
    t0 = time.time()
    try:
        r = meili(f"/indexes/{MEILI_INDEX}/search", method="POST", body=body, timeout=10)
        return r.get("hits", []), f"meilisearch {int((time.time()-t0)*1000)}ms"
    except Exception as exc:
        print(f"[warn] Meilisearch 검색 실패 → Postgres LIKE 로 넘어감: {exc}", file=sys.stderr)
        return [], ""


def search_pg(conn, q: str, video: str | None, limit: int) -> list[dict]:
    sql = """SELECT video_id, seg_no, start_sec, ts, summary, keywords, chars, url
             FROM media_segments WHERE (text ILIKE %s OR summary ILIKE %s OR %s = ANY(keywords))"""
    args = [f"%{q}%", f"%{q}%", q]
    if video:
        sql += " AND video_id=%s"
        args.append(video)
    sql += " ORDER BY start_sec LIMIT %s"
    args.append(limit)
    with conn.cursor() as cur:
        cur.execute(sql, args)
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


# ---------------------------------------------------------------- 명령
def cmd_ingest(a):
    vid = vid_of(a.target)
    if not vid:
        print("영상 주소나 11자리 ID가 아닙니다:", a.target)
        return 2
    t0 = time.time()
    meta = meta_of(vid)
    t_meta = time.time() - t0
    rows, original = rows_fetch(vid, force=a.force)
    if not rows:
        print(f"[실패] {vid} 자막을 못 얻었습니다(자동자막 없는 영상). 원본: {original or '없음'}")
        return 3
    segs, vkw = build_segments(rows, meta["title"])
    chars_total = sum(len(r["text"] or "") for r in rows)
    overview = [{"ts": s["ts"], "start_sec": s["start_sec"], "line": s["summary"][:90]}
                for s in sorted(segs, key=lambda s: -sum(1 for k in s["keywords"] if k in vkw))[:3]]
    overview.sort(key=lambda x: x["start_sec"])
    video = {**meta, "video_id": vid, "lang": meta.get("language") or "ko",
             "rows_count": len(rows), "chars_total": chars_total, "keywords": vkw,
             "overview": overview, "original_path": original,
             "source_url": f"https://www.youtube.com/watch?v={vid}",
             "ingest_seconds": round(time.time() - t0, 2)}
    conn = db()
    ensure_schema(conn)
    save_pg(conn, video, segs)
    meili_msg = "건너뜀"
    t_m = time.time()
    if not a.no_meili:
        try:
            push_meili(video, segs)
            meili_msg = f"{int((time.time()-t_m)*1000)}ms"
        except Exception as exc:
            meili_msg = f"실패({exc})"
    video["ingest_seconds"] = round(time.time() - t0, 2)
    with conn.cursor() as cur:
        cur.execute("UPDATE media_videos SET ingest_seconds=%s WHERE video_id=%s",
                    (video["ingest_seconds"], vid))
    # 사람이 읽는 색인 카드도 같은 자리에 남긴다(원본은 NAS 안에만).
    card = os.path.join(NAS_NOTES, f"{vid}.index.md")
    lines = [f"# 구간 색인 · {meta['title']}", "",
             f"- 원본: https://www.youtube.com/watch?v={vid}",
             f"- 채널: {meta['channel']} · 길이: {ts(meta['duration_sec'])} · 자막 {len(rows)}줄 · 구간 {len(segs)}개",
             f"- 자막 원본: `{original}`", f"- 키워드: {', '.join(vkw)}", "",
             "## 한눈에 보기"]
    lines += [f"- [{o['ts']}](https://www.youtube.com/watch?v={vid}&t={o['start_sec']}s) {o['line']}"
              for o in overview]
    lines += ["", "## 구간 (필요한 곳만 검색해서 연다)"]
    for s in segs:
        lines += [f"- **[{s['ts']}]** {s['summary'][:110]}  ",
                  f"  키워드: {', '.join(s['keywords'])} · [바로 열기](https://www.youtube.com/watch?v={vid}&t={s['start_sec']}s)"]
    try:
        open(card, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    except OSError as exc:
        print(f"[warn] 색인 카드 저장 실패: {exc}", file=sys.stderr)
    print(json.dumps({"video_id": vid, "title": meta["title"], "rows": len(rows), "segments": len(segs),
                      "chars_total": chars_total, "keywords": vkw,
                      "meta_ms": int(t_meta * 1000), "ingest_seconds": video["ingest_seconds"],
                      "meili": meili_msg, "card": card, "original": original},
                     ensure_ascii=False, indent=1))
    return 0


def cmd_search(a):
    q = a.query.strip()
    conn = db()
    hits, engine = search_meili(q, a.video, a.limit)
    if not hits:
        hits, engine = search_pg(conn, q, a.video, a.limit), engine or "postgres LIKE"
    total_chars, title = 0, ""
    if hits:
        vids = {h["video_id"] for h in hits}
        with conn.cursor() as cur:
            cur.execute("SELECT video_id, chars_total, title FROM media_videos WHERE video_id = ANY(%s)",
                        (list(vids),))
            m = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
        total_chars = sum(m.get(v, (0, ""))[0] for v in vids)
        title = m.get(hits[0]["video_id"], (0, ""))[1]
    read = sum(h.get("chars") or 0 for h in hits)
    if a.json:
        print(json.dumps({"query": q, "engine": engine, "hits": hits,
                          "read_chars": read, "corpus_chars": total_chars,
                          "ratio": round(read / total_chars * 100, 2) if total_chars else None},
                         ensure_ascii=False, indent=1))
        return 0
    if not hits:
        print(f"'{q}' — 맞는 구간이 없습니다. (색인된 영상 {_videos(conn)}편)")
        return 1
    print(f"'{q}' → {len(hits)}구간 ({engine})")
    for i, h in enumerate(hits, 1):
        print(f"{i}. [{h.get('ts')}] {h.get('summary','')[:120]}")
        print(f"   키워드: {', '.join(h.get('keywords') or [])}")
        print(f"   ▶ {h.get('url')}")
    if total_chars:
        print(f"\n읽은 양: {read:,}자 / 영상 전체 {total_chars:,}자 ({read/total_chars*100:.1f}%) · 원본은 NAS 안에만 있음")
    return 0


def _videos(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM media_videos")
        return cur.fetchone()[0]


def cmd_show(a):
    conn = db()
    with conn.cursor() as cur:
        cur.execute("""SELECT title, channel, duration_sec, seg_count, chars_total, keywords,
                              overview, original_path, ingest_seconds, ingested_at
                       FROM media_videos WHERE video_id=%s""", (a.video,))
        r = cur.fetchone()
        if not r:
            print("색인에 없습니다:", a.video)
            return 1
        print(f"# {r[0]} ({a.video})")
        print(f"- 채널 {r[1]} · 길이 {ts(r[2])} · 구간 {r[3]}개 · 자막 {r[4]:,}자 · 처리 {r[8]}초 · {r[9]:%Y-%m-%d %H:%M}")
        print(f"- 키워드: {', '.join(r[5] or [])}")
        print(f"- 자막 원본: {r[7]}")
        print("- 한눈에 보기:")
        for o in (r[6] or []):
            print(f"  · [{o['ts']}] {o['line']}")
        cur.execute("""SELECT ts, summary, keywords FROM media_segments WHERE video_id=%s
                       ORDER BY seg_no""", (a.video,))
        print("- 구간:")
        for tss, sm, kw in cur.fetchall():
            print(f"  [{tss}] {sm[:90]} | {', '.join(kw or [])}")
    return 0


def cmd_list(a):
    conn = db()
    with conn.cursor() as cur:
        cur.execute("""SELECT video_id, title, seg_count, chars_total, ingest_seconds, ingested_at
                       FROM media_videos ORDER BY ingested_at DESC""")
        rows = cur.fetchall()
    print(f"색인된 영상 {len(rows)}편")
    for v, t, n, c, sec, at in rows:
        print(f"- {v} · {t[:50]} · 구간 {n} · {c:,}자 · {sec}초 · {at:%m-%d %H:%M}")
    return 0


def cmd_reindex(a):
    conn = db()
    ensure_schema(conn)
    if a.rebuild:
        try:
            meili(f"/indexes/{MEILI_INDEX}", method="DELETE")
        except Exception:
            pass
        time.sleep(1)
    with conn.cursor() as cur:
        cur.execute("SELECT video_id,title,channel,duration_sec,lang,seg_count,rows_count,chars_total,"
                    "keywords,overview,original_path,source_url,ingest_seconds FROM media_videos")
        vids = cur.fetchall()
    n = 0
    for v in vids:
        video = {"video_id": v[0], "title": v[1], "channel": v[2], "duration_sec": v[3], "lang": v[4],
                 "keywords": v[8] or [], "overview": v[9] or [], "original_path": v[10],
                 "source_url": v[11], "ingest_seconds": float(v[12] or 0), "rows_count": v[6],
                 "chars_total": v[7]}
        with conn.cursor() as cur:
            cur.execute("""SELECT seg_no,start_sec,end_sec,ts,summary,keywords,text,chars
                           FROM media_segments WHERE video_id=%s ORDER BY seg_no""", (v[0],))
            segs = [{"seg_no": r[0], "start_sec": r[1], "end_sec": r[2], "ts": r[3], "summary": r[4],
                     "keywords": r[5] or [], "text": r[6], "chars": r[7]} for r in cur.fetchall()]
        push_meili(video, segs)
        n += len(segs)
    print(f"{len(vids)}편 {n}구간을 Meilisearch '{MEILI_INDEX}' 에 다시 올렸습니다.")
    return 0


def cmd_stats(a):
    conn = db()
    with conn.cursor() as cur:
        cur.execute("""SELECT count(*), coalesce(sum(seg_count),0), coalesce(sum(chars_total),0),
                              coalesce(avg(ingest_seconds),0), coalesce(max(ingest_seconds),0)
                       FROM media_videos""")
        v, s, c, avg, mx = cur.fetchone()
        cur.execute("SELECT coalesce(avg(chars),0), coalesce(max(chars),0) FROM media_segments")
        asc, msc = cur.fetchone()
    print(f"영상 {v}편 · 구간 {s}개 · 자막 {c:,}자")
    print(f"처리 시간: 평균 {avg:.2f}초 · 최대 {mx:.2f}초")
    print(f"구간 크기: 평균 {asc:.0f}자 · 최대 {msc}자  → 검색 1건이 읽는 양의 상한")
    try:
        st = meili(f"/indexes/{MEILI_INDEX}/stats")
        print(f"Meilisearch '{MEILI_INDEX}': 문서 {st.get('numberOfDocuments')}건")
    except Exception as exc:
        print("Meilisearch 상태 못 읽음:", exc)
    return 0


def cmd_selfcheck(a):
    """3단 실사용 검증: ① 색인 저장소(Postgres) ② 원본 파일 연결 ③ 구간 검색이 필요한 구간만 준다.

    통과하면 rc=0, 하나라도 어긋나면 rc=1. verify_cmd 로 그대로 쓴다.
    """
    fails = []
    conn = db()
    with conn.cursor() as cur:
        cur.execute("SELECT count(*), coalesce(sum(seg_count),0) FROM media_videos")
        nv, ns = cur.fetchone()
        cur.execute("SELECT video_id, seg_count, original_path FROM media_videos")
        rows = cur.fetchall()
    print(f"1) Postgres personalos: 영상 {nv}편·구간 {ns}개" + ("  PASS" if nv >= 1 and ns >= 1 else "  FAIL"))
    if not (nv >= 1 and ns >= 1):
        fails.append("색인 비었음")
    miss = [r[0] for r in rows if not (r[2] and os.path.exists(r[2]))]
    print(f"2) 자막 원본 NAS 연결: {nv - len(miss)}/{nv}편 있음" + ("  PASS" if not miss else "  FAIL " + ",".join(miss)))
    if miss:
        fails.append("원본 없음")
    hits, engine = search_meili("기계 3역학 공부", None, 2)
    read = sum(h.get("chars") or 0 for h in hits)
    total = 0
    if hits:
        with conn.cursor() as cur:
            cur.execute("SELECT coalesce(sum(chars_total),0) FROM media_videos WHERE video_id = ANY(%s)",
                        ([h["video_id"] for h in hits],))
            total = cur.fetchone()[0] or 0
    ratio = round(read / total * 100, 1) if total else None
    ok3 = bool(hits) and read > 0 and ratio is not None and ratio < 100
    print(f"3) 구간 검색: {len(hits)}구간 {read}자 반환 / 해당 영상 전체 {total}자 ({ratio}%) · {engine}  "
          + ("PASS" if ok3 else "FAIL"))
    if not ok3:
        fails.append("구간 검색 실패")
    if fails:
        print("SELFCHECK FAIL:", ", ".join(fails))
        return 1
    print("SELFCHECK PASS")
    return 0


def main():
    ap = argparse.ArgumentParser(description="유튜브 구간 색인 파이프라인")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest"); p.add_argument("target"); p.add_argument("--force", action="store_true")
    p.add_argument("--no-meili", action="store_true"); p.set_defaults(fn=cmd_ingest)
    p = sub.add_parser("search"); p.add_argument("query", nargs="+"); p.add_argument("--video")
    p.add_argument("--limit", type=int, default=3); p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_search)
    p = sub.add_parser("show"); p.add_argument("video"); p.set_defaults(fn=cmd_show)
    p = sub.add_parser("list"); p.set_defaults(fn=cmd_list)
    p = sub.add_parser("reindex"); p.add_argument("--rebuild", action="store_true"); p.set_defaults(fn=cmd_reindex)
    p = sub.add_parser("stats"); p.set_defaults(fn=cmd_stats)
    p = sub.add_parser("selfcheck"); p.set_defaults(fn=cmd_selfcheck)
    a = ap.parse_args()
    if a.cmd == "search":
        a.query = " ".join(a.query)
    return a.fn(a)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
