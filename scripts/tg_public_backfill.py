#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tg_public_backfill.py — 텔레그램 공개 채널 t.me/s/<handle> 0원 백필/증분 수집기.

- READ_ONLY (읽기 전용 수집) · 자동매매 없음 · 외부 전송 없음
- TG_PUBLIC_BACKFILL_V1=0 이면 즉시 OFF(아무것도 안 함, rc 0)
- 저장: ~/.hermes/data/tg_public/tg_public.sqlite3 (+ tg_public_messages.jsonl)
- 레지스트리: ~/.hermes/data/tg_public/tg_public_channels.json
- 분류표: <NAS 공유>/조사지도/텔레그램_채널_백필가능표.md  (--build-table)

사용:
  tg_public_backfill.py --build-table [--probe]   # 분류표·레지스트리 갱신
  tg_public_backfill.py --collect [--handles a,b] [--pages 2]
  tg_public_backfill.py --backfill <handle> [--pages 5]
  tg_public_backfill.py --status
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request

HOME = os.path.expanduser("~")
ROOT = os.path.join(HOME, ".hermes", "data", "tg_public")
DB_PATH = os.path.join(ROOT, "tg_public.sqlite3")
JSONL_PATH = os.path.join(ROOT, "tg_public_messages.jsonl")
REG_PATH = os.path.join(HOME, ".hermes", "data", "tg_public_channels.json")
TABLE_PATH = ("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/"
              "텔레그램_채널_백필가능표.md")
SRC_65 = "/mnt/nas_10tb/hermes/컴퓨터자료 올림/텔레그램 방 65개 감시.txt"
SRC_HTML = "/mnt/nas_10tb/hermes/02_투자_자산/투자자료/01_원본_자료/텔레그램_채널"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
DELAY = float(os.environ.get("TG_PUBLIC_DELAY", "1.6"))
TIMEOUT = 25
MAX_PAGES = 30

ENABLED = os.environ.get("TG_PUBLIC_BACKFILL_V1", "1").strip() != "0"


def _now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- 분류표 원천
def parse_65(path=SRC_65):
    """'텔레그램 방 65개 감시.txt' 표 → [{id, username, name, kind}]"""
    out = []
    try:
        raw = open(path, "rb").read()
        try:
            t = raw.decode("utf-8")
        except UnicodeDecodeError:
            t = raw.decode("cp949", "ignore")
    except OSError:
        return out
    for line in t.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 4 or not cells[0].isdigit():
            continue
        cid, uname, name = cells[1], cells[2], cells[3]
        if uname in ("-", ""):
            continue
        out.append({"id": cid, "username": uname.lstrip("@"), "name": name})
    return out


def parse_html_exports(path=SRC_HTML):
    """HTML 내보내기 폴더 39개 → [{folder, has_messages}]"""
    res = []
    try:
        for n in sorted(os.listdir(path)):
            p = os.path.join(path, n)
            if not os.path.isdir(p):
                continue
            msgs = [f for f in os.listdir(p) if re.match(r"messages\d*\.html$", f)]
            res.append({"folder": n, "html_files": len(msgs)})
    except OSError:
        pass
    return res


# ---------------------------------------------------------------- t.me/s 파서
def fetch(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "ko,en;q=0.8",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # noqa
        return 0, "ERR:%s" % type(e).__name__


def _strip_tags(frag):
    frag = re.sub(r"<br\s*/?>", "\n", frag)
    frag = re.sub(r"</?(?:a|b|i|em|strong|span|div|p)[^>]*>", "", frag)
    frag = re.sub(r"<[^>]+>", "", frag)
    return html.unescape(frag).strip()


MSG_RE = re.compile(
    r'data-post="([^"/]+)/(\d+)".*?'
    r'(?:<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>)?'
    r'.*?<time datetime="([^"]+)"',
    re.S)


def parse_page(html_text):
    """t.me/s/<handle> HTML → [{msg_id, date, text, url}] (오름차순 id)"""
    msgs = []
    chunks = re.split(r'(?=<div class="tgme_widget_message[ "])', html_text)
    for ch in chunks:
        m = re.search(r'data-post="([^"/]+)/(\d+)"', ch)
        if not m:
            continue
        handle, mid = m.group(1), int(m.group(2))
        tm = re.search(r'<time datetime="([^"]+)"', ch)
        txt = ""
        mt = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', ch, re.S)
        if mt:
            txt = _strip_tags(mt.group(1))
        msgs.append({"handle": handle, "msg_id": mid,
                     "date": tm.group(1) if tm else "",
                     "text": txt, "url": "https://t.me/%s/%d" % (handle, mid)})
    seen = {}
    for x in msgs:
        seen[x["msg_id"]] = x
    return [seen[k] for k in sorted(seen)]


def probe(handle):
    """공개 여부 실측 → dict(status, ok, n_msgs, last_date)"""
    st, body = fetch("https://t.me/s/%s" % handle)
    n = body.count("tgme_widget_message_wrap") if body else 0
    msgs = parse_page(body) if body else []
    last = msgs[-1]["date"] if msgs else ""
    return {"status": st, "ok": bool(st == 200 and n > 0), "n_msgs": len(msgs),
            "last_date": last}


# ---------------------------------------------------------------- 저장
def db():
    os.makedirs(ROOT, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.execute("""CREATE TABLE IF NOT EXISTS messages(
        handle TEXT, msg_id INTEGER, date TEXT, text TEXT, url TEXT,
        fetched_at TEXT, PRIMARY KEY(handle, msg_id))""")
    con.execute("CREATE INDEX IF NOT EXISTS ix_msg_date ON messages(handle, date)")
    return con


def save(con, msgs):
    new = 0
    for m in msgs:
        cur = con.execute(
            "INSERT OR IGNORE INTO messages(handle,msg_id,date,text,url,fetched_at) "
            "VALUES(?,?,?,?,?,?)",
            (m["handle"], m["msg_id"], m["date"], m["text"], m["url"], _now()))
        if cur.rowcount:
            new += 1
            with open(JSONL_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
    con.commit()
    return new


def load_registry():
    try:
        return json.load(open(REG_PATH, encoding="utf-8"))
    except Exception:
        return {"channels": []}


def public_handles():
    reg = load_registry()
    hs = [c["username"] for c in reg.get("channels", [])
          if c.get("public") and c.get("username")]
    if not hs:
        hs = [c["username"] for c in parse_65()]
    return hs


# ---------------------------------------------------------------- 수집
def collect_handle(handle, pages=2, con=None, delay=DELAY, first_pass=False):
    """최신부터 before= 페이징. first_pass=True 면 기존 최저 id 보다 아래로만 내려감."""
    own = con is None
    if own:
        con = db()
    total_new, total_seen = 0, 0
    before = None
    if first_pass:
        r = con.execute("SELECT MIN(msg_id) FROM messages WHERE handle=?", (handle,)).fetchone()
        before = r[0] if r and r[0] else None
    for i in range(pages):
        url = "https://t.me/s/%s" % handle
        if before:
            url += "?before=%d" % before
        st, body = fetch(url)
        if st != 200 or not body:
            return {"handle": handle, "pages": i, "new": total_new, "seen": total_seen,
                    "status": st, "stop": "http"}
        msgs = parse_page(body)
        if not msgs:
            return {"handle": handle, "pages": i, "new": total_new, "seen": total_seen,
                    "status": st, "stop": "empty"}
        if first_pass:
            msgs = [m for m in msgs if m["msg_id"] < before]
        if not msgs:
            return {"handle": handle, "pages": i, "new": total_new, "seen": total_seen,
                    "status": st, "stop": "caught-up"}
        total_new += save(con, msgs)
        total_seen += len(msgs)
        before = min(m["msg_id"] for m in msgs)
        if i + 1 < pages:
            time.sleep(delay)
    if own:
        con.close()
    return {"handle": handle, "pages": pages, "new": total_new, "seen": total_seen,
            "status": 200, "stop": "pages"}


def cmd_collect(handles=None, pages=2, first_pass=False):
    con = db()
    hs = handles or public_handles()
    out = []
    for h in hs:
        r = collect_handle(h, pages=pages, con=con, first_pass=first_pass)
        out.append(r)
        time.sleep(DELAY)
    con.close()
    return out


def cmd_build_table(do_probe=True):
    c65 = parse_65()
    exports = parse_html_exports()
    export_names = {e["folder"] for e in exports}
    rows = []
    for c in c65:
        r = dict(c)
        r["public"] = True
        r["export_html"] = any(
            c["name"].split("(")[0].strip()[:6] and c["name"].split("(")[0].strip()[:6] in f
            for f in export_names)
        rows.append(r)
    if do_probe:
        def _p(c):
            time.sleep(0.9)
            try:
                return probe(c["username"])
            except Exception as e:  # noqa
                return {"status": 0, "ok": False, "n_msgs": 0, "err": str(e)}
        with cf.ThreadPoolExecutor(max_workers=3) as ex:
            futs = {ex.submit(_p, c): c for c in rows}
            for f in cf.as_completed(futs):
                c = futs[f]
                c.update(f.result())
    # registry
    reg = {"updated_at": _now(), "channels": rows,
           "html_exports": exports}
    os.makedirs(os.path.dirname(REG_PATH), exist_ok=True)
    json.dump(reg, open(REG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # table md
    pub = [r for r in rows if r.get("ok")]
    bad = [r for r in rows if not r.get("ok")]
    lines = []
    lines.append("# 텔레그램 채널 백필가능표")
    lines.append("")
    lines.append("- 만든 시각: %s" % _now())
    lines.append("- 실측: https://t.me/s/<handle> GET → HTTP 200 + `tgme_widget_message` 존재 여부")
    lines.append("- 원천1: `%s` (65개 목록 — 공개 43 · 비공개 22)" % SRC_65)
    lines.append("- 원천2: `%s` HTML 내보내기 폴더 %d개" % (SRC_HTML, len(exports)))
    lines.append("- 결과: **공개(0원 수집·백필 가능) %d곳** · **불가 %d곳**" % (len(pub), len(bad)))
    lines.append("")
    lines.append("## 공개 — 0원 수집·백필 가능")
    lines.append("| # | username | 채널명 | HTTP | 페이지 메시지 | 최근 메시지 |")
    lines.append("|---|---|---|---|---|---|")
    for i, r in enumerate(pub, 1):
        lines.append("| %d | @%s | %s | %s | %s | %s |" % (
            i, r["username"], r["name"].replace("|", "/"), r.get("status"),
            r.get("n_msgs"), (r.get("last_date") or "")[:16]))
    lines.append("")
    lines.append("## 비공개/수집 불가 — Telethon 세션 또는 수동 export 필요")
    lines.append("| # | username | 채널명 | HTTP | 페이지 메시지 |")
    lines.append("|---|---|---|---|---|")
    for i, r in enumerate(bad, 1):
        lines.append("| %d | @%s | %s | %s | %s |" % (
            i, r["username"], r["name"].replace("|", "/"), r.get("status"), r.get("n_msgs")))
    lines.append("")
    lines.append("## HTML 내보내기 폴더 (%d개) — 과거분 정적 분석 전용" % len(exports))
    lines.append(", ".join(e["folder"] for e in exports))
    lines.append("")
    try:
        os.makedirs(os.path.dirname(TABLE_PATH), exist_ok=True)
        open(TABLE_PATH, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        wrote = TABLE_PATH
    except OSError as e:
        wrote = "FAIL:%s" % e
    return {"probed": len(rows), "public": len(pub), "bad": len(bad),
            "html_exports": len(exports), "table": wrote}


def cmd_status():
    con = db()
    n = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    per = con.execute("SELECT handle, COUNT(*), MAX(date) FROM messages GROUP BY handle "
                      "ORDER BY 2 DESC LIMIT 20").fetchall()
    con.close()
    return {"db": DB_PATH, "messages": n, "per_channel": per}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-table", action="store_true")
    ap.add_argument("--no-probe", action="store_true")
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--backfill", metavar="HANDLE")
    ap.add_argument("--handles", default="")
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--first-pass", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()

    if not ENABLED:
        print(json.dumps({"off": "TG_PUBLIC_BACKFILL_V1=0"}, ensure_ascii=False))
        return 0
    if a.build_table:
        print(json.dumps(cmd_build_table(do_probe=not a.no_probe), ensure_ascii=False))
        return 0
    if a.backfill:
        print(json.dumps(collect_handle(a.backfill, pages=a.pages,
                                        first_pass=a.first_pass), ensure_ascii=False))
        return 0
    if a.collect:
        hs = [x.strip() for x in a.handles.split(",") if x.strip()] or None
        res = cmd_collect(handles=hs, pages=a.pages, first_pass=a.first_pass)
        print(json.dumps({"n": len(res), "new": sum(r["new"] for r in res),
                          "seen": sum(r["seen"] for r in res),
                          "channels": res}, ensure_ascii=False))
        return 0
    if a.status:
        print(json.dumps(cmd_status(), ensure_ascii=False))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
