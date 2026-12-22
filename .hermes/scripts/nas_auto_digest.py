#!/usr/bin/env python3
import hashlib, json, os, sqlite3, subprocess, time, zipfile
from pathlib import Path

SRC_DIRS = [
    Path("/mnt/nas_10tb/hermes/컴퓨터자료 올림"),
    Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직"),
    Path("/mnt/nas_10tb/hermes/02_투자_자산"),
]
OUT_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/나스자료_자동분석")
STATE_PATH = Path(os.path.expanduser("~/.hermes/state/nas_digest_state.json"))
DB_PATH = Path(os.path.expanduser("~/.hermes/state/research.db"))

def sha256_head(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()[:16]

def extract_text(p: Path) -> str:
    suf = p.suffix.lower()
    try:
        if suf == ".docx":
            import xml.etree.ElementTree as ET
            with zipfile.ZipFile(p) as z:
                root = ET.fromstring(z.read("word/document.xml"))
            return " ".join(el.text for el in root.iter() if el.tag.endswith("}t") and el.text)[:15000]
        if suf in (".txt", ".md", ".csv", ".py", ".json"):
            return p.read_text(encoding="utf-8", errors="replace")[:15000]
        if suf == ".pdf":
            r = subprocess.run(["pdftotext", "-f", "1", "-l", "15", str(p), "-"], capture_output=True, text=True, timeout=15)
            return r.stdout[:15000]
        if suf == ".zip":
            with zipfile.ZipFile(p) as z:
                names = z.namelist()
                return f"ZIP 내 파일 {len(names)}개:\n" + "\n".join(f"- {n}" for n in names[:200])
    except Exception as e:
        return f"(추출 스킵: {e})"
    return f"({suf} 바이너리 파일, 크기 {p.stat().st_size:,}B)"

def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE_PATH.read_text()) if STATE_PATH.exists() else {"seen_hashes": {}, "processed": 0}
    seen = state["seen_hashes"]

    all_files = sorted([p for sd in SRC_DIRS if sd.exists() for p in sd.rglob("*") if p.is_file()])
    new_cnt, dup_cnt = 0, 0
    index_lines = ["# NAS 전체(컴퓨터자료·공부·투자) 자동 분석 색인\n", f"갱신: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"]

    conn = sqlite3.connect(str(DB_PATH)) if DB_PATH.exists() else None
    for p in all_files:
        rel = str(p.relative_to(Path('/mnt/nas_10tb/hermes')))
        key = f"{rel}:{int(p.stat().st_mtime)}:{p.stat().st_size}"
        if key in seen:
            continue
        fhash = sha256_head(p) if p.stat().st_size < 300*1024*1024 else f"sz_{p.stat().st_size}"
        if fhash in seen.values():
            dup_cnt += 1
            seen[key] = fhash
            continue
        seen[key] = fhash
        text = extract_text(p).strip()
        safe_name = "".join(c if c.isalnum() or c in "._-가힣" else "_" for c in rel)[:80] + ".md"
        doc_path = OUT_DIR / safe_name
        cat = "공부" if any(k in rel for k in ["기계", "NCS", "ncs", "코레일", "역학", "공통능력", "운전직", "합격선"]) else "투자·자동화"
        doc_body = f"# {rel}\n- 분류: {cat}\n- 크기: {p.stat().st_size:,}B\n- 해시: {fhash}\n\n## 추출 내용(앞부분)\n{text[:8000]}\n"
        doc_path.write_text(doc_body, encoding="utf-8")
        index_lines.append(f"- [{cat}] `{rel}` -> `{safe_name}` ({len(text)}자)")
        if conn:
            try:
                conn.execute("INSERT INTO research_fts(ticket_id, body) VALUES (?, ?)", (f"NAS:{rel[:60]}", f"{cat} {rel} {text[:3000]}"))
            except Exception:
                pass
        new_cnt += 1

    if conn:
        conn.commit()
        conn.close()
    if len(index_lines) > 2:
        idx = OUT_DIR / "00_나스자료_분석목차.md"
        prev = idx.read_text(encoding="utf-8") if idx.exists() else ""
        idx.write_text(prev + "\n" + "\n".join(index_lines) + "\n", encoding="utf-8")

    state["processed"] = len(seen)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"NAS_DIGEST_DONE total={len(all_files)} new={new_cnt} dup={dup_cnt}")

if __name__ == "__main__":
    main()
