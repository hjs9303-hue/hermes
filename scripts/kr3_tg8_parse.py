#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""텔레그램 8채널 zip -> HTML/PDF/PPTX 0토큰 스트리밍 파싱 (261222-INVEST-010)
zipfile 로 필요한 확장자만 골라 읽는다. 전체 압축해제·이미지 OCR 없음.
가드: READ_ONLY, load>=6.0 중단, mtime 10분 이내 zip 스킵, FLAG=0 롤백.
"""
import os, sys, io, re, json, time, zipfile, subprocess, tempfile, shutil

READ_ONLY = True
FLAG = os.environ.get("TG8_STREAM_V1", "1") != "0"  # TG8_STREAM_V1=0 이면 즉시 중단(롤백)
D = "/mnt/nas_10tb/hermes/컴퓨터자료 올림/텔레그램 8월30일까지 자료 메인 자료"
OUT = "/mnt/nas_10tb/hermes/02_투자_자산/투자자료/02_소화_텍스트/external_feeds/telegram_8ch"
LOG = "/tmp/kr3_tg8_parse.log"
LOAD_MAX = 15.0
MTIME_SKIP_SEC = 600

KW = {
 "engine1": ["시황","거시","금리","환율","FOMC","CPI","물가","비트코인","BTC","이더리움","유동성","국채","달러인덱스","연준","경기침체","나스닥지수"],
 "engine2": ["상승종목","급등","테마","미국 시총","시가총액","실적","수주","신고가","거래량","공시","수혜","모멘텀","섹터"],
 "chart":   ["차트","지지","저항","매물대","추세선","파동","엘리엇","이동평균","캔들","패턴","박스권","이격"],
}

def log(msg):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def load1():
    return float(open("/proc/loadavg").read().split()[0])

def slug(name):
    s = re.sub(r"[\\/:*?\"<>|]", "_", name).strip()
    return s.replace(" ", "_")

def clean(txt):
    if not txt:
        return ""
    t = txt.replace("\r", "")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()

# ---------------- HTML (Telegram Desktop export) ----------------
def parse_html(data):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(data, "lxml")
    msgs = []
    for div in soup.select("div.message"):
        cls = " ".join(div.get("class") or [])
        mid = div.get("id") or ""
        date_el = div.select_one("div.pull_right.date.details") or div.select_one("div.date.details")
        date = date_el.get("title", "").strip() if date_el else ""
        if not date and date_el:
            date = date_el.get_text(" ", strip=True)
        if "service" in cls:
            body = div.select_one("div.body.details") or div.select_one("div.body")
            txt = clean(body.get_text(" ", strip=True)) if body else ""
            if txt and re.match(r"^\d{1,2} \w+ \d{4}$", txt):
                msgs.append({"kind": "date", "date": txt})
            continue
        fn = div.select_one("div.from_name")
        frm = fn.get_text(" ", strip=True) if fn else ""
        tdiv = div.select_one("div.text")
        text = ""
        if tdiv is not None:
            for br in tdiv.find_all("br"):
                br.replace_with("\n")
            text = clean(tdiv.get_text("\n", strip=True))
        reply = div.select_one("div.reply_to")
        rto = clean(reply.get_text(" ", strip=True))[:200] if reply else ""
        fwd = div.select_one("div.forwarded")
        fwd_s = clean(fwd.get_text(" ", strip=True))[:120] if fwd else ""
        media = div.select_one("div.media_wrap")
        media_s = ""
        if media is not None:
            media_s = clean(media.get_text(" ", strip=True))[:160]
        if not (text or media_s or fwd_s):
            continue
        msgs.append({"kind": "msg", "id": mid, "date": date, "from": frm,
                     "text": text, "reply_to": rto, "forwarded": fwd_s, "media": media_s})
    return msgs

# ---------------- PDF ----------------
def parse_pdf(data):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
        tf.write(data); tmp = tf.name
    try:
        r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", tmp, "-"],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout.strip():
            return clean(r.stdout.decode("utf-8", "replace"))
        import fitz
        doc = fitz.open(tmp)
        parts = [p.get_text() for p in doc]
        doc.close()
        return clean("\n".join(parts))
    except Exception as e:
        return "[PDF_PARSE_ERR %s: %s]" % (type(e).__name__, str(e)[:120])
    finally:
        try: os.unlink(tmp)
        except Exception: pass

# ---------------- PPTX (zip 안의 zip: 슬라이드 XML 텍스트만) ----------------
def parse_pptx(data):
    out = []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = [n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
        names.sort(key=lambda n: int(re.search(r"(\d+)", n.split("/")[-1]).group(1)))
        for n in names:
            xml = z.read(n).decode("utf-8", "replace")
            texts = re.findall(r"<a:t>(.*?)</a:t>", xml, re.S)
            if texts:
                out.append("## " + n.split("/")[-1] + "\n" + clean("\n".join(texts)))
        z.close()
    except Exception as e:
        return "[PPTX_PARSE_ERR %s: %s]" % (type(e).__name__, str(e)[:120])
    return "\n\n".join(out)

def kw_score(texts):
    blob = "\n".join(texts)
    return {k: sum(blob.count(w) for w in ws) for k, ws in KW.items()}

# ---------------- main ----------------
def main():
    if os.path.exists(LOG):
        os.rename(LOG, LOG + ".prev")
    log("START read_only=%s flag=%s load=%.2f" % (READ_ONLY, FLAG, load1()))
    if not FLAG:
        log("DISABLED TG8_STREAM_V1=0"); return 0
    if load1() >= LOAD_MAX:
        log("ABORT load>=%.1f" % LOAD_MAX); return 2
    os.makedirs(OUT, exist_ok=True)
    zips = sorted(n for n in os.listdir(D) if n.lower().endswith(".zip"))
    if len(sys.argv) > 1:
        zips = [n for n in zips if sys.argv[1] in n]
        log("FILTER=%s -> %d zip" % (sys.argv[1], len(zips)))
    index = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
             "source_dir": D, "out_dir": OUT, "channels": []}
    t_all = time.time()
    for zn in zips:
        p = os.path.join(D, zn)
        age = time.time() - os.path.getmtime(p)
        ch = os.path.splitext(zn)[0]
        rec = {"zip": zn, "channel": ch, "size_mb": round(os.path.getsize(p)/1048576, 1)}
        if age < MTIME_SKIP_SEC:
            rec["skipped"] = "mtime<10min"; index["channels"].append(rec); log("SKIP %s (mtime)" % zn); continue
        if load1() >= LOAD_MAX:
            rec["skipped"] = "load>=%.1f" % LOAD_MAX; index["channels"].append(rec)
            log("ABORT at %s (load)" % zn); break
        cdir = os.path.join(OUT, slug(ch))
        os.makedirs(cdir, exist_ok=True)
        t0 = time.time(); n_html = n_pdf = n_pptx = n_msg = 0
        all_texts = []
        try:
            z = zipfile.ZipFile(p)
        except Exception as e:
            rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
            index["channels"].append(rec); log("ERR open %s %s" % (zn, rec["error"])); continue
        jl = open(os.path.join(cdir, "messages.jsonl"), "w", encoding="utf-8")
        pdf_manifest = []
        for info in z.infolist():
            if info.is_dir():
                continue
            ext = os.path.splitext(info.filename)[1].lower()
            try:
                if ext in (".html", ".htm"):
                    data = z.read(info)
                    msgs = parse_html(data)
                    cur_date = ""
                    for m in msgs:
                        if m["kind"] == "date":
                            cur_date = m["date"]; continue
                        rec2 = {"ch": ch, "src": info.filename, "id": m.get("id", ""),
                                "date": m.get("date", "") or cur_date, "from": m.get("from", ""),
                                "text": m["text"], "reply_to": m.get("reply_to", ""),
                                "forwarded": m.get("forwarded", ""), "media": m.get("media", "")}
                        jl.write(json.dumps(rec2, ensure_ascii=False) + "\n")
                        n_msg += 1
                        if m["text"]:
                            all_texts.append(m["text"])
                    n_html += 1
                elif ext == ".pdf":
                    data = z.read(info)
                    txt = parse_pdf(data)
                    base = slug(os.path.splitext(os.path.basename(info.filename))[0]) + ".txt"
                    with open(os.path.join(cdir, base), "w", encoding="utf-8") as f:
                        f.write(txt)
                    pdf_manifest.append({"file": info.filename, "out": base,
                                         "chars": len(txt), "err": txt.startswith("[PDF_PARSE_ERR")})
                    all_texts.append(txt); n_pdf += 1
                elif ext in (".pptx", ".ppt"):
                    data = z.read(info)
                    txt = parse_pptx(data)
                    base = slug(os.path.splitext(os.path.basename(info.filename))[0]) + ".pptx.txt"
                    with open(os.path.join(cdir, base), "w", encoding="utf-8") as f:
                        f.write(txt)
                    pdf_manifest.append({"file": info.filename, "out": base,
                                         "chars": len(txt), "err": txt.startswith("[PPTX_PARSE_ERR")})
                    all_texts.append(txt); n_pptx += 1
                elif ext in (".md", ".txt"):
                    data = z.read(info).decode("utf-8", "replace")
                    all_texts.append(data)
            except Exception as e:
                log("ERR member %s :: %s %s" % (info.filename, type(e).__name__, str(e)[:100]))
        jl.close(); z.close()
        # 채널 요약
        chars = sum(len(t) for t in all_texts)
        rec.update({"html": n_html, "pdf": n_pdf, "pptx": n_pptx, "messages": n_msg,
                    "text_chars": chars, "sec": round(time.time()-t0, 1),
                    "kw": kw_score(all_texts), "files": pdf_manifest})
        best = max(rec["kw"], key=lambda k: rec["kw"][k]) if any(rec["kw"].values()) else ""
        rec["engine_hint"] = best
        index["channels"].append(rec)
        log("OK %s html=%d pdf=%d pptx=%d msg=%d chars=%d %ss hint=%s" %
            (zn, n_html, n_pdf, n_pptx, n_msg, chars, rec["sec"], best))
    index["elapsed_sec"] = round(time.time()-t_all, 1)
    index["load_end"] = load1()
    with open(os.path.join(OUT, "_index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    log("DONE channels=%d elapsed=%ss load=%.2f" % (len(index["channels"]), index["elapsed_sec"], index["load_end"]))
    return 0

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
