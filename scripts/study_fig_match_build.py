#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-STUDY-FIG1: no_figure 문항 → study_diagram_wave_index 도식 매칭(diagram_id).

- study_figure_match.json (items: {qid: {diagram_id, matched_by}}) 생성
- HTTP 200 확인된 도식만 연결
- overlay(study_jinri_overlay.json)에 diagram_id + active=true 반영
STUDY_FIG_MATCH_V1=0 이면 아무것도 쓰지 않는다.
"""
import json, os, pathlib, re, sys, tempfile, time, urllib.parse, urllib.request

HOME = pathlib.Path.home()
DASH = HOME / ".hermes/services/runtime/dashboard"
DATA = DASH / "data"
OVERLAY = DATA / "study_jinri_overlay.json"
WAVE = DATA / "study_diagram_wave_index.json"
MATCH = DATA / "study_figure_match.json"
DIAG_DIR = DASH / "study-app" / "diagrams"

RULES = [
    ("beam_sfd_bmd", ["외팔보","단순보","양단고정보","양단 고정보","단순지지보","연속보","보의 처짐","보에","처짐량","굽힘모멘트","휨모멘트","전단력"], "study_diag_10_02.svg"),
    ("stress_strain", ["응력-변형률","응력 – 변형률","응력- 변형률","응력변형률","후크","탄성계수"], "기계_03_응력변형률선도핵심.jpg"),
    ("mohr", ["모어","주응력","평면응력"], "study_diag_10_03.svg"),
    ("heat_transfer", ["열전달","열저항","열전도","열플럭스","열흐름"], "기계_04_열전달3종.jpg"),
    ("cycle", ["카르노","랭킨","브레이턴","오토 사이클","디젤","P-V","V-T","이상기체","열기관","단열","등온"], "study_diag_10_06.svg"),
    ("bernoulli", ["베르누이","관로","연속방정식","피토","오리피스","벤투리"], "기계_05_연속방정식베르누이.jpg"),
    ("reynolds", ["레이놀즈","층류","난류"], "study_diag_10_05.svg"),
    ("gear", ["기어"], "기계_06_기어모듈기초.jpg"),
    ("spring", ["스프링"], "기계_06_스프링용접기초.jpg"),
    ("belt", ["벨트","마찰차","체인"], "기계_06_벨트vs체인.jpg"),
    ("bearing", ["베어링"], "기계_06_베어링수명기초.jpg"),
    ("cutting", ["절삭","선반","테이퍼","밀링"], "기계_02_절삭선반밀링.jpg"),
    ("hydraulic", ["유압","밸브","도면기호","공압"], "study_diag_11_09.svg"),
    ("thermal_stress", ["열응력","열팽창"], "기계_03_열응력개념.jpg"),
    ("weld_rivet", ["용접","리벳"], "기계_03_응력3종인장전단지압.jpg"),
    ("buoyancy", ["부력","아르키메데스"], "기계_05_부력아르키메데스.jpg"),
    ("viscosity", ["점성","동점성"], "기계_05_점성기초.jpg"),
    ("density", ["정지유체","U자관","깊이","압력변화","비중"], "기계_05_밀도비중량비중.jpg"),
    ("torsion", ["비틀림","토크","축의"], "기계_06_키코터핀.jpg"),
    ("brake", ["브레이크"], "기계_함정4_기계요소.svg"),
]


def norm(s):
    return re.sub(r"\s+", "", str(s or ""))


def http_ok(diagram_id):
    url = "http://127.0.0.1:8082/api/study/diagrams/" + urllib.parse.quote(diagram_id)
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read()
            return r.status == 200 and len(body) > 500
    except Exception:
        return False


def main():
    if os.environ.get("STUDY_FIG_MATCH_V1", "1") == "0":
        print(json.dumps({"skipped": True, "reason": "STUDY_FIG_MATCH_V1=0"}))
        return 0
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
    wave = json.loads(WAVE.read_text(encoding="utf-8")).get("items", [])
    files = {x.get("file") for x in wave}
    nf = {k: v for k, v in overlay.items() if v.get("excluded_reason") == "no_figure"}

    items, un = {}, []
    ok_cache = {}
    for qid, v in nf.items():
        q = norm(v.get("q_display", ""))
        hit, why = None, ""
        for name, keys, f in RULES:
            if any(norm(k) in q for k in keys):
                hit, why = f, name
                break
        if not hit or hit not in files or not (DIAG_DIR / hit).is_file():
            un.append(qid); continue
        if hit not in ok_cache:
            ok_cache[hit] = http_ok(hit)
        if not ok_cache[hit]:
            un.append(qid); continue
        items[qid] = {"diagram_id": hit, "matched_by": why, "matched_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}

    ts = time.strftime("%Y%m%d_%H%M%S")
    if MATCH.is_file():
        (DATA / ("study_figure_match.json.bak_kr2_fig1_" + ts)).write_bytes(MATCH.read_bytes())
    payload = {"version": 1, "ticket": "261221-STUDY-FIG1", "updated": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
               "http_checked": True, "items": items}
    fd, tmp = tempfile.mkstemp(prefix=".study_figure_match.", dir=str(DATA))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, MATCH)

    # overlay 반영 (백업 → 원자적 교체)
    (DATA / ("study_jinri_overlay.json.bak_kr2_fig1_" + ts)).write_bytes(OVERLAY.read_bytes())
    n_applied = 0
    for qid, m in items.items():
        o = overlay.get(qid)
        if isinstance(o, dict) and o.get("excluded_reason") == "no_figure":
            o["diagram_id"] = m["diagram_id"]
            o["active"] = True
            o["status"] = "ACTIVE_CLEAN"
            n_applied += 1
    fd, tmp = tempfile.mkstemp(prefix=".study_jinri_overlay.", dir=str(DATA))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(overlay, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, OVERLAY)
    print(json.dumps({"no_figure": len(nf), "matched": len(items), "applied": n_applied,
                      "unmatched": len(un), "unmatched_ids": un[:10],
                      "active_now": sum(1 for v in overlay.values() if v.get("active")),
                      "with_diagram_id": sum(1 for v in overlay.values() if v.get("diagram_id"))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
