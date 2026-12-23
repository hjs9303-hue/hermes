#!/usr/bin/env python3
# 261223-STUDY-4TB-NCS-INDEX: 4TB 공부·부교공 면접·합격선 PDF 0토큰 목차 인덱스 빌더
# 원본은 읽기 전용(delete=0). 목차 제목·쪽번호만 담는다(본문 복제 아님).
# 산출: dashboard/data/study_nas_toc_index.json + static/study_modules/data 사본
import json, os, re, sys, time, pathlib

OUT = pathlib.Path(os.path.expanduser("~/.hermes/services/runtime/dashboard/data/study_nas_toc_index.json"))
COPY = pathlib.Path(os.path.expanduser("~/.hermes/services/runtime/dashboard/static/study_modules/data/study_nas_toc_index.json"))

DOCS = [
    # (path, key, title, category)
    ("/mnt/nas_4tb/공부/빠꼼이ncs/18의사소통능력_심화_교재.pdf", "ppcom_simhwa", "빠꼼이 NCS 의사소통능력 심화 모의고사", "ncs"),
    ("/mnt/nas_4tb/공부/빠꼼이ncs/2018_빠꼼이_인적성_NCS_수리능력-응용수리_Unit_1_4.pdf", "ppcom_suri_u1_4", "빠꼼이 NCS 수리능력 응용수리 Unit 1~4", "ncs"),
    ("/mnt/nas_4tb/공부/빠꼼이ncs/가라계산법_정리_.pdf", "ppcom_gara", "빠꼼이 가라계산법 정리", "ncs"),
    ("/mnt/nas_4tb/공부/맥 응용수리 완전정복.pdf", "maek_suri_346", "맥NCS 응용수리 완전정복 (응용수리 346제)", "ncs"),
    ("/mnt/nas_4tb/지우/부산교통공사 면접자료/2018년 부산교통공사 정기종합감사 결과.pdf", "busan_audit_2018", "2018년 부산교통공사 정기종합감사 결과", "면접"),
    ("/mnt/nas_4tb/지우/부산교통공사 면접자료/2018년 부산교통공사 혁신 추진계획.pdf", "busan_innov_2018", "2018년 부산교통공사 혁신 추진계획", "면접"),
    ("/mnt/nas_4tb/지우/부산교통공사 면접자료/운전직_직무 설명서.pdf", "busan_jobdesc", "운전직 직무 설명서 (부산교통공사)", "면접"),
    ("/mnt/nas_10tb/hermes/컴퓨터자료 올림/(부산교통공사) 2025년 상반기 신입사원(일반직, 공무직) 공개채용 필기시험 합격선 안내.pdf", "busan_cutoff_2025_1", "부산교통공사 2025년 상반기 신입사원 공개채용 필기시험 합격선 안내", "합격선"),
    ("/mnt/nas_10tb/hermes/컴퓨터자료 올림/2025년 하반기 신입사원 공개채용 필기시험 합격선 안내.pdf", "busan_cutoff_2025_2", "부산교통공사 2025년 하반기 신입사원 공개채용 필기시험 합격선 안내", "합격선"),
]

LEADER = re.compile(r"[\.·…]{3,}")


def _clean(s):
    return re.sub(r"\s+", " ", s.replace("\u200b", " ")).strip()


def toc_ppcom_com(d):
    """문제 번호별 시작 쪽."""
    entries, seen = [], set()
    for i in range(d.page_count):
        for ln in d[i].get_text().split("\n"):
            s = _clean(ln)
            m = re.match(r"^(\d{1,2})\.\s*\S", s)
            if not m:
                continue
            n = int(m.group(1))
            if 1 <= n <= 60 and n not in seen and len(s) < 80:
                seen.add(n)
                entries.append({"t": "문제 %d" % n, "page": i + 1})
    return entries, "쪽 머리글 '의사소통능력심화 · 모의고사 · 비문학' + 문항 번호 기준(북마크 0건)."


def toc_ppcom_suri(d):
    """Unit 머리글 + 단원 내 소제목."""
    units, order = {}, []
    for i in range(d.page_count):
        txt = d[i].get_text()
        for ln in txt.split("\n"):
            s = _clean(ln)
            m = re.match(r"^Unit\s*(\d+)\.\s*(.+?)\s*(\d{2,3})$", s)
            if m and m.group(1) not in units:
                units[m.group(1)] = {"t": "Unit %s. %s" % (m.group(1), _clean(m.group(2))), "page": i + 1}
                order.append(m.group(1))
    entries = []
    for u in order:
        entries.append(units[u])
    first_unit_page = min([units[u]["page"] for u in order]) if order else 1
    # 소제목(Unit 1 첫 쪽 이후의 'N. 제목' 짧은 줄)
    for i in range(first_unit_page - 1, d.page_count):
        for ln in d[i].get_text().split("\n"):
            s = _clean(ln)
            if re.match(r"^\d{1,2}\.\s*[가-힣A-Za-z]", s) and 6 <= len(s) <= 44 and "?" not in s and "예제" not in s and "다음" not in s:
                entries.append({"t": "  " + s, "page": i + 1})
    entries.sort(key=lambda x: x["page"])
    return entries, "쪽 머리글 'Unit N. 단원명 쪽번호' 기준(북마크 0건). 소제목은 Unit 1 첫 쪽 이후의 'N. 제목' 짧은 줄."


def toc_gara(d):
    return [{"t": "가라계산법 정리 (표·숫자 위주)", "page": 1}], "머리글·북마크 없음. 3쪽 전체가 계산 표라 쪽 표시만 둠."


def toc_maek(d):
    entries = []
    for i in range(min(4, d.page_count)):
        for ln in d[i].get_text().split("\n"):
            s = _clean(ln)
            if LEADER.search(s):
                left = LEADER.split(s)[0]
                m = re.search(r"(\d{1,3})\s*$", s)
                pg = int(m.group(1)) if m else (i + 1)
                t = _clean(left)
                if t:
                    entries.append({"t": t, "page": pg})
    return entries, "2쪽 점선 목차(항목명 ··· 쪽번호)에서 뽑음. 쪽번호는 책 표시 쪽."


def toc_busan_audit(d):
    """2~3쪽 연번·제목·페이지 목록."""
    lines = []
    for i in range(0, min(5, d.page_count)):
        lines += [_clean(x) for x in d[i].get_text().split("\n") if _clean(x)]
    entries = []
    k = 0
    while k < len(lines) - 2:
        a = lines[k]
        if re.fullmatch(r"\d{1,2}", a) and 1 <= int(a) <= 60:
            # 제목은 다음 페이지번호(1~120) 토큰 앞까지 이어 붙인다
            title, pg, j = "", None, k + 1
            while j < len(lines) and j < k + 6:
                b = lines[j]
                if re.fullmatch(r"\d{1,3}", b) and title:
                    pg = int(b)
                    break
                title = (title + " " + b).strip()
                j += 1
            if pg and title and not title.startswith("연번"):
                entries.append({"t": "%s. %s" % (a, title), "page": pg})
                k = j + 1
                continue
        k += 1
    return entries, "2~3쪽 연번·제목·쪽번호 목록에서 뽑음."


def toc_busan_innov(d):
    entries = []
    for i in range(min(4, d.page_count)):
        ls = [_clean(x) for x in d[i].get_text().split("\n") if _clean(x)]
        for j, s in enumerate(ls):
            if LEADER.search(s):
                t = _clean(LEADER.split(s)[0])
                pg = None
                m = re.search(r"(\d{1,3})\s*$", s)
                if m:
                    pg = int(m.group(1))
                else:
                    for k in range(j + 1, min(j + 3, len(ls))):
                        if re.fullmatch(r"\d{1,3}", ls[k]):
                            pg = int(ls[k])
                            break
                if t and pg:
                    entries.append({"t": t, "page": pg})
    return entries, "2쪽 '목 차' 점선 목록에서 뽑음(Ⅰ~Ⅴ 대항목 + 세부과제)."


def toc_busan_jobdesc(d):
    return [{"t": "운전직 직무 설명서 (1쪽)", "page": 1}], "1쪽 문서라 머리글만 표시."


def toc_cutoff(d):
    t = d[0].get_text()
    entries = [{"t": "합격선 안내 (1쪽)", "page": 1}]
    note = ""
    if "운전직" in t:
        m = re.search(r"운전직\s*\n?([\d,\s]+)", t)
        note = "운전직 행 있음"
    else:
        note = "이 공고에는 운전직 행이 없음"
    return entries, note


BUILDERS = {
    "ppcom_simhwa": toc_ppcom_com,
    "ppcom_suri_u1_4": toc_ppcom_suri,
    "ppcom_gara": toc_gara,
    "maek_suri_346": toc_maek,
    "busan_audit_2018": toc_busan_audit,
    "busan_innov_2018": toc_busan_innov,
    "busan_jobdesc": toc_busan_jobdesc,
    "busan_cutoff_2025_1": toc_cutoff,
    "busan_cutoff_2025_2": toc_cutoff,
}


def main():
    import fitz
    docs = []
    for path, key, title, cat in DOCS:
        if not os.path.isfile(path):
            docs.append({"key": key, "title": title, "category": cat, "path": path, "missing": True})
            continue
        d = fitz.open(path)
        try:
            fn = BUILDERS[key]
            entries, note = fn(d)
            docs.append({
                "key": key, "title": title, "category": cat,
                "path": path, "file": os.path.basename(path),
                "pages": d.page_count, "toc": entries, "toc_count": len(entries),
                "note": note,
            })
        finally:
            d.close()
    out = {
        "schema": "study_nas_toc_index_v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "ticket": "261223-STUDY-4TB-NCS-INDEX",
        "note": "NAS 4TB 공부(빠꼼이NCS·맥 응용수리)·부산교통공사 면접자료·합격선 PDF 목차 색인. 원본 무수정(delete=0). 제목·쪽번호만 담음.",
        "sources": {
            "nas_4tb_공부": "/mnt/nas_4tb/공부",
            "nas_4tb_면접": "/mnt/nas_4tb/지우/부산교통공사 면접자료",
            "합격선": "/mnt/nas_10tb/hermes/컴퓨터자료 올림",
        },
        "docs": docs,
        "counts": {"docs": len(docs), "toc_entries": sum(x.get("toc_count", 0) for x in docs)},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT)
    COPY.parent.mkdir(parents=True, exist_ok=True)
    COPY.write_text(OUT.read_text(encoding="utf-8"), encoding="utf-8")
    print("WROTE", OUT, OUT.stat().st_size, "docs", out["counts"]["docs"], "entries", out["counts"]["toc_entries"])
    for x in docs:
        print(" -", x["key"], x.get("pages"), x.get("toc_count"), x.get("note", ""))


if __name__ == "__main__":
    main()
