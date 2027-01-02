#!/usr/bin/env python3
"""유튜브 대본 99편 3줄 핵심 카드 + 태그 일괄 압축 (0토큰, 261223-BATCH-YT-99CARDS).

입력: ~/.hermes/data/yt_captures/INGEST1_digest.json (+ 각 영상 transcript.json)
출력:
  - ~/.hermes/services/runtime/dashboard/static/data/yt_3line_cards.json
  - ~/.hermes/data/research.db 의 research_fts (src_table='yt_3line_cards')
외부 LLM 호출 없음 — 문장 추출(휴리스틱) + 키워드 태그.
"""
import json, os, re, sqlite3, sys
from pathlib import Path

H = Path.home() / ".hermes"
SRC = Path(os.environ.get("YT_CARDS_SRC") or (H / "data/yt_captures/INGEST1_digest.json"))
OUT = H / "services/runtime/dashboard/static/data/yt_3line_cards.json"
DB = H / "data/research.db"

TOPIC_PATTERNS = [
    ("코레일", r"코레일|KORAIL|한국철도"),
    ("부산교통공사", r"부산교통공사|Busan Transportation"),
    ("부산도시철도", r"부산도시철도|부산메트로|Busan Metro"),
    ("가스안전공사", r"가스\s*안전공사|Korea Gas Safety"),
    ("철도", r"철도"),
    ("면접", r"면접|interview"),
    ("기출", r"기출|past question|exam problem"),
    ("법령", r"법령|법률|시행령|조문"),
    ("열역학", r"열역학|thermodynamics"),
    ("기계", r"기계"),
    ("전기", r"전기"),
    ("발전소", r"발전소|발전"),
    ("안전", r"안전"),
    ("채용", r"채용|recruit|공채"),
]

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|(?<=[다요])\s+(?=[가-힣A-Za-z])")


def transcript_text(it):
    p = Path(it.get("dir") or "") / (str(it.get("video_id") or "") + ".transcript.json")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        segs = d.get("segments") or d.get("rows") or []
        txt = " ".join(str(s.get("text") or "").strip() for s in segs if s.get("text"))
        if txt.strip():
            return re.sub(r"\s+", " ", txt).strip()
    except Exception:
        pass
    return re.sub(r"\s+", " ", str(it.get("lead") or "")).strip()


def topic_tags(it):
    blob = (str(it.get("title") or "") + " " + str(it.get("lead") or "")).lower()
    tags = []
    for name, pat in TOPIC_PATTERNS:
        if re.search(pat, blob, re.I):
            tags.append(name)
    kw = it.get("keyword_hits") or {}
    for k, _ in sorted(kw.items(), key=lambda kv: -kv[1])[:4]:
        if k not in tags:
            tags.append(k)
    return tags[:6]


def pick_3lines(text, kw):
    text = re.sub(r"\[[^\]]{0,20}\]", " ", text)
    sents = [s.strip(" ,") for s in SENT_SPLIT.split(text) if 20 <= len(s.strip()) <= 220]
    if not sents:
        sents = [text[:180]] if text else []
    kws = [k for k, _ in sorted((kw or {}).items(), key=lambda kv: -kv[1])[:5]]
    seen = set()
    uniq = []
    for s in sents:
        key = s[:40]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(s)
    def sc(s):
        return sum(s.count(k) for k in kws) * 3 + min(len(s), 120) / 60.0
    top = sorted(range(len(uniq)), key=lambda i: -sc(uniq[i]))[:3]
    top = sorted(top)
    lines = [uniq[i][:150] for i in top]
    # 261226 keyring_4: uniq 가 3개 미만이면(짧은 자막) while 이 영원히 돌아 60초 타임아웃.
    # 남은 문장을 한 바퀴만 돌고 빠진다.
    for i in range(len(uniq)):
        if len(lines) >= 3:
            break
        if i not in top:
            lines.append(uniq[i][:150])
    return lines[:3]


def build():
    d = json.loads(SRC.read_text(encoding="utf-8"))
    items = d.get("items") or []
    cards = []
    for it in items:
        txt = transcript_text(it)
        lines = pick_3lines(txt, it.get("keyword_hits"))
        if not lines:
            t = re.sub(r"\s+", " ", str(it.get("title") or "")).strip()
            lines = [t[:150] + " (자막 미수집 — 제목 기준)" if t and t != "NA" else "제목·자막 없음 — 수집 실패 영상"]
        cards.append({
            "video_id": it.get("video_id"),
            "title": (it.get("title") or "")[:120],
            "tags": topic_tags(it),
            "lines": lines,
            "segments": it.get("segments", 0),
            "has_transcript": bool(txt),
            "url": "https://www.youtube.com/watch?v=" + str(it.get("video_id") or ""),
        })
    out = {
        "ok": True,
        "generated_at": __import__("time").strftime("%Y-%m-%d %H:%M"),
        "source": str(SRC),
        "count": len(cards),
        "cards": cards,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, OUT)
    # research.db research_fts 적재 (잠금 시 재시도; 실패해도 카드 JSON 은 남는다)
    import time
    n = -1
    for _ in range(8):
        try:
            con = sqlite3.connect(str(DB), timeout=20)
            con.execute("PRAGMA busy_timeout=20000")
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM research_fts WHERE src_table='yt_3line_cards'")
            for i, c in enumerate(cards):
                body = " | ".join(c["lines"]) + " [" + ",".join(c["tags"]) + "]"
                con.execute("INSERT INTO research_fts(src_table, row_id, title, body) VALUES ('yt_3line_cards', ?, ?, ?)",
                            (str(i), c["title"], body))
            con.commit()
            n = con.execute("SELECT count(*) FROM research_fts WHERE src_table='yt_3line_cards'").fetchone()[0]
            con.close()
            break
        except sqlite3.OperationalError:
            try:
                con.close()
            except Exception:
                pass
            time.sleep(5)
    print("cards=%d fts=%d out=%s bytes=%d" % (len(cards), n, OUT, OUT.stat().st_size))
    return 0


if __name__ == "__main__":
    sys.exit(build())
