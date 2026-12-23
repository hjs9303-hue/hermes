#!/usr/bin/env python3
"""zero_study_qa.py — 공부앱 문항·보기·중복 0원 검수기 (261218-63)

읽기 전용이다. 데이터를 고치지 않고 결함만 세어 리포트한다(자동 교정 없음, 제안만).

사용법:
  python3 zero_study_qa.py                 # 기본 문제은행 검수
  python3 zero_study_qa.py <파일.json>...  # 지정 파일 검수
  python3 zero_study_qa.py --json          # 기계용 JSON 리포트
  python3 zero_study_qa.py --limit 20      # 결함 예시 최대 개수(기본 10)
  python3 zero_study_qa.py --with-ncs      # NCS 문항 파일도 함께 검수
  python3 zero_study_qa.py --extra <파일>  # 검수 대상 파일 추가(반복 가능)

종료코드: 0=결함 없음, 1=결함 있음, 2=파일 없음/JSON 문법 오류 등 검수 불가.
기본 대상: ~/.hermes/services/runtime/dashboard/data/study_question_bank.json
  (items[] 안에 id·source_kind·q·choices[]·answer 구조, 2026-12-18 실측)
"""
import argparse
import collections
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

DEFAULT = Path.home() / ".hermes/services/runtime/dashboard/data/study_question_bank.json"
# NCS 문항은 문제은행(기계일반 전용)에 없고 이 파일 areas[].problems에 따로 있다(2026-12-18 실측 376문항).
DEFAULT_NCS = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/study_ncs_modules.json")
Q_FIELDS = ("q", "question", "stem", "text", "title", "문항", "문제")
C_FIELDS = ("choices", "options", "보기", "선택지")
A_FIELDS = ("answer", "정답", "correct")
CIRCLED = {"①": 1, "②": 2, "③": 3, "④": 4, "⑤": 5, "⑥": 6}


def pick(item, fields):
    for f in fields:
        if f in item and item[f] not in (None, ""):
            return item[f]
    return None


def norm(s):
    """중복 판정용 정규화: NFKC, 소문자, 공백·문장부호 제거, 보기번호 기호 제거."""
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    for k, v in CIRCLED.items():
        s = s.replace(k, str(v))
    s = re.sub(r"^\s*\d+\s*[.)]\s*", "", s)
    return re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)


def answer_index(ans):
    """정답 표기(③, 3, '3번')를 1부터의 번호로. 못 읽으면 None."""
    if isinstance(ans, bool):
        return None  # True가 1번 정답으로 읽히는 것 방지(261219-STQA2)
    if isinstance(ans, float):
        return int(ans) if ans >= 1 and ans.is_integer() else None
    if isinstance(ans, int):
        return ans if ans >= 1 else None
    if not isinstance(ans, str):
        return None
    s = ans.strip()
    if not s:
        return None
    # 261220-1439: 동그라미 숫자는 하나만, 숫자 뒤에 붙은 글자는 정답으로 읽지 않는다
    if s in CIRCLED:
        return CIRCLED[s]
    m = re.match(r"^(\d+)(?:번)?$", s)
    if not m or not m.group(1).isascii():
        return None
    v = int(m.group(1))
    return v if v >= 1 else None


def extract_items(data):
    items, _notes = extract_items_with_notes(data)
    return items


def extract_items_with_notes(data):
    """(문항 목록, 메타 경고 목록). NCS 파일은 areas[].problems를 모으고
    applied_math.items는 같은 문항의 부분집합 보기라 중복 집계하지 않는다."""
    notes = []
    if isinstance(data, list):
        return data, notes
    if isinstance(data, dict):
        areas = data.get("areas")
        if isinstance(areas, list) and areas and isinstance(areas[0], dict) and "problems" in areas[0]:
            items = []
            for a in areas:
                # 261220-281: 깨진 영역·메타 하나에 검수 전체가 죽지 않게 건너뜀
                if not isinstance(a, dict):
                    continue
                probs = a.get("problems")
                if not isinstance(probs, list):
                    probs = []
                if a.get("problem_count") not in (None, len(probs)):
                    notes.append(f"영역 {a.get('label')} problem_count={a.get('problem_count')} 실제 {len(probs)}")
                for it in probs:
                    if isinstance(it, dict):
                        it = dict(it)
                        it.setdefault("source_kind", "NCS")
                        it.setdefault("book", a.get("label") or a.get("key") or "NCS")
                    items.append(it)
            _am = data.get("applied_math")
            am = _am.get("items") if isinstance(_am, dict) else []
            if not isinstance(am, list):
                am = []
            overlap = len({str(x.get("id")) for x in am if isinstance(x, dict)}
                          & {str(x.get("id")) for x in items if isinstance(x, dict)})
            if am:
                notes.append(f"applied_math {len(am)}문항 중 {overlap}건이 areas 문항과 id 중복이라 따로 세지 않음")
            totals = data.get("totals")
            if not isinstance(totals, dict):
                totals = {}
            if totals.get("problems") not in (None, len(items)):
                notes.append(f"totals.problems={totals.get('problems')} 실제 {len(items)}")
            if totals.get("applied_math") not in (None, len(am)):
                notes.append(f"totals.applied_math={totals.get('applied_math')} 실제 {len(am)}")
            quality = data.get("quality")
            if not isinstance(quality, dict):
                quality = {}
            actual_q = {
                "with_answer": sum(1 for x in items if isinstance(x, dict) and str(x.get("answer") or "").strip()),
                "with_5_choices": sum(1 for x in items if isinstance(x, dict)
                                      and isinstance(x.get("choices"), (list, tuple))
                                      and len(x["choices"]) == 5),
                "with_explain": sum(1 for x in items if isinstance(x, dict) and str(x.get("explain") or "").strip()),
            }
            for k, actual in actual_q.items():
                if quality.get(k) not in (None, actual):
                    notes.append(f"quality.{k}={quality.get(k)} 실제 {actual}")
            return items, notes
        for key in ("items", "questions", "문항", "data"):
            if isinstance(data.get(key), list):
                # 261220-1031: 적힌 문항수와 실제가 어긋나면 메타 불일치로 남긴다
                if data.get("count") not in (None, len(data[key])):
                    notes.append(f"count={data.get('count')} 실제 {len(data[key])}")
                return data[key], notes
        lists = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if lists:
            return max(lists, key=len), notes
    return [], notes


def check_file(path, limit):
    t0 = time.perf_counter()
    rep = {"file": str(path), "ok": False, "fatal": None, "total": 0,
           "by_source_kind": {}, "choice_counts": {},
           "defects": collections.Counter(), "examples": collections.defaultdict(list)}
    if not path.exists():
        rep["fatal"] = "파일 없음"
        return rep
    rep["bytes"] = path.stat().st_size
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        rep["fatal"] = f"JSON 문법 오류: {e.msg} (줄 {e.lineno}, 칸 {e.colno})"
        rep["defects"]["json_문법오류"] += 1
        return rep
    except (OSError, UnicodeDecodeError) as e:
        rep["fatal"] = f"읽기 실패: {e}"
        return rep

    items, meta_notes = extract_items_with_notes(data)
    rep["meta_warnings"] = meta_notes
    rep["total"] = len(items)
    if not items:
        rep["fatal"] = "문항 목록을 찾지 못함(items/questions 배열 없음)"
        return rep

    def defect(kind, item_id, detail=""):
        rep["defects"][kind] += 1
        if len(rep["examples"][kind]) < limit:
            rep["examples"][kind].append(f"{item_id} {detail}".strip())

    # 261220-1031: 메타 숫자 불일치는 경고로만 넘기지 않고 결함으로 센다
    # (applied_math 중복 안내는 정보성이라 제외)
    for _note in meta_notes:
        if not _note.startswith("applied_math"):
            defect("메타숫자_불일치", "메타", _note)

    rep["repair_plan"] = []

    def plan(kind, it, iid, action):
        rep["repair_plan"].append({
            "kind": kind, "id": iid,
            "source_kind": it.get("source_kind"), "book": it.get("book"),
            "source": it.get("source"), "unit": it.get("unit") or it.get("section"),
            "no": it.get("no"), "answer": it.get("answer"),
            "note": str(it.get("answer_note") or "")[:120], "action": action})

    ids = collections.Counter()
    q_groups = collections.defaultdict(list)       # 정규화 문항 → id 목록
    exact_groups = collections.defaultdict(list)   # 문항+보기까지 동일
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            defect("문항이_객체가_아님", f"#{i}")
            continue
        iid = str(it.get("id") or f"#{i}")
        ids[iid] += 1
        rep["by_source_kind"][str(it.get("source_kind") or "(없음)")] = \
            rep["by_source_kind"].get(str(it.get("source_kind") or "(없음)"), 0) + 1

        q = pick(it, Q_FIELDS)
        # 261220-1401: 본문이 글자가 아니면 str()로 바꿔 통과시키지 않는다
        if q is not None and not isinstance(q, str):
            defect("문항_본문_모양깨짐", iid, type(q).__name__)
            q = ""
        if not str(q or "").strip():
            defect("문항_본문_누락", iid)
            q = ""
        choices = pick(it, C_FIELDS)
        if not isinstance(choices, list):
            choices = []
            defect("보기_누락", iid, "(choices 배열 없음)")
        rep["choice_counts"][str(len(choices))] = rep["choice_counts"].get(str(len(choices)), 0) + 1
        if 0 < len(choices) < 2:
            defect("보기_2개_미만", iid, f"보기 {len(choices)}개")
        elif len(choices) == 0 and C_FIELDS[0] in it:
            defect("보기_0개", iid)
            plan("보기_0개", it, iid,
                 f"원본({it.get('source')})에서 보기 전체 복원. 정답 {it.get('answer')} 기준 보기 5개 그림·표일 수 있으니 글자로 지어내지 말고 원본 사진 대조. 복원 전 퀴즈 후보 제외")
        # AA086 글자 검수: 괄호 짝·연도 누락·보기 내용·내부 코드·보기 끝 페이지 숫자
        qtext = str(q or "")
        bracket_bad = []
        for _a, _b, _name in (("(", ")", "소"), ("[", "]", "대"), ("{", "}", "중")):
            if qtext.count(_a) != qtext.count(_b):
                bracket_bad.append(_name)
        if bracket_bad:
            defect("괄호_짝_누락", iid, "".join(bracket_bad) + "괄호 " + qtext[-60:])
        if re.search(r"(?<!\d)년\s*(상반기|하반기)", qtext):
            defect("연도_누락", iid, qtext[-60:])
        _m = re.search(r"<보기>|\[보기\]", qtext)
        if _m:
            _after = qtext[_m.end():].strip()
            if len(_after) < 10:
                defect("보기_내용_누락", iid, qtext[-80:])
        _visible = " ".join([qtext, str(it.get("unit") or "")] + [str(c or "") for c in choices])
        # 261220-1245: qa-unit만이 아니라 내부 파일명·임시경로가 화면 글에 드러나도 잡는다
        _internal = re.search(r"qa-unit-\d+|\b[\w][\w-]*\.(?:py|json|js|db)\b|/(?:tmp|home)/[^\s]*", _visible)
        if _internal:
            defect("내부코드_노출", iid, _internal.group(0)[:60])
        for _c in choices:
            if re.search(r"[가-힣.)]\s\d{1,3}$", str(_c or "").strip()):
                defect("보기_끝_페이지숫자", iid, str(_c)[-60:])
                break
        # 261220-1401: 보기가 글자가 아니면 결함으로 센다
        for _j, _c in enumerate(choices):
            if not isinstance(_c, str):
                defect("보기_모양깨짐", iid, f"{_j + 1}번 {type(_c).__name__}")
        norm_choices = [norm(c) for c in choices]
        for j, c in enumerate(choices):
            body = re.sub(r"^[①-⑥\d]+[.)]?\s*", "", str(c or "").strip())
            if not body:
                defect("빈_보기", iid, f"{j + 1}번 보기")
        dup_c = [c for c, n in collections.Counter(x for x in norm_choices if x).items() if n > 1]
        if dup_c:
            defect("문항_안_보기_중복", iid, f"{len(dup_c)}종")

        ans = pick(it, A_FIELDS)
        if ans is None or str(ans).strip() == "":
            if str(it.get("answer_note") or "").strip():
                defect("정답_없음_사유있음", iid, str(it["answer_note"])[:60])
                note = str(it["answer_note"])
                if "보기" in note and "없어" in note:
                    act = f"원본({it.get('source')})에서 빠진 보기 복원하면 채점 가능. 복원 전 채점 제외 유지"
                else:
                    act = "원본 해설편이 답 없음으로 표시한 문항. 채점 제외 유지가 맞고, 고칠 것은 없음(사유 기록 확인만)"
                plan("정답_없음_사유있음", it, iid, act)
            else:
                defect("정답_누락", iid)
                plan("정답_누락", it, iid, f"원본({it.get('source')}) 정답표 대조. 답 없는 문항이면 answer_note에 사유 기록")
        else:
            ai = answer_index(ans)
            if ai is None:
                defect("정답_표기_해석불가", iid, repr(ans)[:30])
            elif choices and not (1 <= ai <= len(choices)):
                defect("정답_번호_보기범위_밖", iid, f"정답 {ai}번/보기 {len(choices)}개")

        nq = norm(q)
        if nq:
            q_groups[nq].append(iid)
            exact_groups[(nq, tuple(norm_choices))].append({
                "id": iid, "source_kind": it.get("source_kind"),
                "book": it.get("book"), "source": it.get("source")})

    for iid, n in ids.items():
        if n > 1:
            defect("id_중복", iid, f"{n}회")
    dup_q = {k: v for k, v in q_groups.items() if len(v) > 1}
    dup_exact = {k: v for k, v in exact_groups.items() if len(v) > 1}
    rep["dup_question_groups"] = len(dup_q)
    rep["dup_question_items"] = sum(len(v) for v in dup_q.values())
    rep["dup_exact_groups"] = len(dup_exact)
    rep["dup_exact_items"] = sum(len(v) for v in dup_exact.values())

    def dup_class(v):
        if len({x["source"] for x in v}) == 1:
            return "같은_출처_진짜중복_후보"
        if len({x["book"] for x in v}) == 1:
            # NCS처럼 source가 bank/skillbook 같은 원본 출처 태그면 같은 영역을 두 출처가 중복 수록한 것
            if all(x["source"] and str(x["book"]) not in str(x["source"]) for x in v):
                return "같은_영역_다른_원본출처_중복_후보"
            return "같은_책_다른위치_중복_후보"
        if len({x["source_kind"] for x in v}) == 1:
            return "회차간_재출제_후보"
        return "교차출처_재출제_후보"

    classes = collections.Counter()
    class_examples = collections.defaultdict(list)
    for v in dup_exact.values():
        c = dup_class(v)
        classes[c] += 1
        if len(class_examples[c]) < limit:
            class_examples[c].append(", ".join(f"{x['id']}({x['book']})" for x in v))
    rep["dup_exact_classes"] = dict(classes)
    rep["dup_exact_class_examples"] = dict(class_examples)
    for v in list(dup_exact.values())[:limit]:
        rep["examples"]["문항+보기_완전중복"].append(", ".join(x["id"] for x in v))
    if dup_exact:
        rep["defects"]["문항+보기_완전중복_그룹"] = len(dup_exact)

    rep["defects"] = dict(rep["defects"])
    rep["examples"] = dict(rep["examples"])
    rep["elapsed_sec"] = round(time.perf_counter() - t0, 3)
    # 사유 있는 정답 없음은 알려진 상태라 결함 합계에서 뺀다.
    rep["defect_total"] = sum(n for k, n in rep["defects"].items()
                              if k != "정답_없음_사유있음")
    rep["ok"] = rep["defect_total"] == 0
    return rep


SUGGESTIONS = {
    "보기_0개": "그림·표 보기일 수 있으니 원본 확인 뒤에만 채우세요(글자로 지어내지 않기). 퀴즈 후보에서는 제외돼야 합니다.",
    "보기_누락": "choices 배열 자체가 없는 문항입니다. 원본에서 보기를 옮기거나 퀴즈 후보에서 빼세요.",
    "정답_누락": "원본 정답표 대조가 필요합니다. 답이 없는 문항이면 answer_note에 사유를 적으세요.",
    "정답_번호_보기범위_밖": "보기 잘림(채점 불가) 가능성이 큽니다. 원본과 대조하세요.",
    "문항+보기_완전중복_그룹": "회차 간 재출제일 수 있습니다. 지우기 전에 출처(source)를 대조하세요.",
    "괄호_짝_누락": "출처 꼬리(기출)처럼 여는 괄호가 빠진 경우가 많습니다. 원본 확인 전에는 출처 표기를 정리하고 연도를 지어내지 마세요.",
    "연도_누락": "원본에서 연도를 확인하세요. 확인 안 되면 출처 표기 자체를 정리하세요(연도 지어내기 금지).",
    "보기_내용_누락": "<보기> 내용이 없으면 풀 수 없으니 원본 복원 전 출제 제외하세요.",
    "내부코드_노출": "qa-unit·내부 파일명·임시경로 같은 내부 표기는 단원 이름으로 바꾸거나 숨기세요.",
    "보기_끝_페이지숫자": "보기 뒤에 붙은 페이지 숫자는 원본 대조 뒤 떼어내세요.",
    "json_문법오류": "줄·칸 위치부터 고치세요. 고치기 전 백업이 필요합니다.",
}


def print_text(rep):
    print(f"== {rep['file']}")
    if rep["fatal"]:
        print(f"검수 불가: {rep['fatal']}")
        return
    print(f"문항 {rep['total']}개 · {rep.get('bytes', 0):,}바이트 · {rep['elapsed_sec']}초")
    print("출처별:", ", ".join(f"{k} {v}" for k, v in sorted(rep["by_source_kind"].items())))
    print("보기 개수 분포:", ", ".join(f"{k}개 {v}문항" for k, v in sorted(rep["choice_counts"].items(), key=lambda x: int(x[0]))))
    print(f"중복: 정규화 문항 중복 {rep['dup_question_groups']}그룹/{rep['dup_question_items']}문항, "
          f"문항+보기 완전중복 {rep['dup_exact_groups']}그룹/{rep['dup_exact_items']}문항")
    for c, n in sorted(rep.get("dup_exact_classes", {}).items(), key=lambda x: -x[1]):
        print(f"  완전중복 구분 {c}: {n}그룹")
        for ex in rep.get("dup_exact_class_examples", {}).get(c, [])[:3]:
            print(f"    예) {ex}")
    for w in rep.get("meta_warnings", []):
        print(f"  메타 경고) {w}")
    if not rep["defects"]:
        print("결함 없음 ✅")
        return
    for kind, n in sorted(rep["defects"].items(), key=lambda x: -x[1]):
        print(f"- {kind}: {n}건")
        for ex in rep["examples"].get(kind, rep["examples"].get(kind.replace("_그룹", ""), [])):
            print(f"    예) {ex}")
        if kind in SUGGESTIONS:
            print(f"    제안) {SUGGESTIONS[kind]}")
    print(f"결함 합계(사유있는 정답없음 제외): {rep['defect_total']}건")
    if rep.get("repair_plan"):
        print(f"수정 계획 목록 {len(rep['repair_plan'])}건 (데이터는 고치지 않음, 제안만):")
        for r in rep["repair_plan"][:50]:
            print(f"  [{r['kind']}] {r['id']} · {r['book']} · 원본위치 {r['source']} · 정답 {r['answer'] or '없음'}")
            if r["note"]:
                print(f"      사유: {r['note']}")
            print(f"      할 일: {r['action']}")


def limit_type(value):
    """--limit은 1~100만 허용한다. 밖이면 argparse가 rc2로 멈춘다."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("--limit은 1~100 사이 정수여야 합니다")
    if not 1 <= n <= 100:
        raise argparse.ArgumentTypeError("--limit은 1~100 사이여야 합니다")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description="공부앱 문항·보기·중복 0원 검수기(읽기 전용)")
    ap.add_argument("paths", nargs="*", help="검수할 JSON (기본: 문제은행)")
    ap.add_argument("--json", action="store_true", help="JSON 리포트")
    ap.add_argument("--limit", type=limit_type, default=10, help="결함 예시 최대 개수(1~100, 기본 10)")
    ap.add_argument("--with-ncs", action="store_true", help="NCS 문항 파일(study_ncs_modules.json)도 함께 검수")
    ap.add_argument("--ncs-path", default=str(DEFAULT_NCS), help="NCS 문항 파일 경로")
    ap.add_argument("--extra", action="append", default=[], help="검수 대상 파일 추가(반복 가능)")
    args = ap.parse_args(argv)
    paths = [Path(p).expanduser() for p in args.paths] or [DEFAULT]
    paths += [Path(p).expanduser() for p in args.extra]
    if args.with_ncs:
        paths.append(Path(args.ncs_path).expanduser())
    reps = [check_file(p, args.limit) for p in paths]
    if args.json:
        print(json.dumps(reps, ensure_ascii=False, indent=1, default=str))
    else:
        for rep in reps:
            print_text(rep)
    if any(r["fatal"] for r in reps):
        return 2
    return 0 if all(r["ok"] for r in reps) else 1


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_study_qa', 1, True)
    sys.exit(main())
