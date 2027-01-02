#!/usr/bin/env python3
"""밀키트(코드팩) 현황판 1장 자동 갱신 — 0토큰 · 읽기 전용 (261228)

만드는 것: ~/.hermes/state/MEALKIT_BOARD.md (한 장)
읽는 곳(모두 읽기 전용):
  · 컨베이어 영수증 원장  ~/.hermes/state/cloud_comm_receipts.tsv
  · 코덱스_함(드라이브, 반영완료 포함)  rclone lsjson
  · queue.db (sqlite mode=ro) · codepack_intake_seen.json · 대기_격리 티켓 앞머리(사유)

원칙: 코드·기존파일 수정 0 · 삭제 0 · 새 데몬/타이머 0 · 드라이브 목록 조회만.
      출력은 tmp → os.replace 원자 쓰기.

단일 택배함 규칙(2026-12-28 승인):
  코덱스·제미나이, .zip·.txt 모두 『코덱스_함』 한 곳에만 넣는다.
  보낸 쪽·성격은 파일명 앞표시 CODEPACK_C1_ · CODEPACK_GEM_ · REVIEW_ONLY_ 로 구분.
  예전 상자(제미나이_함·총괄_함)는 지우지 않고 기록 보존용(읽기 전용)으로만 남긴다.

롤백: MEALKIT_BOARD_V1=0  → 바로 건너뜀(글 안 씀, rc=0)
직전 대비 증감(261228): MEALKIT_DELTA_V1=0 → 기존 출력 그대로 · 스냅샷 ~/.hermes/state/mealkit_board_last_counts.json
발주↔납품 짝짓기(261228): ORDER_DELIVERY_MATCH_V1=0 → 발주 현황 칸 없이 기존 출력 그대로(1초 롤백)
붙이는 곳(예정): codepack_conveyor.py --run 마감부 1줄 훅
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))
FLAG_ENV = "MEALKIT_BOARD_V1"
FOLD_FLAG_ENV = "MEALKIT_FOLD_REF_V1"   # 1=참고·검토함 자동 접힘(기본) · 0=예전 3번 한 칸(1초 롤백)
# 261229 완료 결과 기록 항목 교체: '부품 개수' 대신 '고친 파일·깨진 수·토큰 절감' + 완료 시 요약 1줄 갱신.
#   롤백: MEALKIT_DONE_METRICS_V1=0 → 기존 출력 그대로(새 줄·요약 파일 안 씀).
DONE_METRICS_ENV = "MEALKIT_DONE_METRICS_V1"
DONE_SUMMARY_ENV = "MEALKIT_DONE_SUMMARY"
ORDER_MATCH_FLAG_ENV = "ORDER_DELIVERY_MATCH_V1"   # 1=발주↔납품 현황 표시(기본) · 0=예전 출력 그대로(1초 롤백)
# 270101 점유·정본 합승 블록: 상단에 지금 진행중 티켓·점유 파일·정본 SHA·core_lock open 수(≤15줄, 읽기 전용).
#   롤백: BOARD_LIVE_CLAIMS_V1=0 → 기존 출력 100% 그대로.
LIVE_CLAIMS_FLAG_ENV = "BOARD_LIVE_CLAIMS_V1"
PACK_TXT_PREFIXES = ("CODEPACK_", "REVIEW_ONLY_")
DEFAULT_CONTENT_DIRS = (
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/총괄_함",
)
REF_NAME_PREFIXES = ("ASK_", "REQ_", "GUIDE_", "NEED_", "REVIEW_ONLY_")

REASON_KO = {
    "hash_manifest_missing": "파일 지문(해시) 목록이 없음",
    "member_hash_mismatch": "파일 지문이 서로 다름",
    "member_hash_coverage": "목록에서 빠진 파일이 있음",
    "bad_member_hash_manifest": "지문 목록 형식이 이상함",
    "manifest_member_missing": "목록에 적힌 파일이 없음",
    "manifest_hash_mismatch": "지문이 서로 다름",
    "bad_manifest_hash": "지문 형식이 이상함",
    "py_syntax": "파이썬 문법 오류",
    "sh_syntax": "셸 문법 오류",
    "json_parse": "JSON 형식 오류",
    "js_syntax": "자바스크립트 문법 오류",
    "bad_zip": "압축 파일이 깨짐",
    "empty_zip": "빈 파일",
    "archive_budget": "용량이 너무 큼",
    "member_budget": "파일 하나가 너무 큼",
    "total_budget": "전체 용량이 너무 큼",
    "inflated_budget": "풀었을 때 용량이 너무 큼",
    "size_mismatch": "파일 크기가 맞지 않음",
    "member_path": "압축 안 경로가 이상함",
    "duplicate_member": "같은 이름 파일이 두 번 들어 있음",
    "nonregular_member": "보통 파일이 아닌 항목이 있음",
    "unsupported_member": "지원하지 않는 압축 방식",
    "base_sha_unverified": "기준 버전(해시)을 확인할 수 없음",
    "txt_budget": "텍스트가 너무 큼",
    "txt_not_utf8": "텍스트 인코딩이 이상함",
    "empty_txt": "빈 텍스트",
}


def enabled():
    return os.environ.get(FLAG_ENV, "1").strip() != "0"


def now_kst():
    return dt.datetime.now(KST)


def env_paths():
    home = Path(os.environ.get("MEALKIT_HOME", "/home/fred9303/.hermes"))
    state = Path(os.environ.get("MEALKIT_STATE_DIR", str(home / "state")))
    return {
        "home": home,
        "state": state,
        "ledger": Path(os.environ.get("MEALKIT_LEDGER", str(state / "cloud_comm_receipts.tsv"))),
        "seen": Path(os.environ.get("MEALKIT_SEEN", str(state / "codepack_intake_seen.json"))),
        "queue_db": Path(os.environ.get("MEALKIT_QUEUE_DB", str(state / "queue.db"))),
        "queue_root": Path(os.environ.get("MEALKIT_QUEUE_ROOT", str(home / "local_queue" / "백로그_큐"))),
        "out": Path(os.environ.get("MEALKIT_OUT", str(state / "MEALKIT_BOARD.md"))),
        "drive_cache": Path(os.environ.get("MEALKIT_DRIVE_CACHE", str(state / "mealkit_board_drive_cache.json"))),
        "delta_last": Path(os.environ.get("MEALKIT_DELTA_LAST", str(state / "mealkit_board_last_counts.json"))),
        "rclone": os.environ.get("MEALKIT_RCLONE", "/home/fred9303/.local/bin/rclone"),
        "remote": os.environ.get("MEALKIT_DRIVE_REMOTE", "jiwoo:"),
        "box_id": os.environ.get("MEALKIT_DRIVE_BOX_ID", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS"),
        "archive_dir": os.environ.get("MEALKIT_ARCHIVE_DIR", "반영완료"),
        "kept_dir": os.environ.get("MEALKIT_KEPT_DIR", "보관_오류·구판"),
        "rclone_timeout": float(os.environ.get("MEALKIT_RCLONE_TIMEOUT", "25")),
    }


def parse_iso(s):
    if not s:
        return None
    t = str(s).strip()
    try:
        if t.endswith("Z"):
            t = t[:-1] + "+00:00"
        d = dt.datetime.fromisoformat(t)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(KST)
    except Exception:
        return None


def mmdd_hhmm(s):
    d = parse_iso(s)
    return d.strftime("%m-%d %H:%M") if d else (str(s)[:16] if s else "")


def hhmm(s):
    d = parse_iso(s)
    return d.strftime("%H:%M") if d else ""


def date_of_epoch(ep):
    try:
        return dt.datetime.fromtimestamp(float(ep), KST).strftime("%Y-%m-%d")
    except Exception:
        return ""


# ───────────────────────────── 읽기 (모두 읽기 전용) ─────────────────────────────

def read_ledger(path):
    rows = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except Exception:
        return rows
    for ln in text.splitlines():
        if not ln.strip():
            continue
        p = ln.split("\t")
        if len(p) >= 7:
            rows[p[1]] = {"ts": p[0], "req_id": p[1], "kind": p[2], "base_sha": p[3],
                          "status": p[4], "source": p[5], "reason": p[6]}
    return rows


def _trim_ls(items):
    out = []
    for x in items or []:
        if not isinstance(x, dict):
            continue
        out.append({"Path": x.get("Path") or "", "Name": x.get("Name") or "",
                    "Size": x.get("Size"), "ModTime": x.get("ModTime") or ""})
    return out


def _rclone_lsjson(paths, sub, max_depth, timeout):
    args = [paths["rclone"], "lsjson", paths["remote"] + sub,
            "--drive-root-folder-id", paths["box_id"], "--files-only",
            "--max-depth", str(max_depth)]
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        tl = (r.stderr or "").strip().splitlines()
        raise RuntimeError("rclone rc=%s %s" % (r.returncode, (tl[-1] if tl else "")[:80]))
    data = json.loads(r.stdout or "[]")
    if not isinstance(data, list):
        raise ValueError("lsjson not list")
    return _trim_ls(data)


def get_drive(paths, offline=False):
    """코덱스_함 목록(루트 + 반영완료). 실패하면 마지막 저장본 사용."""
    cache = paths["drive_cache"]
    meta = {"live": False, "fetched_at": "", "err": "", "offline": bool(offline)}
    if not offline:
        try:
            root = _rclone_lsjson(paths, "", 1, paths["rclone_timeout"])
            arch = _rclone_lsjson(paths, paths["archive_dir"], 3, paths["rclone_timeout"])
            try:
                kept = _rclone_lsjson(paths, paths["kept_dir"], 3, paths["rclone_timeout"])
            except Exception:
                kept = []   # 폴더가 아직 없을 수 있어요(있으면 3칸째 보관함)
            obj = {"fetched_at": now_kst().isoformat(timespec="seconds"),
                   "root": root, "archive": arch, "kept": kept}
            try:
                atomic_write(cache, json.dumps(obj, ensure_ascii=False))
            except Exception:
                pass
            meta.update({"live": True, "fetched_at": obj["fetched_at"]})
            return obj, meta
        except Exception as e:  # noqa: BLE001
            meta["err"] = "%s: %s" % (type(e).__name__, str(e)[:80])
    try:
        obj = json.loads(Path(cache).read_text(encoding="utf-8"))
        meta["fetched_at"] = obj.get("fetched_at", "")
        return {"root": obj.get("root") or [], "archive": obj.get("archive") or [],
                "kept": obj.get("kept") or [], "fetched_at": meta["fetched_at"]}, meta
    except Exception:
        return {"root": [], "archive": [], "kept": [], "fetched_at": ""}, meta


def read_seen(path):
    by_name = {}
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        seen = d.get("seen") if isinstance(d, dict) else None
        if isinstance(seen, dict):
            for fid, v in seen.items():
                if isinstance(v, dict) and v.get("name"):
                    by_name[str(v["name"]).lower()] = dict(v, file_id=fid)
    except Exception:
        pass
    return by_name


def read_queue(db_path):
    out = []
    con = None
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=3)
        cur = con.execute("select id,status,claimed_by,lease_until,title,folder,updated_at,filename "
                          "from tickets")
        for r in cur.fetchall():
            out.append({"id": r[0] or "", "status": r[1] or "", "claimed_by": r[2] or "",
                        "lease_until": r[3] or "", "title": r[4] or "", "folder": r[5] or "",
                        "updated_at": r[6] or 0, "filename": r[7] or "",
                        "quarantined": False, "blocked_reason": ""})
    except Exception as _silent_e:
        print("[silent-io] scripts/mealkit_board.py:248 %r" % (_silent_e,), file=sys.stderr)
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
    return out


def read_fm(path):
    """티켓 .md 앞머리(--- ... ---)의 key: value 만 읽는다."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")[:8000]
    except Exception:
        return {}
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out = {}
    for ln in m.group(1).splitlines():
        if not ln.strip() or ln[:1].isspace():
            continue
        k, sep, v = ln.partition(":")
        if not sep:
            continue
        v = v.strip()
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1]
        out[k.strip()] = v
    return out


def load_quarantine(queue_root):
    out = []
    qdir = Path(queue_root) / "대기_격리"
    if not qdir.is_dir():
        return out
    try:
        files = sorted(qdir.glob("*.md"))
    except Exception:
        return out
    for p in files:
        fm = read_fm(p)
        if not fm:
            continue
        out.append({"id": fm.get("id", "") or p.stem, "status": fm.get("status", "대기") or "대기",
                    "claimed_by": fm.get("claimed_by", ""), "lease_until": fm.get("lease_until", ""),
                    "title": fm.get("title", ""), "updated_at": 0, "quarantined": True,
                    "blocked_reason": fm.get("blocked_reason", ""), "filename": ""})
    return out


def attach_blocked_reason(t, queue_root):
    if (t.get("blocked_reason") or "").strip() or t.get("quarantined"):
        return
    fn = t.get("filename") or ""
    if fn and t.get("status") in ("보류", "대기"):
        fm = read_fm(Path(queue_root) / fn)
        t["blocked_reason"] = fm.get("blocked_reason", "")


# ───────────────────────────── 분류 ─────────────────────────────

def short_label(name):
    s = re.sub(r"\.(zip|txt)$", "", str(name), flags=re.I)
    prefixes = ("REVIEW_ONLY_", "CODEPACK_C1_", "CODEPACK_C2_", "CODEPACK_C3_", "CODEPACK_GEM_",
                "CODEPACK_", "KODEX3_", "KODEX2_", "KODEX_", "CODEX3_", "CODEX2_", "CODEX_")
    changed = True
    while changed:
        changed = False
        for p in prefixes:
            if s.upper().startswith(p):
                s = s[len(p):]
                changed = True
                break
        m = re.match(r"^(20\d{6}[_-])", s)
        if m:
            s = s[m.end():]
            changed = True
    return s or str(name)


def origin_tag(name):
    u = str(name).upper()
    if u.startswith("REVIEW_ONLY"):
        return "검토용"
    if u.startswith("CODEPACK_C1_"):
        return "C1"
    if u.startswith("CODEPACK_C2_"):
        return "C2"
    if u.startswith("CODEPACK_C3_"):
        return "C3"
    if u.startswith("CODEPACK_GEM_"):
        return "제미나이"
    if u.startswith(("KODEX", "CODEX")):
        return "코덱스"
    return ""


def is_pack_file(name):
    n = str(name)
    low = n.lower()
    if low.endswith(".zip"):
        return True
    if low.endswith(".txt") and n.upper().startswith(PACK_TXT_PREFIXES):
        return True
    return False


def fold_enabled():
    return os.environ.get(FOLD_FLAG_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def content_dirs():
    env = (os.environ.get("MEALKIT_CONTENT_DIRS") or "").strip()
    if env:
        return [p for p in env.split(os.pathsep) if p]
    return list(DEFAULT_CONTENT_DIRS)


def _read_text_head(p, max_bytes=65536):
    try:
        with open(p, "rb") as fh:
            raw = fh.read(max_bytes)
        return raw.decode("utf-8", "ignore")
    except Exception:
        return ""


def _read_zip_head(p, max_entries=8, max_bytes=24000):
    try:
        import zipfile
        chunks = []
        with zipfile.ZipFile(p) as z:
            for nm in z.namelist():
                base = nm.rsplit("/", 1)[-1].lower()
                if base in ("readme.md", "guide.md", "manifest.json", "review_manifest.json") or nm.lower().endswith(".md"):
                    try:
                        with z.open(nm) as fh:
                            raw = fh.read(max_bytes)
                        chunks.append(raw.decode("utf-8", "ignore"))
                    except Exception as _silent_e:
                        print("[silent-io] scripts/mealkit_board.py:391 %r" % (_silent_e,), file=sys.stderr)
                if len(chunks) >= max_entries:
                    break
        return "\n".join(chunks)
    except Exception:
        return ""


def content_is_reference(name, dirs=None):
    """내용 기준 참고·검토용 판정 — REVIEW_ONLY / [미확인] 표기 많음 / 미열람 / manifest level review·hold."""
    nm = str(name or "")
    cands = [nm]
    if nm.lower().endswith(".txt"):
        cands.append(nm + ".txt")
    for d in (dirs if dirs is not None else content_dirs()):
        for c in cands:
            p = Path(d) / c
            try:
                if not p.is_file():
                    continue
            except Exception:
                continue
            if p.suffix.lower() == ".zip":
                head = _read_zip_head(p)
                if not head:
                    continue
                if ("REVIEW_ONLY" in head
                        or re.search(r'"level"\s*:\s*"?(?:review|hold)"?', head, re.I)
                        or "미열람" in head
                        or head.count("[미확인]") >= 3):
                    return True
                return False
            head = _read_text_head(p)
            if not head:
                continue
            if (head.count("[미확인]") >= 3 or "미열람" in head
                    or head.count("REVIEW_ONLY") >= 2):
                return True
            return False
    return False


def name_is_reference(name):
    raw = str(name or "").upper()
    if raw.startswith(REF_NAME_PREFIXES):
        return True
    if "MODULARIZE_SCAN" in raw:
        return True
    return short_label(name).upper().startswith(REF_NAME_PREFIXES)


def stem_of(name):
    return re.sub(r"\.(zip|txt)$", "", str(name), flags=re.I)


def build_items(ledger, drive, seen_by_name):
    items = {}

    def ensure(name):
        stem = stem_of(name)
        key = stem.lower()
        it = items.get(key)
        if it is None:
            it = {"key": key, "stem": stem, "name": name,
                  "ext": Path(name).suffix.lower().lstrip("."), "size": None, "mtime": "",
                  "archived": False, "archive_date": "", "ledger": None, "intake": None,
                  "tickets": []}
            items[key] = it
        return it

    for f in drive.get("root", []):
        nm = f.get("Name") or f.get("Path") or ""
        if not nm or not is_pack_file(nm):
            continue
        it = ensure(nm)
        it["size"] = f.get("Size")
        it["mtime"] = f.get("ModTime") or it["mtime"]

    for f in drive.get("archive", []):
        path = f.get("Path") or f.get("Name") or ""
        nm = f.get("Name") or Path(path).name
        if not nm or not is_pack_file(nm):
            continue
        adate = path.split("/")[0] if "/" in path else "기타"
        it = ensure(nm)
        it["archived"] = True
        it["archive_date"] = adate
        if not it["mtime"]:
            it["mtime"] = f.get("ModTime") or ""
        if it["size"] is None:
            it["size"] = f.get("Size")

    for rid, row in ledger.items():
        if row.get("kind") != "CODEPACK":
            continue
        if re.search(r"\.[0-9a-f]{8}$", rid):
            stem = rid.rsplit(".", 1)[0]
            ext = "zip"
        else:
            stem = rid
            ext = "txt"
        it = items.get(stem.lower())
        if it is None:
            it = ensure(stem + "." + ext)
        if it["ledger"] is None or (row.get("ts", "") > it["ledger"].get("ts", "")):
            it["ledger"] = row

    for it in items.values():
        se = seen_by_name.get(str(it["name"]).lower())
        if se:
            it["intake"] = se
    kept_names = set()
    for f in (drive.get("kept") or []):
        nm = f.get("Name") or Path(f.get("Path") or "").name
        if nm:
            kept_names.add(str(nm).lower())
    if kept_names:
        items = {k: it for k, it in items.items() if str(it.get("name") or "").lower() not in kept_names}
    return list(items.values())


def link_tickets(items, queue_rows, quarantined):
    all_t = list(queue_rows) + list(quarantined)
    by_id = {}
    for t in all_t:
        if t.get("id"):
            by_id[t["id"]] = t
    title_index = [(t, str(t.get("title") or "").lower()) for t in all_t if t.get("title")]
    for it in items:
        found = {}
        se = it.get("intake") or {}
        tid = se.get("ticket")
        if tid and tid in by_id:
            found[tid] = by_id[tid]
        stem_l = it["stem"].lower()
        sha8 = ""
        if it.get("ledger"):
            sha8 = str(it["ledger"].get("base_sha") or "").lower()[:8]
        if not sha8 and it.get("intake"):
            sha8 = str(it["intake"].get("sha256") or "").lower()[:8]
        sha_ok = bool(re.fullmatch(r"[0-9a-f]{8}", sha8))
        for t, tl in title_index:
            if len(stem_l) >= 8 and stem_l in tl:
                found.setdefault(t["id"], t)
            elif sha_ok and sha8 in tl:
                found.setdefault(t["id"], t)
        it["tickets"] = list(found.values())


TICKET_RANK = {"진행중": 0, "보류": 1, "대기": 2, "완료": 3, "취소": 4}


def ordered_tickets(tickets):
    return sorted(tickets or [], key=lambda t: (TICKET_RANK.get(t.get("status") or "", 9),
                                                 t.get("id") or ""))


def classify(it):
    """반환: ('ready'|'working'|'review'|'done', 대표 티켓 or None)"""
    if it.get("archived"):
        return "done", None
    ts = ordered_tickets(it.get("tickets"))
    for t in ts:
        if t.get("status") == "진행중":
            return "working", t
    for t in ts:
        if t.get("status") == "완료":
            return "done", t
    for t in ts:
        if (t.get("status") in ("보류", "대기")) or t.get("quarantined"):
            return "review", t
    for t in ts:
        if t.get("status") == "취소":
            return "review", t
    led = it.get("ledger")
    if led and led.get("status") == "READY_TO_PLUG":
        return "ready", None
    return "review", None


def reason_ko(raw):
    raw = str(raw or "").strip()
    if not raw:
        return "자세한 사유 없음"
    base, _, rest = raw.partition(":")
    key = base.strip().lower()
    if key in REASON_KO:
        s = REASON_KO[key]
        if rest.strip():
            s += " (%s)" % rest.strip()[:40]
        return s
    return raw[:80]


def block_reason_ko(br):
    br = str(br or "").strip()
    if not br:
        return "순서를 기다리는 중"
    if br.startswith("선행 미완료"):
        dep = br.split(":", 1)[1].strip() if ":" in br else ""
        return ("먼저 끝내야 하는 일(%s)이 남아 멈춤" % dep) if dep else "먼저 끝내야 하는 일이 남아 멈춤"
    if "반송" in br and ("격리" in br or "결정" in br):
        m = re.search(r"반송\s*(\d+)\s*회", br)
        return "여러 번 되돌아가 격리됨(반송 %s회) — 총괄팀 결정을 기다림" % (m.group(1) if m else "?")
    return br[:80]


def review_reason(it, ticket, queue_root):
    if ticket:
        st = ticket.get("status") or ""
        if ticket.get("quarantined") or st in ("보류", "대기"):
            attach_blocked_reason(ticket, queue_root)
            br = (ticket.get("blocked_reason") or "").strip()
            return block_reason_ko(br) if br else "순서를 기다리는 중"
        if st == "취소":
            return "요청이 취소됨 — 다시 필요하면 새로 요청"
    led = it.get("ledger")
    if led:
        st = str(led.get("status") or "")
        if st.startswith("WAIT(review_only"):
            return "검토용(REVIEW_ONLY) 표시가 있어 자동으로 붙이지 않음"
        if st.startswith("WAIT("):
            return "멈춤: " + reason_ko(led.get("reason") or st[5:-1])
        if st.startswith("REJECTED"):
            inner = led.get("reason") or (st[len("REJECTED("):-1] if st.endswith(")") else st)
            return "자동 검사에서 걸림 — " + reason_ko(inner)
        if st == "RECEIVED":
            return "텍스트 요청서만 접수됨 — 내용 확인 차례"
    nm = str(it.get("name") or "").upper()
    if "REVIEW_ONLY" in nm:
        return "검토용(REVIEW_ONLY) 표시가 있어 자동으로 붙이지 않음"
    if "_WAIT" in nm:
        return "대기(WAIT) 표시가 붙은 팩 — 아직 자동 검사 전"
    return "아직 검사 기록이 없어요 — 컨베이어 차례를 기다림"


def reference_decision(it, ticket, content_dirs_override=None):
    """참고함으로 접을지 1회 판정 → (is_ref, why).
    우선순위: 취소 → 활성 티켓(보류·대기·격리·진행중)=할 일 → ledger review_only/요청서 → 이름 → 내용."""
    ts = ordered_tickets(it.get("tickets"))
    for t in ts:
        if t.get("status") == "취소":
            return True, "cancelled"
    for t in ts:
        if t.get("quarantined") or t.get("status") in ("진행중", "보류", "대기", "제안함"):
            return False, "active"
    led = it.get("ledger") or {}
    st = str(led.get("status") or "")
    if st.startswith("WAIT(review_only"):
        return True, "ledger_review_only"
    if st == "RECEIVED":
        return True, "text_request"
    if name_is_reference(it.get("name")):
        return True, "name_ref"
    if content_is_reference(it.get("name"), content_dirs_override):
        return True, "content_ref"
    return False, "real"


def build_model(items, queue_root, kept=None, content_dirs_override=None, fold=True):
    buckets = {"ready": [], "working": [], "review": [], "ref": [], "done": []}
    for it in items:
        cat, tk = classify(it)
        rec = {"it": it, "cat": cat, "ticket": tk}
        if cat == "review":
            rec["reason"] = review_reason(it, tk, queue_root)
            if fold:
                is_ref, why = reference_decision(it, tk, content_dirs_override)
                rec["ref_why"] = why
                if is_ref:
                    rec["cat"] = "ref"
                    buckets["ref"].append(rec)
                    continue
        elif fold and cat == "ready":
            is_ref, why = reference_decision(it, tk, content_dirs_override)
            if is_ref:
                rec["cat"] = "ref"
                rec["ref_why"] = why
                rec["reason"] = "내용 기준 참고함(REVIEW_ONLY/[미확인] 표기) — 할 일 아님"
                buckets["ref"].append(rec)
                continue
        if cat == "done":
            d = it.get("archive_date") or ""
            if not d and tk:
                d = date_of_epoch(tk.get("updated_at") or 0)
            if not d and it.get("mtime"):
                pd = parse_iso(it["mtime"])
                d = pd.strftime("%Y-%m-%d") if pd else ""
            rec["date"] = d or "0000-00-00"
        buckets[cat].append(rec)
    # 정렬: 최근 것이 위로
    buckets["ready"].sort(key=lambda r: (r["it"].get("ledger") or {}).get("ts", ""), reverse=True)
    buckets["working"].sort(key=lambda r: (r["ticket"] or {}).get("lease_until", ""))
    buckets["review"].sort(key=lambda r: (r["it"]["stem"].lower()))
    buckets["ref"].sort(key=lambda r: (r["it"]["stem"].lower()))
    buckets["done"].sort(key=lambda r: (r["date"], (r["it"].get("mtime") or "")), reverse=True)
    counts = {k: len(v) for k, v in buckets.items()}
    counts["total"] = len(items)
    counts["kept"] = len([f for f in (kept or []) if (f.get("Name") or f.get("Path"))])
    if fold:
        counts["real_todo"] = counts["ready"] + counts["working"] + counts["review"]
    return {"buckets": buckets, "counts": counts}


# ─────────────────────────── 직전 대비 증감 (261228) ───────────────────────────

DELTA_LABELS = (
    ("ready", "바로 가능"),
    ("working", "작업중"),
    ("review", "검토·대기"),
    ("done", "이미 반영"),
)
DELTA_LABELS_FOLD = (
    ("ready", "바로 가능"),
    ("working", "작업중"),
    ("review", "진짜 대기"),
    ("ref", "참고"),
    ("done", "완료"),
)
DELTA_KEY_ORDER = ("ready", "working", "review", "ref", "done")


def _load_auto_delta():
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    try:
        import mealkit_board_auto_delta as mkd
        return mkd
    except Exception:
        return None


def read_delta_snapshot(path):
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8"))
        keys = obj.get("keys") if isinstance(obj, dict) else None
        if not isinstance(keys, dict):
            return None
        return {k: set(keys.get(k) or []) for k in keys}
    except Exception:
        return None


def snapshot_keys(model):
    return {k: [r["it"]["key"] for r in (model["buckets"].get(k) or [])] for k in DELTA_KEY_ORDER}


def format_delta_line(prev_keys, curr_keys, mkd, labels=None):
    parts = []
    for k, ko in (labels or DELTA_LABELS):
        d = mkd.compute_board_delta(
            {"ready": prev_keys.get(k, set())},
            {"ready": curr_keys.get(k, set())},
        )
        added = len(d.added.get("ready") or [])
        removed = len(d.removed.get("ready") or [])
        parts.append("%s %+d" % (ko, added - removed))
    return "직전 대비: " + " · ".join(parts)


def write_delta_snapshot(path, model, curr_keys):
    payload = {
        "v": 1,
        "saved_at": now_kst().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "counts": {k: len(curr_keys.get(k) or []) for k in DELTA_KEY_ORDER},
        "keys": {k: sorted(curr_keys.get(k) or []) for k in DELTA_KEY_ORDER},
    }
    payload["counts"]["total"] = model["counts"]["total"]
    atomic_write(path, json.dumps(payload, ensure_ascii=False))


# ─────────────────────── 발주↔납품 자동 짝짓기 (261228 · ORDER_DELIVERY_MATCH_V1) ───────────────────────

def order_match_enabled():
    return os.environ.get(ORDER_MATCH_FLAG_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _order_head_lines(p, max_bytes=4096):
    """첫 5줄만 읽는다(읽기 전용). zip은 안의 첫 문서(.md/.txt) 앞머리를 본다."""
    try:
        p = Path(p)
        if p.suffix.lower() == ".zip":
            import zipfile
            with zipfile.ZipFile(p) as z:
                for nm in z.namelist():
                    if nm.lower().endswith((".md", ".txt")):
                        with z.open(nm) as fh:
                            raw = fh.read(max_bytes)
                        return raw.decode("utf-8", "ignore").splitlines()[:5]
            return []
        with open(p, "rb") as fh:
            raw = fh.read(max_bytes)
        return raw.decode("utf-8", "ignore").splitlines()[:5]
    except Exception:
        return []


def _order_head_field(lines, key):
    rx = re.compile(r"^\s*" + re.escape(key) + r"\s*:\s*(.+?)\s*$", re.I)
    for ln in lines:
        m = rx.match(ln)
        if m:
            return m.group(1).strip()
    return ""


def _order_tokens(s):
    return [t for t in re.split(r"[^0-9A-Za-z가-힣]+", str(s or "").upper()) if t]


def _order_core_tokens(stem):
    toks = _order_tokens(stem)
    if toks and toks[0] == "ORDER":
        toks = toks[1:]
    while toks and (re.fullmatch(r"20\d{6}", toks[-1]) or re.fullmatch(r"V\d+", toks[-1])):
        toks = toks[:-1]
    return toks


def _order_delivery_hits(order, deliveries):
    """발주 1건에 붙은 납품 목록. ① 첫 5줄 REQ_ID 일치 ② 파일명 토큰 일치."""
    hits = []
    o_rid = str(order.get("req_id") or "").strip().upper()
    core = order.get("core") or []
    for d in deliveries:
        d_rid = str(d.get("req_id") or "").strip().upper()
        why = ""
        if o_rid and d_rid and o_rid == d_rid:
            why = "req_id"
        elif len(core) == 1 and len(core[0]) >= 6 and core[0] in d["tokens"]:
            why = "name_token"
        elif len(core) >= 2:
            n = len(core)
            dt = d["tokens"]
            if any(dt[i:i + n] == core for i in range(len(dt) - n + 1)):
                why = "name_tokens"
        if why:
            hits.append({"name": d["name"], "archived": d["archived"], "why": why})
    return hits


def scan_order_delivery(root=None):
    """코덱스_함 미러(루트 + 반영완료/)에서 ORDER_*.txt 발주와 납품 파일을 읽어 짝짓는다.
    전부 읽기 전용 — 쓰기·삭제·외부 호출 없음."""
    out = {"dir": "", "orders": [], "n_orders": 0, "arrived": 0, "waiting": 0}
    if root:
        base = Path(root)
    else:
        dirs = content_dirs()
        env_dir = (os.environ.get("MEALKIT_ORDER_DIR") or "").strip()
        base = Path(env_dir or (dirs[0] if dirs else ""))
    out["dir"] = str(base)
    try:
        if not base.is_dir():
            return out
        root_items = sorted(base.iterdir(), key=lambda p: p.name)
    except Exception:
        return out
    cand = []
    for p in root_items:
        try:
            if not p.is_file():
                continue
        except Exception:
            continue
        u = p.name.upper()
        ext = p.suffix.lower()
        if u.startswith("ORDER_") and ext in (".txt", ".md"):
            head = _order_head_lines(p)
            kind = _order_head_field(head, "KIND")
            if kind and kind.upper() != "ORDER":
                continue   # KIND: GUIDE 같은 안내 문서는 발주가 아님
            cand.append({"kind": "order", "name": p.name, "stem": p.stem,
                         "req_id": _order_head_field(head, "REQ_ID")})
        elif ext in (".txt", ".md", ".zip") and (
                u.startswith("CODEPACK_") or u.startswith("ADVISORY_") or ext == ".zip"):
            cand.append({"kind": "delivery", "name": p.name, "stem": p.stem, "archived": False,
                         "path": str(p)})
    arch = base / "반영완료"
    try:
        arch_ok = arch.is_dir()
    except Exception:
        arch_ok = False
    if arch_ok:
        for dp, _dns, fns in os.walk(str(arch)):
            for fn in sorted(fns):
                u = fn.upper()
                ext = Path(fn).suffix.lower()
                if ext in (".txt", ".md", ".zip") and (
                        u.startswith("CODEPACK_") or u.startswith("ADVISORY_") or ext == ".zip"):
                    cand.append({"kind": "delivery", "name": fn, "stem": Path(fn).stem,
                                 "archived": True, "path": str(Path(dp) / fn)})
    orders = []
    deliveries = []
    seen_del = set()
    for c in cand:
        if c["kind"] == "order":
            c["req_id"] = c.get("req_id") or c["stem"]   # REQ_ID 없으면 파일명 stem
            c["core"] = _order_core_tokens(c["stem"])
            c["label"] = re.sub(r"_20\d{6}$", "", c["stem"]) or c["stem"]
            orders.append(c)
            continue
        key = c["name"].lower()
        if key in seen_del:
            continue
        seen_del.add(key)
        head = _order_head_lines(c["path"])
        c["req_id"] = _order_head_field(head, "REQ_ID")
        c["tokens"] = _order_tokens(c["stem"])
        deliveries.append(c)
    rows = []
    for o in orders:
        hits = _order_delivery_hits(o, deliveries)
        rows.append({"name": o["name"], "label": o["label"], "req_id": o["req_id"] or o["stem"],
                     "delivered": bool(hits), "deliveries": hits})
    rows.sort(key=lambda r: (r["delivered"], r["label"].upper()))   # 대기 먼저
    out["orders"] = rows
    out["n_orders"] = len(rows)
    out["arrived"] = sum(1 for r in rows if r["delivered"])
    out["waiting"] = out["n_orders"] - out["arrived"]
    return out


def render_order_match_lines(order_match):
    if not order_match or not order_match.get("orders"):
        return []
    L = ["**📨 발주 현황: 발주 %d건 · 도착 %d · 대기 %d**"
         % (order_match["n_orders"], order_match["arrived"], order_match["waiting"])]
    for r in order_match["orders"]:
        if r["delivered"]:
            names = [h["name"] + (" (반영완료)" if h.get("archived") else "") for h in r["deliveries"]]
            L.append("- ✅ **%s** ← %s" % (r["label"], " · ".join(names)))
        else:
            L.append("- ⏳ **%s** — 납품 기다리는 중" % r["label"])
    L.append("")
    return L


# ─────────────── 지금 점유 중 & 최신 정본 (270101 · BOARD_LIVE_CLAIMS_V1) ───────────────
#  상단 요약 블록(≤15줄, 0토큰·읽기 전용): 정본 SHA 2줄 + 진행중 티켓·점유 파일 + core_lock open 수.
#  롤백(1초): BOARD_LIVE_CLAIMS_V1=0 → 기존 출력 100% 그대로.

def live_claims_enabled():
    return os.environ.get(LIVE_CLAIMS_FLAG_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _claim_doc_line(label, path):
    """정본 1줄: 이름 · `sha앞8` · YYYY-MM-DD HH:MM (없으면 '없음')."""
    try:
        p = Path(path)
        import hashlib
        h = hashlib.sha256(p.read_bytes()).hexdigest()[:8]
        mt = dt.datetime.fromtimestamp(p.stat().st_mtime, KST).strftime("%Y-%m-%d %H:%M")
        return "- 정본 `%s` · `%s` · %s" % (label, h, mt)
    except Exception:
        return "- 정본 `%s` · 없음" % label


def _claim_core_lock(home):
    """(open 수, 예약 수) — core_lock.py status --json 읽기 전용 호출. 실패면 None."""
    try:
        script = Path(home) / "scripts" / "core_lock.py"
        if not script.is_file():
            return None
        r = subprocess.run([sys.executable, str(script), "status", "--json"],
                           capture_output=True, text=True, timeout=6)
        d = json.loads((r.stdout or "").strip() or "{}")
        if not d.get("ok"):
            return None
        return int(d.get("open_count") or 0), int(d.get("reservations_count") or 0)
    except Exception:
        return None


def _claim_files_of(queue_root, filename, title):
    """진행중 티켓의 점유 파일 이름 — .md 앞머리 target_file/files, 없으면 제목의 file:…. 읽기 전용."""
    names = []
    fm = read_fm(Path(queue_root) / filename) if filename else {}
    for key in ("target_file", "files"):
        for part in str(fm.get(key) or "").split(","):
            part = part.strip().strip('"').strip("'").rstrip("/")
            if part:
                b = os.path.basename(part)
                if b and b not in names:
                    names.append(b)
    if not names:
        m = re.search(r"file:([^\s—]+)", str(title or ""))
        if m:
            names.append(os.path.basename(m.group(1).rstrip(".,)")))
    if not names:
        return "-"
    out = "+".join(names[:2])
    return out if len(out) <= 44 else out[:43] + "…"


def _claim_ticket_lines(rows, queue_root, max_lines=10):
    """진행중 티켓 줄(최대 max_lines줄) — 비어 있으면 '점유 0건'."""
    if not rows:
        return ["- 점유 0건"]
    rows = sorted(rows, key=lambda t: (str(t.get("lease_until") or "9999"), str(t.get("id") or "")))
    out = []
    for t in rows[:max_lines]:
        f = _claim_files_of(queue_root, t.get("filename") or "", t.get("title") or "")
        until = hhmm(t.get("lease_until")) or "시간 미정"
        title = re.sub(r"\s+", " ", str(t.get("title") or "")).strip()
        tag = (" · " + (title[:22] + ("…" if len(title) > 22 else ""))) if title else ""
        out.append("- `%s` @%s · `%s` · ~%s%s"
                   % (t.get("id") or "-", t.get("claimed_by") or "누군가", f, until, tag))
    if len(rows) > max_lines:
        out.append("- … 외 %d건" % (len(rows) - max_lines))
    return out


def render_live_claims(paths, queue_rows):
    """상단 요약 블록(≤15줄) — 최신 정본 2줄 + 진행중 점유 티켓 + core_lock open 수."""
    home = paths.get("home") or Path("/home/fred9303/.hermes")
    L = ["## 🚦 지금 점유 중 & 최신 정본"]
    L.append(_claim_doc_line("PLAYBOOK_CURRENT.md", Path(home) / "docs" / "PLAYBOOK_CURRENT.md"))
    L.append(_claim_doc_line("DECISIONS_LATEST.md", Path(home) / "docs" / "DECISIONS_LATEST.md"))
    rows = [r for r in (queue_rows or []) if (r.get("status") or "") == "진행중" and not r.get("quarantined")]
    lock = _claim_core_lock(home)
    lock_txt = ((("core_lock open %d" % lock[0]) + (", 예약 %d" % lock[1] if lock[1] else ""))
                if lock else "core_lock 확인불가")
    L.append("- 진행중 티켓 %d건 · %s" % (len(rows), lock_txt))
    L.extend(_claim_ticket_lines(rows, paths.get("queue_root") or "", max_lines=10))
    return L[:15]


# ───────────────────────────── 출력 ─────────────────────────────

def render_board(model, dmeta, paths, delta_line=None, fold=True, order_match=None, done_metrics=None,
                 queue_rows=None):
    b = model["buckets"]
    c = model["counts"]
    labels = {}
    for _cat in ("ready", "working", "review", "ref", "done"):
        for _r in b[_cat]:
            _it = _r["it"]
            labels[_it["key"]] = short_label(_it["name"])
    _dup = {}
    for _v in labels.values():
        _dup[_v] = _dup.get(_v, 0) + 1

    def disp(it):
        lb = labels.get(it["key"], short_label(it["name"]))
        # 같은 짧은 이름이 둘이면 파일 줄기 전체로 구분해요 (예: CODEPACK_GUIDE_... vs GUIDE_...)
        return it["stem"] if _dup.get(lb, 0) > 1 else lb

    now = now_kst().strftime("%Y-%m-%d %H:%M")
    L = []
    L.append("# 📦 밀키트 현황판")
    L.append("")
    L.append("_갱신: %s KST · 0토큰 자동 · 읽기 전용_" % now)
    L.append("")
    if live_claims_enabled():
        L.extend(render_live_claims(paths, queue_rows))
        L.append("")
    if fold:
        L.append("**전체 %d개 · 진짜 할 일 %d (바로 가능 %d · 작업중 %d · 진짜 대기 %d) · 참고 %d · 완료 %d**"
                 % (c["total"], c.get("real_todo", c["ready"] + c["working"] + c["review"]),
                    c["ready"], c["working"], c["review"], c.get("ref", 0), c["done"]))
    else:
        L.append("**전체 %d개 · 바로 가능 %d · 작업중 %d · 검토·대기 %d · 이미 반영 %d**"
                 % (c["total"], c["ready"], c["working"], c["review"], c["done"]))
    if delta_line:
        L.append(delta_line)
    if done_metrics:
        # 261229: '부품 개수' 대신 완료 결과 항목 — 고친 파일·깨진 수·토큰 절감 (+ 완료 시 요약 1줄)
        L.append("**완료 결과(%s): 고친 파일 %d개 · 깨진 수 %d개 · 토큰 절감 약 %s개**"
                 % (done_metrics.get("date") or now[:10],
                    int(done_metrics.get("fixed_files") or 0),
                    int(done_metrics.get("broken") or 0),
                    f"{int(done_metrics.get('token_saved') or 0):,}"))
    if c.get("kept"):
        L.append("")
        L.append("_보관_오류·구판에 따로 모아 둔 것 %d건은 밀키트 개수에서 빼요 (잘못된 사본·옛 구판)._"
                 % c["kept"])
    L.append("")
    om_lines = render_order_match_lines(order_match)
    if om_lines:
        L.extend(om_lines)
    L.append("> 📮 **단일 택배함 3칸**: `코덱스_함/`(맨 앞)=아직 안 끝난 할 일만 · "
             "`코덱스_함/반영완료/YYYY-MM-DD/`=끝난 것(자동 무삭제 이동) · "
             "`코덱스_함/보관_오류·구판/`=잘못 변환된 구글 문서 사본·옛 지문 구판(무삭제 이동).")
    L.append("> 📮 **넣는 곳 1곳 통일**: 코덱스·제미나이, `.zip`·`.txt` 모두 **코덱스_함 한 곳**에만 넣어요 "
             "— 보낸 쪽·성격은 파일명 앞표시 `CODEPACK_C1_` · `CODEPACK_GEM_` · `REVIEW_ONLY_`로 구분하고, "
             "예전 상자(`제미나이_함`·`총괄_함`)는 지우지 않고 기록 보존용(읽기 전용)으로만 남겨요.")
    if not dmeta.get("live"):
        if dmeta.get("fetched_at"):
            L.append("> ⚠️ 지금 드라이브 목록을 못 읽어 **%s 저장본** 기준으로 보여요."
                     % str(dmeta.get("fetched_at"))[11:16])
        else:
            L.append("> ⚠️ 지금 드라이브 목록을 못 읽었어요 — 컨베이어 원장 기준으로만 보여요.")
    L.append("")

    # 1. 바로 붙일 수 있는 것
    L.append("## 1. 바로 붙일 수 있는 것 (%d개)" % c["ready"])
    if not b["ready"]:
        L.append("- 지금은 없어요.")
    for r in b["ready"]:
        it = r["it"]
        led = it.get("ledger") or {}
        tag = origin_tag(it["name"])
        tagpart = (" · %s" % tag) if tag else ""
        when = mmdd_hhmm(led.get("ts") or it.get("mtime"))
        L.append("- **%s**%s — 자동 검사 통과(지문·문법 정상) · %s"
                 % (disp(it), tagpart, when))
    L.append("")

    # 2. 누가 작업 중인 것
    L.append("## 2. 누가 작업 중인 것 (%d개)" % c["working"])
    if not b["working"]:
        L.append("- 지금은 없어요.")
    for r in b["working"]:
        it = r["it"]
        t = r["ticket"] or {}
        tag = origin_tag(it["name"])
        tagpart = (" · %s" % tag) if tag else ""
        until = hhmm(t.get("lease_until"))
        L.append("- **%s**%s — 담당 %s · %s까지 · 티켓 %s"
                 % (disp(it), tagpart, t.get("claimed_by") or "누군가",
                    until or "시간 미정", t.get("id") or "-"))
    L.append("")

    # 3. 진짜 확인·처리 필요한 것 (접힘 켜짐) / 예전 검토·대기 중인 것 (롤백)
    L.append(("## 3. 진짜 확인·처리 필요한 것 (%d개)" if fold else "## 3. 검토·대기 중인 것 (%d개)") % c["review"])
    if not b["review"]:
        L.append("- 지금은 없어요.")
    for r in b["review"]:
        it = r["it"]
        t = r.get("ticket") or {}
        tag = origin_tag(it["name"])
        tagpart = (" · %s" % tag) if tag else ""
        tp = ""
        if t:
            tstat = "대기 격리" if t.get("quarantined") else (t.get("status") or "")
            tp = " · 티켓 %s(%s)" % (t.get("id") or "-", tstat)
        L.append("- **%s**%s — %s%s"
                 % (disp(it), tagpart, r.get("reason") or "", tp))
    L.append("")

    # 4. 참고·검토함 (자동 접힘) — 할 일 숫자에서 빼요
    if fold:
        L.append("## 4. 참고·검토함 (자동 접힘) (%d개)" % c.get("ref", 0))
        if not b["ref"]:
            L.append("- 지금은 없어요.")
        else:
            L.append("<details>")
            L.append("<summary>참고·검토용 %d개 — 할 일 숫자에서 빼요 · 눌러서 펼치기</summary>" % c.get("ref", 0))
            L.append("")
            for r in b["ref"]:
                it = r["it"]
                t = r.get("ticket") or {}
                tag = origin_tag(it["name"])
                tagpart = (" · %s" % tag) if tag else ""
                tp = ""
                if t:
                    tstat = "대기 격리" if t.get("quarantined") else (t.get("status") or "")
                    tp = " · 티켓 %s(%s)" % (t.get("id") or "-", tstat)
                L.append("- **%s**%s — %s%s"
                         % (disp(it), tagpart, r.get("reason") or "", tp))
            L.append("")
            L.append("</details>")
        L.append("")

    # 5. 이미 반영된 것 (최근 15건)
    done = b["done"]
    L.append(("## 5. 이미 반영된 것 (최근 15건 · 전체 %d개)" if fold else "## 4. 이미 반영된 것 (최근 15건 · 전체 %d개)") % len(done))
    if not done:
        L.append("- 지금은 없어요.")
    for r in done[:15]:
        it = r["it"]
        t = r.get("ticket") or {}
        tag = origin_tag(it["name"])
        tagpart = (" · %s" % tag) if tag else ""
        if it.get("archived"):
            extra = " — 반영완료 보관함"
        elif t:
            extra = " — %s 님이 완료(티켓 %s) · 보관칸 이동 전" % (t.get("claimed_by") or "누군가",
                                                              t.get("id") or "-")
        else:
            extra = ""
        L.append("- %s · **%s**%s%s" % (r["date"], disp(it), tagpart, extra))
    if len(done) > 15:
        L.append("- … 그 밖에 %d건 더 있어요." % (len(done) - 15))
    L.append("")
    L.append("_출처: 컨베이어 영수증 원장 · 코덱스_함(반영완료 포함) · queue.db(읽기 전용) — 담당: mealkit_board.py_")
    L.append("")
    return "\n".join(L)


# ───────────────────────────── 쓰기 ─────────────────────────────

def done_metrics_enabled():
    return os.environ.get(DONE_METRICS_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def done_summary_path(state_dir=None):
    if os.environ.get(DONE_SUMMARY_ENV):
        return Path(os.environ[DONE_SUMMARY_ENV])
    return Path(state_dir or (Path.home() / ".hermes" / "state")) / "MEALKIT_DONE_SUMMARY.txt"


def build_done_metrics(state_dir=None, ledger_path=None):
    """261229 완료 결과 항목 — 고친 파일·깨진 수·토큰 절감(읽기 전용·0토큰).
    · 고친 파일: 오늘 work_core_runs 영수증의 files_sha256 파일 중복 제거 개수
    · 깨진 수 : 오늘 verify.ok=False 영수증 + 원장 REJECTED 행
    · 토큰 절감: prep_reuse_usage_summary.json 의 절감 추정 합(문자/2.5 근사)"""
    st = Path(state_dir or (Path.home() / ".hermes" / "state"))
    today = now_kst().strftime("%Y-%m-%d")
    today_compact = today.replace("-", "")
    fixed_files = set()
    broken = 0
    runs = 0
    rdir = st / "work_core_runs"
    if rdir.is_dir():
        try:
            for p in rdir.glob("run_%s_*.json" % today_compact):
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    continue
                runs += 1
                fsh = d.get("files_sha256")
                if isinstance(fsh, dict):
                    fixed_files.update(str(k) for k in fsh.keys())
                v = d.get("verify") or {}
                if isinstance(v, dict) and v.get("ok") is False:
                    broken += 1
        except Exception:
            pass
    try:
        lp = Path(ledger_path) if ledger_path else (st / "cloud_comm_receipts.tsv")
        if lp.is_file():
            for ln in lp.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = ln.split("\t")
                if len(parts) >= 5 and str(parts[0]).startswith(today) and "REJECTED" in str(parts[4]):
                    broken += 1
    except Exception:
        pass
    token_saved = 0.0
    try:
        j = json.loads((st / "prep_reuse_usage_summary.json").read_text(encoding="utf-8"))
        tk = j.get("tokens") or {}
        token_saved = float(tk.get("saved_tokens_queue_estimate") or 0) + float(tk.get("saved_tokens_usage_estimate") or 0)
    except Exception:
        pass
    return {"date": today, "fixed_files": len(fixed_files), "broken": broken,
            "token_saved": int(round(token_saved)), "runs": runs}


def write_done_summary(state_dir, metrics, counts=None):
    """완료 시 요약 1줄 갱신 — state/MEALKIT_DONE_SUMMARY.txt (원자 쓰기)."""
    try:
        p = done_summary_path(state_dir)
        line = ("%s KST 완료 결과: 고친 파일 %d개 · 깨진 수 %d개 · 토큰 절감 약 %s개"
                % (now_kst().strftime("%Y-%m-%d %H:%M"), int(metrics.get("fixed_files") or 0),
                   int(metrics.get("broken") or 0), f"{int(metrics.get('token_saved') or 0):,}"))
        if counts:
            line += " (전체 %d · 완료 %d)" % (counts.get("total", 0), counts.get("done", 0))
        atomic_write(p, line + "\n")
        return p
    except Exception:
        return None


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, str(path))
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise


def acquire_lock(out_path):
    lock_path = Path(str(out_path) + ".lock")
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock_path, "a+", encoding="utf-8")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fh
    except Exception:
        try:
            fh.close()
        except Exception:
            pass
        return None


def run_once(offline=False, quiet=False):
    if not enabled():
        if not quiet:
            print("[MEALKIT] 건너뜀 — %s=0" % FLAG_ENV)
        return 0
    paths = env_paths()
    lock_fh = acquire_lock(paths["out"])
    if lock_fh is None:
        if not quiet:
            print("[MEALKIT] 다른 실행 중 — 이번엔 건너뜀")
        return 0
    try:
        t0 = time.time()
        ledger = read_ledger(paths["ledger"])
        drive, dmeta = get_drive(paths, offline=offline)
        seen = read_seen(paths["seen"])
        queue_rows = read_queue(paths["queue_db"])
        quar = load_quarantine(paths["queue_root"])
        items = build_items(ledger, drive, seen)
        link_tickets(items, queue_rows, quar)
        fold_on = fold_enabled()
        model = build_model(items, paths["queue_root"], kept=drive.get("kept"),
                            content_dirs_override=content_dirs(), fold=fold_on)
        delta_line = None
        mkd = _load_auto_delta()
        delta_on = bool(mkd is not None and mkd._enabled())
        curr_keys = snapshot_keys(model) if delta_on else None
        if delta_on:
            prev_keys = read_delta_snapshot(paths["delta_last"])
            labels = DELTA_LABELS_FOLD if fold_on else DELTA_LABELS
            if prev_keys is not None and (not fold_on or "ref" in prev_keys):
                delta_line = format_delta_line(prev_keys, curr_keys, mkd, labels=labels)
        order_match = scan_order_delivery() if order_match_enabled() else None
        done_metrics = None
        if done_metrics_enabled():
            done_metrics = build_done_metrics(paths["out"].parent, paths["ledger"])
        text = render_board(model, dmeta, paths, delta_line=delta_line, fold=fold_on,
                            order_match=order_match, done_metrics=done_metrics, queue_rows=queue_rows)
        atomic_write(paths["out"], text)
        if done_metrics is not None:
            write_done_summary(paths["out"].parent, done_metrics, model["counts"])
        if delta_on:
            write_delta_snapshot(paths["delta_last"], model, curr_keys)
        c = model["counts"]
        if not quiet:
            print("[MEALKIT] board ok: 전체 %d · 바로 가능 %d · 작업중 %d · 진짜 대기 %d · 참고 %d · 완료 %d → %s (드라이브 %s, %.1fs)"
                  % (c["total"], c["ready"], c["working"], c["review"], c.get("ref", 0), c["done"],
                     paths["out"], "실시간" if dmeta.get("live") else "저장본", time.time() - t0))
        return 0
    except Exception as e:  # noqa: BLE001
        print("[MEALKIT] ERROR %s: %s" % (type(e).__name__, str(e)[:200]), file=sys.stderr)
        return 1
    finally:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            lock_fh.close()
        except Exception:
            pass


# ───────────────────────────── selftest (합성) ─────────────────────────────

def _hex64(prefix8):
    p = (prefix8 * 8)[:64]
    return p


def _vfy_zip(stem, sha8):
    return "%s.%s" % (stem, sha8)


def run_selftest():
    import zipfile
    passed = 0
    failed = 0

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("[PASS] " + name)
        else:
            failed += 1
            print("[FAIL] %s :: %s" % (name, str(detail)[:300]))

    old_env = dict(os.environ)
    try:
        with tempfile.TemporaryDirectory(prefix="mealkit_selftest_") as td:
            tdp = Path(td)
            state = tdp / "state"
            qroot = tdp / "local_queue" / "백로그_큐"
            nas = tdp / "nas_share"
            (state).mkdir(parents=True)
            (qroot / "보류" / "선행대기").mkdir(parents=True)
            (qroot / "대기_격리").mkdir(parents=True)
            nas.mkdir(parents=True)

            # 내용 기준 판정용 합성 파일 (코덱스_함 미러 역할)
            (nas / "CODEPACK_20260101_GEM_GUIDE_v1.txt").write_text(
                "REQ_ID: GEM_GUIDE\nKIND: CODEPACK\n- 클라우드 샌드박스 환경이라 라이브 원문 파일은 미열람 상태입니다.\n"
                + "[미확인]\n" * 5, encoding="utf-8")
            (nas / "CODEPACK_20260101_CODE_PACK_v1.txt").write_text(
                "REQ_ID: CODE_PACK\nKIND: CODEPACK\n- py_compile PASS · selftest 11/11 PASS\n- 1줄 [미확인]\n",
                encoding="utf-8")
            with zipfile.ZipFile(nas / "CODEPACK_20260101_CONTENT_REF_ZIP_v1.zip", "w") as z:
                z.writestr("manifest.json", '{"level": "review", "production_verified": false}')
                z.writestr("GUIDE.md", "# 검토용 manifest level review")
            with zipfile.ZipFile(nas / "CODEPACK_20260101_READY_REVIEW_v1.zip", "w") as z:
                z.writestr("manifest.json", '{"schema": "N100_REVIEW_ONLY_V1", "level": "REVIEW_ONLY"}')
                z.writestr("GUIDE.md", "# REVIEW_ONLY 문서")
            with zipfile.ZipFile(nas / "CODEPACK_20260101_CANCEL_PACK_v1.zip", "w") as z:
                z.writestr("README.md", "# 실코드 (취소된 요청)")

            led_rows = [
                ("2026-01-01T10:00:00+09:00", _vfy_zip("CODEPACK_20260101_READY_ALPHA_v1", "11111111"),
                 "CODEPACK", _hex64("11111111"), "READY_TO_PLUG", "NAS:총괄_함", "ok"),
                ("2026-01-01T10:01:00+09:00", _vfy_zip("CODEPACK_C1_READY_BETA_v1", "22222222"),
                 "CODEPACK", _hex64("22222222"), "READY_TO_PLUG", "NAS:총괄_함", "ok"),
                ("2026-01-01T10:02:00+09:00", _vfy_zip("CODEPACK_GEM_READY_GAMMA_v1", "33333333"),
                 "CODEPACK", _hex64("33333333"), "READY_TO_PLUG", "NAS:총괄_함", "ok"),
                ("2026-01-01T10:02:30+09:00", _vfy_zip("CODEPACK_20260101_READY_REVIEW_v1", "88888888"),
                 "CODEPACK", _hex64("88888888"), "READY_TO_PLUG", "NAS:총괄_함", "ok"),
                ("2026-01-01T10:03:00+09:00", _vfy_zip("REVIEW_ONLY_20260101_CHECK_PACK_v1", "44444444"),
                 "CODEPACK", _hex64("44444444"), "WAIT(review_only:manifest.json:REVIEW_ONLY)",
                 "NAS:총괄_함", "review_only:manifest.json:REVIEW_ONLY"),
                ("2026-01-01T10:04:00+09:00", _vfy_zip("CODEPACK_20260101_BAD_PACK_v1", "55555555"),
                 "CODEPACK", _hex64("55555555"), "REJECTED(py_syntax:mod.py)", "NAS:총괄_함",
                 "py_syntax:mod.py"),
                ("2026-01-01T10:05:00+09:00", "CODEPACK_TXT_REQ_20260101", "CODEPACK", "UNVERIFIED",
                 "WAIT(base_sha_unverified)", "UNKNOWN:총괄_함", "base_sha_unverified"),
                ("2026-01-01T10:06:00+09:00", "CODEPACK_20260101_GEM_GUIDE_v1", "CODEPACK", "UNVERIFIED",
                 "WAIT(base_sha_unverified)", "ACTIVE:제미나이_함", "base_sha_unverified"),
                ("2026-01-01T10:07:00+09:00", _vfy_zip("CODEPACK_20260101_CONTENT_REF_ZIP_v1", "66666666"),
                 "CODEPACK", _hex64("66666666"), "WAIT(base_sha_unverified)", "NAS:총괄_함",
                 "base_sha_unverified"),
                ("2026-01-01T10:08:00+09:00", _vfy_zip("CODEPACK_20260101_CANCEL_PACK_v1", "99999999"),
                 "CODEPACK", _hex64("99999999"), "WAIT(review_only:README.md:REVIEW_ONLY)",
                 "NAS:총괄_함", "review_only"),
                ("2026-01-01T10:09:00+09:00", _vfy_zip("CODEPACK_20260101_KEPT_PACK_v1", "77777777"),
                 "CODEPACK", _hex64("77777777"), "WAIT(base_sha_unverified)", "NAS:총괄_함",
                 "base_sha_unverified"),
            ]
            ledger_path = state / "cloud_comm_receipts.tsv"
            ledger_path.write_text("\n".join("\t".join(r) for r in led_rows) + "\n", encoding="utf-8")

            root_files = [
                ("CODEPACK_20260101_READY_ALPHA_v1.zip", 1000),
                ("CODEPACK_C1_READY_BETA_v1.zip", 1100),
                ("CODEPACK_GEM_READY_GAMMA_v1.zip", 1200),
                ("CODEPACK_20260101_READY_REVIEW_v1.zip", 1250),
                ("CODEPACK_20260101_WORK_PACK_v1.zip", 1300),
                ("CODEPACK_20260101_DONE_TICKET_PACK_v1.zip", 1400),
                ("CODEPACK_20260101_TRIAGE_PACK_v1.zip", 1500),
                ("CODEPACK_20260101_QUAR_PACK_v1.zip", 1600),
                ("REVIEW_ONLY_20260101_CHECK_PACK_v1.zip", 1700),
                ("CODEPACK_20260101_BAD_PACK_v1.zip", 1800),
                ("CODEPACK_20260101_NORECORD_PACK_v1.zip", 1900),
                ("CODEPACK_TXT_REQ_20260101.txt", 300),
                ("CODEPACK_20260101_GEM_GUIDE_v1.txt", 320),
                ("CODEPACK_20260101_CONTENT_REF_ZIP_v1.zip", 640),
                ("CODEPACK_20260101_CANCEL_PACK_v1.zip", 660),
                ("NOTES_README.md", 50),
            ]
            cache = {
                "fetched_at": "2026-01-01T11:00:00+09:00",
                "root": [{"Path": n, "Name": n, "Size": s, "ModTime": "2026-01-01T09:00:00Z"}
                         for n, s in root_files],
                "archive": [{"Path": "2026-01-01/CODEPACK_20260101_ARCHIVED_PACK_v1.zip",
                             "Name": "CODEPACK_20260101_ARCHIVED_PACK_v1.zip", "Size": 2000,
                             "ModTime": "2026-01-01T08:00:00Z"}],
                "kept": [{"Path": "2026-01-01/OLD_COPY_MISTAKE.docx",
                          "Name": "OLD_COPY_MISTAKE.docx", "Size": 10,
                          "ModTime": "2026-01-01T07:00:00Z"},
                         {"Path": "2026-01-01/CODEPACK_20260101_KEPT_PACK_v1.zip",
                          "Name": "CODEPACK_20260101_KEPT_PACK_v1.zip", "Size": 10,
                          "ModTime": "2026-01-01T07:00:00Z"}],
            }
            (state / "mealkit_board_drive_cache.json").write_text(
                json.dumps(cache, ensure_ascii=False), encoding="utf-8")

            seen = {"v": 1, "seen": {
                "fid1": {"name": "CODEPACK_20260101_WORK_PACK_v1.zip", "status": "ticketed",
                         "ticket": "T-1", "sha256": _hex64("aaaaaaaa")},
                "fid2": {"name": "CODEPACK_20260101_DONE_TICKET_PACK_v1.zip", "status": "ticketed",
                         "ticket": "T-2", "sha256": _hex64("bbbbbbbb")},
                "fid3": {"name": "CODEPACK_20260101_TRIAGE_PACK_v1.zip", "status": "ticketed",
                         "ticket": "T-3", "sha256": _hex64("cccccccc")},
                "fid5": {"name": "CODEPACK_20260101_CANCEL_PACK_v1.zip", "status": "ticketed",
                         "ticket": "T-5", "sha256": _hex64("dddddddd")},
            }}
            (state / "codepack_intake_seen.json").write_text(
                json.dumps(seen, ensure_ascii=False), encoding="utf-8")

            db = state / "queue.db"
            con = sqlite3.connect(str(db))
            con.execute("create table tickets (filename text, id text, folder text, status text, "
                        "owner text, claimed_by text, priority text, title text, stage text, tier text, "
                        "lease_until text, resume_after text, updated_at real)")
            rows = [
                ("진행중/worker_a/auto_T-1.md", "T-1", "진행중", "진행중", "any", "worker_a", "2",
                 "[코드팩 자동접수] CODEPACK_20260101_WORK_PACK_v1.zip (sha8 aaaaaaaa)", "실행", "light",
                 "2026-01-01T12:00:00+09:00", "", 1767236000.0),
                ("완료/기타/auto_T-2.md", "T-2", "완료", "완료", "any", "worker_b", "2",
                 "[코드팩 자동접수] CODEPACK_20260101_DONE_TICKET_PACK_v1.zip (sha8 bbbbbbbb)", "실행", "light",
                 "2026-01-01T11:30:00+09:00", "", 1767230000.0),
                ("보류/선행대기/auto_T-3.md", "T-3", "보류", "보류", "any", "", "2",
                 "[코드팩 자동접수] CODEPACK_20260101_TRIAGE_PACK_v1.zip (sha8 cccccccc)", "실행", "light",
                 "2026-01-01T11:00:00+09:00", "", 1767228000.0),
                ("취소/auto_T-5.md", "T-5", "취소", "취소", "any", "worker_c", "2",
                 "[코드팩 자동접수] CODEPACK_20260101_CANCEL_PACK_v1.zip (sha8 dddddddd)", "실행", "light",
                 "2026-01-01T10:30:00+09:00", "", 1767227000.0),
            ]
            con.executemany("insert into tickets values (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            con.commit()
            con.close()
            (qroot / "보류" / "선행대기" / "auto_T-3.md").write_text(
                "---\nid: \"T-3\"\nstatus: \"보류\"\n"
                "blocked_reason: \"선행 미완료: T-0\"\n---\nbody\n", encoding="utf-8")
            (qroot / "대기_격리" / "auto_T-4_코드팩_자동접수.md").write_text(
                "---\nid: \"T-4\"\nstatus: \"대기\"\n"
                "title: \"[코드팩 자동접수] CODEPACK_20260101_QUAR_PACK_v1.zip (sha8 dddddddd)\"\n"
                "blocked_reason: \"반송 격리: 반송 3회 — 총괄팀 결정 필요\"\n---\nbody\n",
                encoding="utf-8")

            os.environ["MEALKIT_HOME"] = str(tdp)
            os.environ["MEALKIT_STATE_DIR"] = str(state)
            os.environ["MEALKIT_QUEUE_ROOT"] = str(qroot)
            os.environ["MEALKIT_CONTENT_DIRS"] = str(nas)
            os.environ.pop(FLAG_ENV, None)
            os.environ.pop("MEALKIT_DELTA_V1", None)
            os.environ.pop(FOLD_FLAG_ENV, None)

            out_path = state / "MEALKIT_BOARD.md"
            led_before = ledger_path.read_bytes()

            # 1) 첫 실행 (접힘 기본 ON · 오프라인 = 저장본 사용)
            rc = run_once(offline=True, quiet=True)
            check("rc0_first_run", rc == 0, rc)
            check("board_created", out_path.exists() and out_path.stat().st_size > 100, out_path)
            board = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
            delta_path = state / "mealkit_board_last_counts.json"
            check("delta_baseline_saved",
                  delta_path.exists() and oct(delta_path.stat().st_mode & 0o777) == "0o644",
                  delta_path)
            check("delta_first_run_no_line", "직전 대비:" not in board, board[:400])

            check("summary_line_fold",
                  "**전체 16개 · 진짜 할 일 9 (바로 가능 3 · 작업중 1 · 진짜 대기 5) · 참고 5 · 완료 2**" in board,
                  board[:500])
            i1 = board.find("## 1. 바로 붙일 수 있는 것")
            i2 = board.find("## 2. 누가 작업 중인 것")
            i3 = board.find("## 3. 진짜 확인·처리 필요한 것")
            i4 = board.find("## 4. 참고·검토함 (자동 접힘)")
            i5 = board.find("## 5. 이미 반영된 것")
            check("five_sections_in_order", 0 < i1 < i2 < i3 < i4 < i5, (i1, i2, i3, i4, i5))

            def section(start, end):
                return board[start:end] if start >= 0 and end > start else ""
            sec1 = section(i1, i2)
            sec2 = section(i2, i3)
            sec3 = section(i3, i4)
            sec4 = section(i4, i5)
            sec5 = section(i5, len(board))

            check("notice_single_box",
                  "코덱스_함 한 곳" in board and "CODEPACK_C1_" in board
                  and "CODEPACK_GEM_" in board and "REVIEW_ONLY_" in board
                  and "기록 보존용" in board, board[:900])
            check("notice_three_compartments",
                  "단일 택배함 3칸" in board and "반영완료/YYYY-MM-DD" in board
                  and "보관_오류·구판" in board and "아직 안 끝난 할 일만" in board, board[:1100])
            check("kept_excluded_from_count",
                  "OLD_COPY_MISTAKE" not in board and "KEPT_PACK_v1" not in board
                  and "따로 모아 둔 것 2건" in board, board[:700])

            check("ready_alpha_in_sec1", "READY_ALPHA_v1" in sec1, sec1)
            check("ready_beta_tag_C1", "READY_BETA_v1" in sec1 and "C1" in sec1.split("READY_BETA_v1")[1][:20], sec1)
            check("gem_tag", "READY_GAMMA_v1" in sec1 and "제미나이" in sec1.split("READY_GAMMA_v1")[1][:30], sec1)
            check("ready_review_only_folded_content",
                  "READY_REVIEW_v1" not in sec1 and "READY_REVIEW_v1" in sec4, (sec1, sec4))
            check("working_worker_a", "WORK_PACK_v1" in sec2 and "worker_a" in sec2 and "12:00" in sec2, sec2)
            check("real_bad_reason_ko",
                  "BAD_PACK_v1" in sec3 and "자동 검사에서 걸림" in sec3 and "파이썬 문법 오류" in sec3, sec3)
            check("real_txt_req", "TXT_REQ_20260101" in sec3 and "기준 버전(해시)" in sec3, sec3)
            check("real_triage_hold_reason",
                  "TRIAGE_PACK_v1" in sec3 and "먼저 끝내야 하는 일(T-0)" in sec3 and "T-3(보류)" in sec3, sec3)
            check("real_quarantine_reason",
                  "QUAR_PACK_v1" in sec3 and "격리" in sec3 and "반송 3회" in sec3, sec3)
            check("real_norecord_default",
                  "NORECORD_PACK_v1" in sec3 and "아직 검사 기록이 없어요" in sec3, sec3)
            check("ref_folded_details",
                  "<details>" in sec4 and "</details>" in sec4 and "<summary>" in sec4
                  and "참고·검토용 5개" in sec4, sec4[:500])
            check("ref_by_name_review_only",
                  "CHECK_PACK_v1" in sec4 and "검토용(REVIEW_ONLY)" in sec4 and "CHECK_PACK_v1" not in sec3, sec4)
            check("ref_by_content_txt",
                  "GEM_GUIDE_v1" in sec4 and "GEM_GUIDE_v1" not in sec3, sec4)
            check("ref_by_content_zip",
                  "CONTENT_REF_ZIP_v1" in sec4 and "CONTENT_REF_ZIP_v1" not in sec3, sec4)
            check("ref_cancelled_item",
                  "CANCEL_PACK_v1" in sec4 and "요청이 취소됨" in sec4 and "T-5(취소)" in sec4, sec4)
            check("done_archived", "ARCHIVED_PACK_v1" in sec5 and "반영완료 보관함" in sec5, sec5)
            check("done_completed_ticket",
                  "DONE_TICKET_PACK_v1" in sec5 and "worker_b" in sec5 and "T-2" in sec5, sec5)
            check("non_pack_excluded", "NOTES_README" not in board, "")
            check("ledger_unchanged", ledger_path.read_bytes() == led_before, "")
            leftovers = list(state.glob("MEALKIT_BOARD.md.*.tmp"))
            check("no_leftover_tmp", not leftovers, leftovers)

            # 2) 롤백 MEALKIT_BOARD_V1=0 → 글 안 씀
            before = out_path.read_text(encoding="utf-8")
            os.environ[FLAG_ENV] = "0"
            rc2 = run_once(offline=True, quiet=True)
            after = out_path.read_text(encoding="utf-8")
            check("rollback_flag_no_write", rc2 == 0 and before == after, rc2)
            os.environ.pop(FLAG_ENV, None)

            # 3) 두 번 돌려도 깨끗 (원자 쓰기 재실행) + 접힘 증감줄
            rc3 = run_once(offline=True, quiet=True)
            check("rerun_ok", rc3 == 0 and out_path.exists(), rc3)
            leftovers2 = list(state.glob("MEALKIT_BOARD.md.*.tmp"))
            check("no_leftover_tmp_rerun", not leftovers2, leftovers2)
            board3 = out_path.read_text(encoding="utf-8")
            check("delta_line_second_run_fold",
                  "직전 대비: 바로 가능 +0 · 작업중 +0 · 진짜 대기 +0 · 참고 +0 · 완료 +0" in board3,
                  board3[:600])

            # 3b) MEALKIT_DELTA_V1=0 → 증감줄 없이
            os.environ["MEALKIT_DELTA_V1"] = "0"
            rc4 = run_once(offline=True, quiet=True)
            board4 = out_path.read_text(encoding="utf-8")
            check("delta_rollback_env_no_line",
                  rc4 == 0 and "직전 대비:" not in board4 and "**전체 16개" in board4, board4[:500])
            os.environ.pop("MEALKIT_DELTA_V1", None)

            # 3c) 롤백 MEALKIT_FOLD_REF_V1=0 → 예전 3번 한 칸 형식
            os.environ[FOLD_FLAG_ENV] = "0"
            rc5 = run_once(offline=True, quiet=True)
            board5 = out_path.read_text(encoding="utf-8")
            check("fold_rollback_flag",
                  rc5 == 0
                  and "**전체 16개 · 바로 가능 4 · 작업중 1 · 검토·대기 9 · 이미 반영 2**" in board5
                  and "## 3. 검토·대기 중인 것 (9개)" in board5
                  and "## 4. 이미 반영된 것 (최근 15건 · 전체 2개)" in board5
                  and "<details>" not in board5
                  and "CHECK_PACK_v1" in board5, board5[:600])
            os.environ.pop(FOLD_FLAG_ENV, None)

            # 4) 표기·내용 헬퍼
            check("short_label",
                  short_label("CODEPACK_20261228_WORKCORE_MAX_v1.zip") == "WORKCORE_MAX_v1"
                  and short_label("REVIEW_ONLY_20261228_CODEPACK_DEMAND_PREWORK_CONTRACT_F.zip")
                  == "DEMAND_PREWORK_CONTRACT_F"
                  and short_label("KODEX3_20261228_10_STRUCTURAL_CODEPACK_V1.zip")
                  == "10_STRUCTURAL_CODEPACK_V1", "")
            check("origin_tags",
                  origin_tag("REVIEW_ONLY_X.zip") == "검토용"
                  and origin_tag("CODEPACK_GEM_X.zip") == "제미나이"
                  and origin_tag("CODEPACK_C1_X.zip") == "C1"
                  and origin_tag("KODEX3_X.zip") == "코덱스", "")
            check("name_helpers",
                  name_is_reference("ASK_CODEX_X.txt") and name_is_reference("REQ_NAS_X.txt")
                  and name_is_reference("GUIDE_DELIVERY_X.txt")
                  and name_is_reference("CODEPACK_GUIDE_DELIVERY_X.txt")
                  and name_is_reference("CODEPACK_GEM_MODULARIZE_SCAN_V1_20261228.txt")
                  and not name_is_reference("CODEPACK_0TOKEN_TREASURE_TOP3_20261228.txt"), "")
            check("content_helpers",
                  content_is_reference("CODEPACK_20260101_GEM_GUIDE_v1.txt", [str(nas)]) is True
                  and content_is_reference("CODEPACK_20260101_CODE_PACK_v1.txt", [str(nas)]) is False
                  and content_is_reference("CODEPACK_20260101_READY_REVIEW_v1.zip", [str(nas)]) is True
                  and content_is_reference("MISSING_PACK_v1.zip", [str(nas)]) is False, "")

            # 5) 발주↔납품 자동 짝짓기 (ORDER_DELIVERY_MATCH_V1 · 261228)
            om = tdp / "order_mirror"
            (om / "반영완료" / "2026-12-28").mkdir(parents=True)
            (om / "ORDER_MODULARIZE_TOP10_20261228.txt").write_text(
                "REQ_ID: ORDER_MODULARIZE_TOP10_20261228\nBASE_SHA: LIVE_MEASURED\nKIND: ORDER\n\n# 발주\n",
                encoding="utf-8")
            (om / "ORDER_MODULARIZE_ADDON3_20261228.txt").write_text(
                "REQ_ID: ORDER_MODULARIZE_ADDON3_20261228\nKIND: ORDER\n\n# 발주\n", encoding="utf-8")
            (om / "ORDER_WISH10_20261228.txt").write_text(
                "REQ_ID: ORDER_WISH10_20261228\nKIND: ORDER\n\n# 발주\n", encoding="utf-8")
            (om / "ORDER_GEMINI_UNAPPLIED30_20261228.txt").write_text(
                "REQ_ID: ORDER_GEMINI_UNAPPLIED30_20261228\nKIND: ORDER\n\n# 발주\n", encoding="utf-8")
            (om / "ORDER_MAP5_UPDATE_20_MEALKIT_20261228.txt").write_text(
                "KIND: GUIDE\nTARGET: 코덱스_함\n\n# 5지도 업데이트 방안\n", encoding="utf-8")
            (om / "ORDER_STEMONLY_20261228.txt").write_text(
                "KIND: ORDER\n\n# REQ_ID 없는 발주\n", encoding="utf-8")
            (om / "ORDER_MAP5_20261228.txt").write_text(
                "KIND: ORDER\n\n# 짧은 토큰 발주\n", encoding="utf-8")
            (om / "CODEPACK_GEM_MODULARIZE_TOP10_20261228.txt").write_text(
                "REQ_ID: ORDER_MODULARIZE_TOP10_20261228\nKIND: CODEPACK\n", encoding="utf-8")
            (om / "CODEPACK_GEM_MODULARIZE_ADDON3_20261228.txt").write_text(
                "REQ_ID: CODEPACK_GEM_MODULARIZE_ADDON3_20261228\nKIND: CODEPACK\n", encoding="utf-8")
            (om / "ADVISORY_GEM_2046_WISH10_AND_LIVE_20261228.txt").write_text(
                "REQ_ID: GEM-ADVISORY-2046-20261228\nKIND: GUIDE\n\n# ORDER_WISH10 대조\n", encoding="utf-8")
            (om / "CODEPACK_GEM_MODULARIZE_SCAN_V1_20261228.txt").write_text(
                "REQ_ID: CODEPACK_GEM_MODULARIZE_SCAN_V1_20261228\nKIND: CODEPACK\n", encoding="utf-8")
            with zipfile.ZipFile(om / "반영완료" / "2026-12-28" / "CODEPACK_REQ_20261228.zip", "w") as z:
                z.writestr("README.md", "REQ_ID: ORDER_STEMONLY_20261228\nKIND: CODEPACK\n")
            with zipfile.ZipFile(om / "반영완료" / "2026-12-28" / "MAP5_OBSERVE_V2.1.zip", "w") as z:
                z.writestr("README.md", "# 지도 관찰 도구\n", )

            os.environ["MEALKIT_ORDER_DIR"] = str(om)
            os.environ.pop(ORDER_MATCH_FLAG_ENV, None)
            ores = scan_order_delivery()
            o_by = {r["label"]: r for r in ores["orders"]}
            check("order_match_counts",
                  ores["n_orders"] == 6 and ores["arrived"] == 4 and ores["waiting"] == 2,
                  (ores.get("n_orders"), ores.get("arrived"), ores.get("waiting"), list(o_by)))
            o_top = o_by.get("ORDER_MODULARIZE_TOP10") or {}
            check("order_match_req_id",
                  o_top.get("delivered") is True
                  and [(h["name"], h["why"]) for h in o_top.get("deliveries") or []]
                  == [("CODEPACK_GEM_MODULARIZE_TOP10_20261228.txt", "req_id")], o_top)
            o_add = o_by.get("ORDER_MODULARIZE_ADDON3") or {}
            check("order_match_name_tokens",
                  o_add.get("delivered") is True
                  and [(h["name"], h["why"]) for h in o_add.get("deliveries") or []]
                  == [("CODEPACK_GEM_MODULARIZE_ADDON3_20261228.txt", "name_tokens")], o_add)
            o_wish = o_by.get("ORDER_WISH10") or {}
            check("order_match_single_token",
                  o_wish.get("delivered") is True
                  and [(h["name"], h["why"]) for h in o_wish.get("deliveries") or []]
                  == [("ADVISORY_GEM_2046_WISH10_AND_LIVE_20261228.txt", "name_token")], o_wish)
            o_wait = o_by.get("ORDER_GEMINI_UNAPPLIED30") or {}
            check("order_match_waiting_guide_skip",
                  o_wait.get("delivered") is False and o_wait.get("deliveries") == []
                  and "ORDER_MAP5_UPDATE_20_MEALKIT" not in o_by
                  and (o_by.get("ORDER_MAP5") or {}).get("delivered") is False, list(o_by))
            o_stem = o_by.get("ORDER_STEMONLY") or {}
            check("order_match_archive_stem_fallback",
                  o_stem.get("delivered") is True
                  and [(h["name"], h["archived"], h["why"]) for h in o_stem.get("deliveries") or []]
                  == [("CODEPACK_REQ_20261228.zip", True, "req_id")], o_stem)
            check("order_match_no_false_positive",
                  all(h["name"] != "CODEPACK_GEM_MODULARIZE_SCAN_V1_20261228.txt"
                      for r in ores["orders"] for h in r["deliveries"]), ores["orders"])

            rc6 = run_once(offline=True, quiet=True)
            board6 = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
            osum = "**📨 발주 현황: 발주 6건 · 도착 4 · 대기 2**"
            oi = board6.find(osum)
            i1b = board6.find("## 1. 바로 붙일 수 있는 것")
            check("order_section_in_board",
                  rc6 == 0 and oi >= 0 and 0 < oi < i1b
                  and "✅ **ORDER_MODULARIZE_TOP10** ← CODEPACK_GEM_MODULARIZE_TOP10_20261228.txt" in board6
                  and "✅ **ORDER_MODULARIZE_ADDON3** ← CODEPACK_GEM_MODULARIZE_ADDON3_20261228.txt" in board6
                  and "✅ **ORDER_WISH10** ← ADVISORY_GEM_2046_WISH10_AND_LIVE_20261228.txt" in board6
                  and "✅ **ORDER_STEMONLY** ← CODEPACK_REQ_20261228.zip (반영완료)" in board6
                  and "⏳ **ORDER_GEMINI_UNAPPLIED30** — 납품 기다리는 중" in board6
                  and "ORDER_MAP5_UPDATE_20_MEALKIT" not in board6, board6[:1200])

            os.environ[ORDER_MATCH_FLAG_ENV] = "0"
            rc7 = run_once(offline=True, quiet=True)
            board7 = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
            check("order_match_rollback_flag",
                  rc7 == 0 and "발주 현황" not in board7 and "주문" not in board7
                  and "ORDER_MODULARIZE_TOP10" not in board7
                  and "## 1. 바로 붙일 수 있는 것" in board7, board7[:900])
            os.environ.pop(ORDER_MATCH_FLAG_ENV, None)
            os.environ.pop("MEALKIT_ORDER_DIR", None)

        print("\nSELFTEST_SUMMARY: pass=%d fail=%d rc=%d" % (passed, failed, 0 if failed == 0 else 1))
        return 0 if failed == 0 else 1
    finally:
        os.environ.clear()
        os.environ.update(old_env)

def main(argv=None):
    ap = argparse.ArgumentParser(description="밀키트(코드팩) 현황판 1장 자동 갱신 (0토큰)")
    ap.add_argument("--selftest", action="store_true", help="합성 자료로 자체 시험")
    ap.add_argument("--offline", action="store_true", help="드라이브 조회 없이 저장본 사용")
    ap.add_argument("--quiet", action="store_true", help="한 줄 요약도 찍지 않음")
    args = ap.parse_args(argv)
    if args.selftest:
        return run_selftest()
    return run_once(offline=args.offline, quiet=args.quiet)


if __name__ == "__main__":
    sys.exit(main())
