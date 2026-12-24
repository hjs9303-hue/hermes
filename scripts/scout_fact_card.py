#!/usr/bin/env python3
"""지원팀 '사실 카드' — 티켓이 지목한 파일·주소·개수를 기계로 확인해 붙인다.

LLM 설계서(hermes_scout.py 의 SUPPORT_LLM_DESIGN_HOOK)는 없는 파일을 지목해
허위 티켓을 만든 전력이 있다(2026-12-14: app_main.js, src/components/...).
이 스크립트는 추측하지 않고, 확인한 것과 못 한 것만 두 칸으로 적는다.

사용:
  python3 scout_fact_card.py --id <티켓 id>          # 화면에만 출력
  python3 scout_fact_card.py --id <티켓 id> --write  # 티켓 본문 끝에 카드 붙임
"""
import argparse
import json
import os
import pathlib
import re
import time
import urllib.request

Q = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
DASH = pathlib.Path.home() / ".hermes/services/runtime/dashboard"
BASE = "http://127.0.0.1:8082"

PATH_RE = re.compile(r"(?:/home/fred9303|~)?[\w./\-]*\.(?:py|js|json|html|md|sh|service|timer|css|scss|ts|tsx|jsx|vue|yml|yaml|txt)\b")
URL_RE = re.compile(r"http://127\.0\.0\.1:8082(/[\w./\-?=&%]*)")
COUNT_RE = re.compile(r"(\d+)\s*(?:건|개|명|회|줄|%|초|분)")


def find_ticket(tid):
    if tid and ("/" in tid or tid.endswith(".md")):
        p = pathlib.Path(tid)
        if p.exists():
            return p
    for sub in ("대기", "진행중", "보류", "완료"):
        for p in (Q / sub).rglob(f"*{tid}*.md"):
            if ".bak" not in p.name:
                return p
    return None


def _is_date_template(cand):
    """YYYY-MM-DD 같은 날짜 자리표시자는 경로 부재가 아니라 실제 날짜 미확정이다."""
    return bool(re.search(r"(?:YYYY|YY)(?:[-_/]?(?:MM|DD)){1,2}|<[^>]*(?:date|날짜)[^>]*>|\{[^}]*(?:date|날짜)[^}]*\}", cand, re.I))


def check_path(raw, store_con=None, store_mod=None, days=7):
    cand = raw.strip("`'\"()[]")
    if _is_date_template(cand):
        return {"target": cand, "exists": False, "unresolved": True, "reason": "날짜 자리표시자"}
    p = pathlib.Path(os.path.expanduser(cand))
    if not p.is_absolute():
        for base in (DASH, pathlib.Path.home() / ".hermes/scripts",
                     pathlib.Path.home() / ".hermes/local_rules/조사지도",
                     pathlib.Path.home() / ".hermes/local_rules"):
            q = base / cand
            if q.exists():
                p = q
                break
    if not p.exists():
        return {"target": cand, "exists": False}
    mt = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))
    # 261215-188 1단계: 파일을 재기 전에 저장소를 먼저 본다. 7일 안 확인 기록이
    # 있고 그 기록의 수정 시각이 지금 파일 수정 시각과 같으면 다시 재지 않고
    # 그 기록을 인용한다. 수정 시각이 달라졌을 때만 새로 잰다.
    if store_con is not None and store_mod is not None:
        try:
            row = store_mod.fresh_record_for_file(store_con, str(p.resolve()), mt, days)
        except Exception:
            row = None
        if row:
            return {
                "target": cand,
                "resolved": str(p.resolve()),
                "exists": True,
                "lines": None,
                "mtime": mt,
                "size": None,
                "cited": True,
                "cited_claim": row["claim"],
                "cited_ts": row["ts"],
                "cited_ticket": row["ticket_id"],
            }
    return {
        "target": cand,
        "resolved": str(p.resolve()),
        "exists": True,
        "lines": sum(1 for _ in p.open("rb")) if p.is_file() else None,
        "mtime": mt,
        "size": p.stat().st_size,
    }


def check_url(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=8) as r:
            return {"target": path, "status": r.status}
    except urllib.error.HTTPError as e:
        return {"target": path, "status": e.code}
    except Exception as exc:
        return {"target": path, "status": "ERR " + str(exc)[:40]}


def build(tid):
    p = find_ticket(tid)
    if not p:
        return {"ok": False, "error": "티켓을 찾지 못했습니다", "id": tid}
    text = p.read_text(encoding="utf-8", errors="ignore")
    head = text.split("## 🧾 지원팀 사실 카드")[0]
    paths, urls = [], []
    def _is_doc_ref(p):
        # 백업 사본과 활성 큐의 티켓은 대상 파일로 세지 않는다.
        # 아카이브·증거 안의 문서는 참고 자료일 수 있으므로 실제 존재 여부를 확인한다.
        normalized = p.replace("\\\\", "/")
        path = pathlib.Path(p)
        if "/backups/" in normalized:
            return True
        parts = path.parts
        try:
            qidx = parts.index("백로그_큐")
        except ValueError:
            qidx = -1
        if qidx >= 0:
            rel = parts[qidx + 1:]
            if rel and rel[0] in {"대기", "진행중", "보류", "완료", "취소", "제안함"}:
                return True
            return False
        return False
    for m in PATH_RE.findall(head):
        if _is_doc_ref(m):
            continue
        if m not in paths:
            paths.append(m)
    for m in URL_RE.findall(head):
        if m not in urls:
            urls.append(m)
    files, seen = [], set()
    # 261215-188 1단계: 저장소를 먼저 연다. 대상 파일마다 저장소를 먼저 조회해,
    # 7일 안 같은 수정 시각 기록이 있으면 파일을 다시 재지 않고 인용만 남긴다.
    _store_con, _store_mod = None, None
    try:
        import sys as _sys
        _sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import research_db as _store_mod
        _store_con = _store_mod.connect()
    except Exception:
        _store_con, _store_mod = None, None
    for x in paths[:10]:
        f = check_path(x, store_con=_store_con, store_mod=_store_mod)
        key = f.get("resolved") or ("missing:" + x)
        if key in seen:
            continue
        seen.add(key)
        files.append(f)
    pages = [check_url(x) for x in urls[:6]]
    numbers = COUNT_RE.findall(head)[:10]
    exists = [f for f in files if f["exists"]]
    missing = [f for f in files if not f["exists"] and not f.get("unresolved")]
    unresolved = [f for f in files if f.get("unresolved")]
    # 저장소를 못 연 경우에만 예전처럼 사후 인용을 모은다(안전망).
    citations = {}
    if _store_con is None:
        try:
            import research_db as _rdb
            _con = _rdb.connect()
            for f in exists:
                row = _rdb.recent_confirmed(_con, f.get("resolved") or f["target"], days=7)
                if row:
                    citations[f["target"]] = row
            _con.close()
        except Exception:
            citations = {}
    if _store_con is not None:
        try:
            _store_con.close()
        except Exception:
            pass
    lines = []
    lines.append("## 🧾 지원팀 사실 카드 (기계 확인 · %s)" % time.strftime("%Y-%m-%d %H:%M"))
    lines.append("> 추측하지 않습니다. 확인한 것과 못 한 것만 적습니다.")
    lines.append("")
    lines.append("### 확인한 것")
    if not paths:
        lines.append("- 파일: 티켓이 특정 파일을 지목하지 않았습니다.")
    elif exists:
        for f in exists:
            if f.get("cited"):
                lines.append("- `%s` 있음 · 수정 시각 %s 그대로 — 저장소 기록을 인용합니다."
                             % (f["target"], f["mtime"]))
                lines.append("  - 최근 기록 인용(7일 안, 다시 조사 안 함): %s · %s · 티켓 %s"
                             % (f["cited_claim"], f["cited_ts"], f["cited_ticket"]))
                continue
            lines.append("- `%s` 있음 · %s줄 · %s에 수정 · %s바이트"
                         % (f["target"], f["lines"], f["mtime"], f["size"]))
            if f["target"] in citations:
                c = citations[f["target"]]
                lines.append("  - 최근 기록 인용(7일 안, 다시 조사 안 함): %s · %s · 티켓 %s"
                             % (c["claim"], c["ts"], c["ticket_id"]))
        for f in unresolved:
            lines.append("- `%s` 날짜 자리표시자 · 실제 날짜가 정해지지 않아 파일 여부는 아직 확인하지 않았습니다." % f["target"])
    elif unresolved:
        for f in unresolved:
            lines.append("- `%s` 날짜 자리표시자 · 실제 날짜가 정해지지 않아 파일 여부는 아직 확인하지 않았습니다." % f["target"])
    else:
        lines.append("- 파일: 지목된 경로가 저장소에 없습니다.")
    if pages:
        for u in pages:
            lines.append("- `%s` → HTTP %s" % (u["target"], u["status"]))
    else:
        lines.append("- 주소: 티켓에 없음")
    lines.append("")
    lines.append("### 못 한 것 / 사람이 봐야 하는 것")
    if not paths:
        lines.append("- 지목된 파일이 없어, 고칠 대상을 사람이 정해야 합니다.")
    elif missing:
        for f in missing:
            lines.append("- `%s` 없음 — 이 경로를 지목한 지시는 근거가 없습니다." % f["target"])
        for f in unresolved:
            lines.append("- `%s`의 실제 날짜를 정해 다시 확인해야 합니다." % f["target"])
    elif unresolved:
        for f in unresolved:
            lines.append("- `%s`의 실제 날짜를 정해 다시 확인해야 합니다." % f["target"])
    else:
        lines.append("- 없음(지목된 파일은 모두 존재)")
    if numbers:
        lines.append("- 본문에 나온 숫자 %d개(%s)는 다시 재지 않았습니다 — 제안자 주장 그대로입니다."
                     % (len(numbers), ", ".join(numbers[:5])))
    lines.append("")
    return {"ok": True, "id": tid, "file": str(p), "card": "\n".join(lines),
            "files": files, "pages": pages,
            "missing": [f["target"] for f in missing],
            "unresolved": [f["target"] for f in unresolved]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True, help="티켓 id 또는 티켓 파일 경로")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    r = build(a.id)
    if not r.get("ok"):
        print(json.dumps(r, ensure_ascii=False))
        return 1
    print(r["card"])
    try:
        import sys as _sys
        _sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import research_db as _rdb
        _n = _rdb.record_from_card(r)
        if _n >= 0:
            print("\n(조사 기록 저장소에 %d건 남겼습니다)" % _n)
    except Exception:
        pass
    if a.write:
        p = pathlib.Path(r["file"])
        t = p.read_text(encoding="utf-8")
        if "지원팀 사실 카드" in t:
            print("\n(이미 사실 카드가 있어 덧붙이지 않았습니다)")
        else:
            p.write_text(t.rstrip() + "\n\n" + r["card"], encoding="utf-8")
            print("\n(티켓에 붙였습니다: %s)" % p.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
