#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""structure_canon.py — 전체 구조 정본 도구 (AA016, keyring_3, 2026-12-19)

서브커맨드
  components [--write]   앱별 조립 부품 목록 + 공용 부품 used_by → static/data/component_catalog.json
  impact <path>          한 파일이 바뀌면 영향받는 앱·부품을 보여 준다(의존그래프 연동)
  numbers   [--write]    큐 폴더 실측 vs SQLite 정본(queue.db) 숫자 대조 → static/data/number_canon.json
  decisions [--limit N]  대화록 결정 항목 → 티켓/증거 부착 비율 → static/data/decision_links.json
  all       [--write]    셋 다 + 요약 한 장

규칙
 - 기존 정본을 고치지 않는다. 읽기만 하고, 결과 JSON 만 static(data 새 파일)로 쓴다.
 - 정본: 부품 = static/shared/manifest.json + 각 *_src 정본 폴더, 숫자 = 백로그_큐 폴더 실측,
         결정 = 공유/대화록/*.md
"""
from __future__ import annotations
import json, os, re, sys, glob, time, subprocess
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

DASH = os.path.expanduser("~/.hermes/services/runtime/dashboard")
Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
CONV = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/대화록"
OUT_DIR = os.path.join(DASH, "static", "data")
LEDGER_DB = os.path.expanduser("~/.hermes/state/queue.db")  # 2026-12-22 queue_ledger.db 은퇴
KST = ZoneInfo("Asia/Seoul")

# 앱 이름 정본(디렉터리 → 표시 이름, 진입 html)
APPS = {
    "index":  ("대시보드 홈", "index.html"),
    "collab": ("협업관제", "collab.html"),
    "study":  ("공부앱", "study.html"),
    "music":  ("음악앱", "music.html"),
    "shift":  ("교번앱", "shift.html"),
    "invest": ("투자앱", "invest.html"),
    "aptech": ("앱테크", "aptech.html"),
    "life":   ("생활앱", "life.html"),
    "news":   ("뉴스앱", "news2.html"),
    "work":   ("업무앱", "work.html"),
    "deck":   ("발표자료", "deck.html"),
}
# 조립 정본 위치가 다른 앱(261212-75: study 는 static/study_modules)
ALT_SRC = {"study": os.path.join(DASH, "static", "study_modules")}


def _now():
    return datetime.now(KST).isoformat(timespec="seconds")


def _rel(p):
    return os.path.relpath(p, DASH)


# ---------------------------------------------------------------- components
def scan_components():
    mp = os.path.join(DASH, "static", "shared", "manifest.json")
    shared_manifest = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {}
    shared_files = list(shared_manifest.get("shared_modules") or [])
    sc = shared_manifest.get("shared_core") or {}
    for k in ("css", "js"):
        if sc.get(k) and sc[k] not in shared_files:
            shared_files.append(sc[k])
    shared = []
    for f in sorted(set(shared_files)):
        p = os.path.join(DASH, "static", "shared", f)
        shared.append({
            "file": f,
            "path": _rel(p),
            "exists": os.path.exists(p),
            "bytes": os.path.getsize(p) if os.path.exists(p) else 0,
            "lines": sum(1 for _ in open(p, encoding="utf-8", errors="replace")) if os.path.exists(p) else 0,
            "used_by": [],
        })
    by_name = {s["file"]: s for s in shared}

    apps = {}
    for key, (label, entry) in APPS.items():
        src = ALT_SRC.get(key) or os.path.join(DASH, f"{key}_src")
        if not os.path.isdir(src):
            continue
        mods = []
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in ("backups", "__pycache__", "_legacy_parts_20261218")]
            for fn in sorted(files):
                if ".bak" in fn or not fn.endswith((".js", ".css", ".html")):
                    continue
                p = os.path.join(root, fn)
                try:
                    n = sum(1 for _ in open(p, encoding="utf-8", errors="replace"))
                except Exception:
                    n = 0
                mods.append({"file": _rel(p), "lines": n, "bytes": os.path.getsize(p),
                             "is_module": "/modules/" in p.replace(os.sep, "/")})
        # 이 앱이 실제로 include 하는 공용 부품
        entry_path = os.path.join(DASH, entry)
        uses = []
        blob = ""
        if os.path.exists(entry_path):
            blob = open(entry_path, encoding="utf-8", errors="replace").read()
        else:  # 조립 전 정본(template 등)도 본다
            for cand in glob.glob(os.path.join(src, "template.html")):
                blob += open(cand, encoding="utf-8", errors="replace").read()
        for name, s in by_name.items():
            if name in blob:
                uses.append(name)
                s["used_by"].append(key)
        apps[key] = {
            "label": label, "entry": entry, "src": _rel(src),
            "module_count": sum(1 for m in mods if m["is_module"]),
            "file_count": len(mods),
            "total_lines": sum(m["lines"] for m in mods),
            "uses_shared": sorted(uses),
            "modules": mods,
        }
    return {
        "generated_at": _now(),
        "source_of_truth": {"shared": "static/shared/manifest.json", "app_parts": "*_src/ (study=static/study_modules)"},
        "shared_count": len(shared),
        "shared": shared,
        "app_count": len(apps),
        "apps": apps,
        "totals": {
            "app_files": sum(a["file_count"] for a in apps.values()),
            "app_module_files": sum(a["module_count"] for a in apps.values()),
        },
    }


def cmd_components(write=False):
    c = scan_components()
    print("[components] 앱 %d · 공용 부품 %d · 앱 파일 %d(모듈 %d)" % (
        c["app_count"], c["shared_count"], c["totals"]["app_files"], c["totals"]["app_module_files"]))
    for k, a in c["apps"].items():
        print("  %-8s %-10s 파일 %3d(모듈 %2d) %6d줄 · 공용 %s" % (
            k, a["label"], a["file_count"], a["module_count"], a["total_lines"],
            ",".join(a["uses_shared"]) or "-"))
    unused = [s["file"] for s in c["shared"] if not s["used_by"]]
    print("  공용 부품 사용: %d/%d · 아무도 안 씀: %s" % (
        c["shared_count"] - len(unused), c["shared_count"], ", ".join(unused) or "없음"))
    if write:
        os.makedirs(OUT_DIR, exist_ok=True)
        p = os.path.join(OUT_DIR, "component_catalog.json")
        json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  → %s" % p)
    return c


def cmd_impact(path):
    c = scan_components()
    q = path.strip()
    hits = []
    for k, a in c["apps"].items():
        for m in a["modules"]:
            if m["file"].endswith(q) or q in m["file"]:
                hits.append((k, m["file"]))
    name = os.path.basename(q)
    shared_hit = [s for s in c["shared"] if s["file"] == name]
    print("[impact] %s" % q)
    if hits:
        apps = sorted(set(k for k, _ in hits))
        print("  부품 → 앱: %s (%d곳)" % (", ".join("%s(%s)" % (k, c["apps"][k]["label"]) for k in apps), len(hits)))
        for k, f in hits:
            print("    - %s" % f)
    if shared_hit:
        s = shared_hit[0]
        print("  공용 부품 '%s' → 영향 앱 %d: %s" % (s["file"], len(s["used_by"]), ", ".join(s["used_by"])))
    if not hits and not shared_hit:
        # 파일 기준 연관 그래프(file_graph.json)의 티켓 연결로 대신 본다
        fg = os.path.join(DASH, "file_graph.json")
        if os.path.exists(fg):
            j = json.load(open(fg, encoding="utf-8"))
            for row in j.get("files", []):
                if row.get("file") == name:
                    print("  file_graph: 진행 %d · 대기 %d" % (row.get("doing_count", 0), row.get("waiting_count", 0)))
    print("  재현: python3 ~/.hermes/scripts/structure_canon.py impact <파일경로>")


# ---------------------------------------------------------------- numbers
def _count(folder):
    p = os.path.join(Q, folder)
    if folder in ("완료", "보류"):
        return len(glob.glob(p + "/**/*.md", recursive=True))
    if folder == "진행중":
        return len(glob.glob(p + "/*/*.md"))
    return len(glob.glob(p + "/*.md"))


def _folder_ids(folder):
    """폴더 실측 티켓 id 집합(파일명 첫 토큰). 같은 id 사본은 하나로."""
    p = os.path.join(Q, folder)
    if folder in ("완료", "보류"):
        files = glob.glob(p + "/**/*.md", recursive=True)
    elif folder == "진행중":
        files = glob.glob(p + "/*/*.md")
    else:
        files = glob.glob(p + "/*.md")
    ids = set()
    for f in files:
        try:
            head = open(f, encoding="utf-8", errors="replace").read(1200)
        except Exception:
            head = ""
        m = re.search(r"^id:\s*\"?([^\"\n]+)\"?\s*$", head, re.M)
        if m:
            ids.add(m.group(1).strip())
            continue
        m = re.match(r"(?:auto_chain_)?(AA\d{3}|26\d{4}-[A-Za-z0-9]+)", os.path.basename(f))
        ids.add(m.group(1) if m else os.path.basename(f)[:-3])
    return ids


def scan_numbers():
    scanned_dt = datetime.now(KST)
    scanned_at = scanned_dt.isoformat(timespec="seconds")
    folders = {f: _count(f) for f in ("대기", "보류", "진행중", "완료")}
    ledger = {"대기": 0, "보류": 0, "진행중": 0, "완료": 0}
    ledger_ids = {"대기": set(), "보류": set(), "진행중": set(), "완료": set()}
    note = ""
    ledger_mtime = ""
    ledger_age_sec = None
    ledger_stale = False
    try:
        if os.path.exists(LEDGER_DB):
            mt = os.path.getmtime(LEDGER_DB)
            ledger_mtime = datetime.fromtimestamp(mt, KST).isoformat(timespec="seconds")
            ledger_age_sec = max(0, int(round(scanned_dt.timestamp() - mt)))
            ledger_stale = ledger_age_sec > 30
        import sqlite3
        con = sqlite3.connect("file:%s?mode=ro" % LEDGER_DB, uri=True, timeout=15)
        for tid, folder, fn in con.execute(
                "select id, folder, filename from tickets"):
            top = (folder or "").split("/")[0]
            if top not in ledger:
                continue
            # queue.db id 가 비면 폴더 쪽 _folder_ids 와 같은 규칙으로
            # 파일명에서 id 를 뽑는다(옛 장부 tid_of 폴백과 동일).
            tid = (tid or "").strip()
            if not tid:
                base = os.path.basename(fn or "")
                m = re.match(r"(?:auto_chain_)?(AA\d{3}|26\d{4}-[A-Za-z0-9]+)", base)
                tid = m.group(1) if m else base[:-3]
            ledger_ids[top].add(tid)
        con.close()
        # 폴더 쪽이 unique id 수라 장부도 unique id 수로 맞춘다
        ledger = {k: len(v) for k, v in ledger_ids.items()}
    except Exception as ex:
        note = "장부 읽기 실패: %s" % ex
    folder_id_sets = {f: _folder_ids(f) for f in folders}
    folders_unique = {f: len(folder_id_sets[f]) for f in folders}
    duplicate_copies = {f: folders[f] - folders_unique[f] for f in folders}
    diff = {f: folders_unique.get(f, 0) - ledger.get(f, 0) for f in folders}
    stale = []
    unseen = []
    if not note:
        for f in folders:
            fid = folder_id_sets[f]
            stale += [{"id": i, "folder": f} for i in sorted(ledger_ids[f] - fid)][:40]
            unseen += [{"id": i, "folder": f} for i in sorted(fid - ledger_ids[f])][:40]
        if ledger_stale:
            note = "장부 낡음 (%d초 전 갱신 · 30초 초과)" % ledger_age_sec
    ok = all(v == 0 for v in diff.values()) and bool(ledger) and not note.startswith("장부 읽기 실패")
    return {
        "generated_at": scanned_at,
        "scanned_at": scanned_at,
        "ledger_mtime": ledger_mtime,
        "ledger_age_sec": ledger_age_sec,
        "ledger_stale": ledger_stale,
        "source_of_truth": {"canonical": "folders", "folders": Q, "ledger": "~/.hermes/state/queue.db"},
        "canonical": folders,
        "folders": folders, "folders_unique": folders_unique, "duplicate_copies": duplicate_copies, "ledger": ledger, "diff": diff,
        "match": ok, "note": note,
        "stale_ledger_ids": stale, "folder_only_ids": unseen,
    }


def cmd_numbers(write=False):
    n = scan_numbers()
    print("[numbers] 정본(폴더 %s): %s" % (n.get("scanned_at", ""), " ".join("%s %d" % (k, v) for k, v in n["folders"].items())))
    print("           장부: %s" % (" ".join("%s %d" % (k, v) for k, v in n["ledger"].items()) or "-"))
    if n.get("ledger_mtime"):
        _st = "30초 초과 낡음" if n.get("ledger_stale") else "최신(30초 이내)"
        print("           장부시각: %s (%s초 전 · %s)" % (n["ledger_mtime"], n.get("ledger_age_sec"), _st))
    print("           차이: %s · %s" % (" ".join("%s %+d" % (k, v) for k, v in n["diff"].items()),
                                    "일치" if n["match"] else "어긋남(거울 대조 필요: python3 ~/.hermes/scripts/queue_db.py guard)"))
    if n["note"]:
        print("           %s" % n["note"])
    if n.get("stale_ledger_ids") or n.get("folder_only_ids"):
        print("           장부에만 남은 id %d · 폴더에만 있는 id %d (아래 예시)" % (
            len(n["stale_ledger_ids"]), len(n["folder_only_ids"])))
        for x in n["stale_ledger_ids"][:5]:
            print("             장부만: %s (%s)" % (x["id"], x["folder"]))
        for x in n["folder_only_ids"][:5]:
            print("             폴더만: %s (%s)" % (x["id"], x["folder"]))
    if write:
        os.makedirs(OUT_DIR, exist_ok=True)
        p = os.path.join(OUT_DIR, "number_canon.json")
        json.dump(n, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  → %s" % p)
    return n


# ---------------------------------------------------------------- decisions
DEC_HEAD = re.compile(r"^#{2,4}\s*(.*(?:결정|확정|지시).*)$", re.M)
TICKET_ID = re.compile(r"\b(?:AA\d{3}|2612\d{2}-\d{2,5}|[A-Z]{2,4}\d{2,3})\b")
EVIDENCE = re.compile(r"(백로그_큐/증거/[^\s)]+|증거[^\n]{0,40}|/\.hermes/[^\s)]+\.(?:py|json|md))")


def scan_decisions(limit=0):
    items = []
    for f in sorted(glob.glob(os.path.join(CONV, "*.md"))):
        base = os.path.basename(f)
        if base.startswith("README"):
            continue
        try:
            lines = open(f, encoding="utf-8", errors="replace").read().split("\n")
        except Exception:
            continue
        for i, ln in enumerate(lines):
            m = DEC_HEAD.match(ln)
            if not m:
                continue
            block = "\n".join(lines[i:i + 25])
            body = "\n".join(lines[i + 1:i + 25])
            tix = sorted(set(TICKET_ID.findall(body)))
            ev = EVIDENCE.findall(body)
            items.append({
                "file": base, "line": i + 1, "heading": m.group(1).strip()[:100],
                "tickets": tix, "evidence": (ev[0][:120] if ev else ""),
                "linked": bool(tix or ev),
            })
    # 같은 제목 반복은 한 건으로 센다(같은 결정을 여러 번 표기)
    seen, uniq = set(), []
    for it in items:
        k = (it["heading"], tuple(it["tickets"]))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(it)
    linked = [x for x in uniq if x["linked"]]
    return {
        "generated_at": _now(),
        "source_of_truth": CONV,
        "decision_items": len(uniq),
        "linked": len(linked),
        "unlinked": len(uniq) - len(linked),
        "attach_ratio": round(100.0 * len(linked) / len(uniq), 1) if uniq else 0.0,
        "missing": [x for x in uniq if not x["linked"]][: (limit or 20)],
        "linked_sample": linked[:10],
    }


def cmd_decisions(limit=0, write=False):
    d = scan_decisions(limit)
    print("[decisions] 대화록 결정·확정 항목 %d건 · 티켓/증거 붙음 %d (%.1f%%) · 미부착 %d" % (
        d["decision_items"], d["linked"], d["attach_ratio"], d["unlinked"]))
    for it in d["missing"][:10]:
        print("  미부착 %s:%d %s" % (it["file"], it["line"], it["heading"]))
    if write:
        os.makedirs(OUT_DIR, exist_ok=True)
        p = os.path.join(OUT_DIR, "decision_links.json")
        json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  → %s" % p)
    return d


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd, rest = argv[1], argv[2:]
    write = "--write" in rest
    rest = [r for r in rest if not r.startswith("--")]
    if cmd == "components":
        cmd_components(write)
    elif cmd == "impact":
        if not rest:
            print("usage: impact <path>")
            return 2
        cmd_impact(rest[0])
    elif cmd == "numbers":
        cmd_numbers(write)
    elif cmd == "decisions":
        lim = 0
        for a in sys.argv:
            if a.startswith("--limit"):
                pass
        cmd_decisions(0, write)
    elif cmd == "all":
        c = cmd_components(write); print()
        n = cmd_numbers(write); print()
        d = cmd_decisions(0, write)
        print("\n[요약] 부품 앱 %d·공용 %d / 숫자 %s / 결정 부착 %.1f%%" % (
            c["app_count"], c["shared_count"], "일치" if n["match"] else "어긋남", d["attach_ratio"]))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
