#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261217-9929: 공부앱 실시간 정보 동기화 — 부교공 채용공고·법령개정·취약단원.

- 부산교통공사 채용정보 게시판(conf_no=149) 목록을 읽어 최신 8건을 study_live.json 에 적는다.
- 법령 개정: study_law_3acts.json 의 amendments(시행일 기준) 를 그대로 옮기고,
  선택적으로 법제처 국가법령정보 API(OC 키: ~/.hermes/config/law_oc.key 또는 LAW_OC env)가 있으면
  시행 예정·최근 개정 목록을 덧붙인다. 키가 없으면 조용히 캐시만 쓴다.
- 결과: ~/.hermes/services/runtime/dashboard/data/study_live.json
"""
import datetime
import html as _html
import json
import pathlib
import re
import urllib.parse
import urllib.request

HOME = pathlib.Path.home()
DASH = HOME / ".hermes/services/runtime/dashboard"
OUT = DASH / "data" / "study_live.json"
LAW_JSON = HOME / "hot_cache/nas_mirror/study/study_law_3acts.json"
LAW_FALLBACK = pathlib.Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/study_law_3acts.json")
KEY_FILE = HOME / ".hermes/config/law_oc.key"
BOARD_URL = ("https://www.humetro.busan.kr/homepage/default/board/list.do"
             "?board_no=&category_cd=&conf_no=149&menu_no=1001060803")
BOARD_VIEW = "https://www.humetro.busan.kr/homepage/default/board/view.do?board_no=%s&conf_no=149&menu_no=1001060803"


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")


def fetch_notices():
    try:
        h = fetch(BOARD_URL)
    except Exception as e:
        return {"ok": False, "error": str(e)[:160], "items": []}
    _matches = list(re.finditer(r"view\.do\?[^\"']*board_no=([0-9A-Za-z]+)[^\"']*[^>]*>\s*([^<]{4,120}?)\s*<", h))
    seen, items = set(), []
    for _idx, _m in enumerate(_matches):
        bn, title = _m.group(1), _m.group(2)
        # 261220-1417: 제목의 &amp; 같은 표기를 화면 글자로 푼다
        title = re.sub(r"\s+", " ", _html.unescape(title)).strip()
        if not bn or bn in seen or len(title) < 4:
            continue
        seen.add(bn)
        # 261220-1417: 날짜는 다음 공고 행이 시작되기 전까지에서만 찾는다
        _end = _matches[_idx + 1].start() if _idx + 1 < len(_matches) else len(h)
        seg = h[_m.end():min(_end, _m.end() + 1200)]
        _dm = re.search(r"(20\d{2})[-.](\d{2})[-.](\d{2})", seg)
        _date = ""
        if _dm:
            try:
                _date = datetime.date(int(_dm.group(1)), int(_dm.group(2)), int(_dm.group(3))).isoformat()
            except ValueError:
                _date = ""
        items.append({"id": bn, "title": title, "url": BOARD_VIEW % bn, "date": _date})
        if len(items) >= 10:
            break
    return {"ok": bool(items), "items": items, "source": BOARD_URL, "fetched_at": now_iso()}


def load_law():
    p = LAW_JSON if LAW_JSON.is_file() else LAW_FALLBACK
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)[:120], "items": []}
    if not isinstance(d, dict):
        return {"ok": False, "error": "법령 자료 모양이 올바르지 않습니다", "items": []}
    today = datetime.date.today()
    out = []
    amendments = d.get("amendments")
    for a in amendments if isinstance(amendments, list) else []:
        if not isinstance(a, dict):
            continue
        _s = lambda v: v.strip() if isinstance(v, str) else ""
        # 261220-1286: 법령명·제목이 빈 항목은 기존 자료를 덮을 자격이 없다
        if not (_s(a.get("law_label")) or _s(a.get("title"))):
            continue
        enf = _s(a.get("enforced"))[:10]
        try:
            dd = datetime.date.fromisoformat(enf)
            days = (dd - today).days
        except ValueError:
            days = None
            enf = ""
        out.append({
            "id": _s(a.get("id")), "law": _s(a.get("law_label")), "article": _s(a.get("article")),
            "title": _s(a.get("title")), "kind": _s(a.get("kind")), "enforced": enf,
            "days_to_enforce": days, "status_by_exam": _s(a.get("status_by_exam")),
            "exam_tip": (a.get("exam_tip") if isinstance(a.get("exam_tip"), str) else "")[:240],
            "state": ("날짜 확인 필요" if days is None else
                      ("시행 전" if days > 0 else
                       ("시행" if days >= -60 else "지난 개정"))),
        })
    out.sort(key=lambda x: (x["enforced"] or ""), reverse=True)
    return {"ok": bool(out), "items": out, "source": str(p), "generated_at": (d.get("generated_at") if isinstance(d.get("generated_at"), str) else "")}


def law_api_check():
    """법제처 국가법령정보 API(OC 키가 있을 때만). 없으면 None."""
    key = ""
    try:
        if KEY_FILE.is_file():
            key = KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        pass
    key = key or __import__("os").environ.get("LAW_OC", "").strip()
    if not key:
        return None
    out = []
    for name in ("철도안전법", "도시철도법", "산업안전보건법"):
        try:
            u = ("https://www.law.go.kr/DRF/lawSearch.do?OC=%s&target=law&type=json&query=%s"
                 % (urllib.parse.quote(key), urllib.parse.quote(name)))
            d = json.loads(fetch(u))
            law = ((d.get("LawSearch") or {}).get("law") or [])
            if isinstance(law, dict):
                law = [law]
            if law:
                out.append({"law": name, "name": law[0].get("법령명한글"), "id": law[0].get("법령ID"),
                            "date": law[0].get("공포일자"), "eff": law[0].get("시행일자")})
        except Exception:
            continue
    return out or None


def main():
    notices = fetch_notices()
    law = load_law()
    api = law_api_check()
    if api:
        law["api"] = api
    # 261220-381: 공고·법령을 둘 다 못 읽으면 빈 목록으로 기존 자료를 덮지 않는다
    if not (notices.get("items") or law.get("items") or api):
        print(json.dumps({"ok": False, "why": "채용공고·법령을 둘 다 못 읽어 기존 자료를 지켰어요", "written": str(OUT)}, ensure_ascii=False))
        return 1
    # 261220-915B: 한쪽만 실패하면 기존 자료의 그쪽 목록을 빈 값으로 덮지 않는다
    try:
        _prev = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {}
    except Exception:
        _prev = {}
    if not isinstance(_prev, dict):
        _prev = {}
    # 261220-1016: 한쪽만 실패해도 옛 자료를 지키되 성공으로 숨기지 않는다
    _failed = [s for s, c in (("notices", notices), ("law", law)) if not c.get("items")]
    for _side, _cur in (("notices", notices), ("law", law)):
        _old = _prev.get(_side)
        if not _cur.get("items") and isinstance(_old, dict) and _old.get("items"):
            if _side == "notices":
                notices = _old
            else:
                law = _old
    data = {"ok": not _failed, "failed_sides": _failed, "generated_at": now_iso(),
            "notices": notices, "law": law, "law_api": bool(api)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT)
    try:
        import shutil
        sd = DASH / 'static/study_modules/data'
        sd.mkdir(parents=True, exist_ok=True)
        # 261220-954: 화면 자료도 임시파일에 다 복사한 뒤 교체한다(중단 시 기존 화면 자료 보존)
        _dst = sd / 'study_live.json'
        _tmp = sd / 'study_live.json.tmp'
        shutil.copy2(OUT, _tmp)
        _tmp.replace(_dst)
    except Exception as e:
        # 261220-915B: 화면 복사 실패를 성공으로 숨기지 않는다
        print(json.dumps({"ok": False, "why": "화면 자료 복사 실패", "error": type(e).__name__,
                          "written": str(OUT)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": not _failed, "failed_sides": _failed,
                      "notices": len(notices.get("items", [])),
                      "law_items": len(law.get("items", [])), "law_api": bool(api),
                      "written": str(OUT)}, ensure_ascii=False))
    return 1 if _failed else 0


USAGE = """쓰는 법 (recognised-args-only, 261219-1167)
  python3 study_live_sync.py          채용공고·법령 동기화해 study_live.json 갱신
그 밖의 인자(--help 포함)는 네트워크·쓰기 없이 이 도움말만 출력한다."""

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE); raise SystemExit(0)
    if args:
        print(USAGE); print("잘못된 인자:", " ".join(args), file=sys.stderr); raise SystemExit(2)
    raise SystemExit(main())
