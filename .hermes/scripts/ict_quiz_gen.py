#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ICT 30일 퀴즈 생성기 (261221-ICT-UPG2) — 0토큰 결정적 생성.

4유형 순환
  0 situation      상황 판정형  — 이 장면에서 가장 먼저 볼 판별 조건
  1 definition     빈칸·정의형  — 핵심 원리를 가장 정확히 옮긴 문장
  2 counterexample O·X 반례형   — 대표 함정(하면 안 되는 행동)
  3 rr             손익비 계산형 — 진입·손절·목표에서 R:R 계산

보기 4개는 sha256(day_id + q_idx) 시드로 셔플해 정답 위치(0~3)를 균등 분산한다.
정답 문구가 질문문에 그대로 들어가는 '정답 누출' 0건을 목표로 한다.
같은 입력이면 항상 같은 출력(결정적)이라 재생성·비교가 안전하다.
"""
import hashlib
import random

QTYPES = ("situation", "definition", "counterexample", "rr")
TYPE_LABEL = {
    "situation": "상황 판정형",
    "definition": "빈칸·정의형",
    "counterexample": "O·X 반례형",
    "rr": "손익비(R:R) 계산형",
}
FILLERS = ("검증되지 않은 규칙", "감으로 정한 기준", "사후에 맞춘 설명")


def seed_of(*parts):
    """sha256 기반 결정적 정수 시드."""
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:16], 16)


def _uniq(seq):
    out = []
    for x in seq:
        x = (x or "").strip()
        if x and x not in out:
            out.append(x)
    return out


def shuffle_options(correct, distractors, seed):
    """정답 1 + 오답 3 → (셔플된 보기 4개, 정답 인덱스)."""
    correct = (correct or "").strip()
    opts = [correct] + [d for d in _uniq(distractors) if d != correct][:3]
    for f in FILLERS:
        if len(opts) >= 4:
            break
        if f not in opts:
            opts.append(f)
    opts = opts[:4]
    rnd = random.Random(seed)
    rnd.shuffle(opts)
    return opts, opts.index(correct)


def _first_sentence(text):
    text = (text or "").strip()
    for sep in (". ", "다. ", "요. "):
        if sep in text:
            return text.split(sep)[0] + ("." if sep.startswith(".") else sep.strip())
    return text


def _rr_item(day_no, title, did, qidx):
    """결정적 손익비 계산 문항. 숫자는 시드에서만 나오므로 외부 근거가 필요 없다."""
    rnd = random.Random(seed_of(did, qidx, "rr"))
    entry = 100 + rnd.randrange(0, 50)
    risk = rnd.randrange(2, 7)
    mult = rnd.randrange(15, 41) / 10.0          # 1.5 ~ 4.0
    stop = entry - risk
    target = round(entry + risk * mult, 1)
    rr_val = round((target - entry) / (entry - stop), 2)
    correct = "%.2f" % rr_val
    distractors = []
    for delta in (0.5, -0.5, 1.0, -1.0, 0.25):
        cand = "%.2f" % round(rr_val + delta, 2)
        if cand not in distractors:
            distractors.append(cand)
    return {
        "q": f"Day {day_no} '{title}' 계산: 진입 {entry}, 손절 {stop}, 목표 {target}. 손익비(R:R)는?",
        "correct": correct,
        "distractors": distractors,
        "explain": (f"손익비 = (목표-진입)/(진입-손절) = ({target}-{entry})/({entry}-{stop}) "
                    f"= {correct}. 기준(예: 2) 미만이면 진입하지 않고 '패스'로 기록한다."),
        "type": "rr",
    }


def build_quiz(i, spec, all_specs, day_id=None):
    """하루 치 3문항. 유형은 (i*3+j) % 4 로 4종을 순환한다."""
    axis, title, kws, principle, analogy, checks, traps = spec
    day_no = i + 1
    did = day_id or ("day%02d" % day_no)

    same = [s for j, s in enumerate(all_specs) if j != i and s[0] == axis]
    other = [s for j, s in enumerate(all_specs) if j != i and s[0] != axis]
    pool_checks = _uniq([s[5][k] for s in same for k in range(4)] +
                        [s[5][k] for s in other for k in range(4)])
    pool_traps = _uniq([s[6][k] for s in same for k in range(3)] +
                       [s[6][k] for s in other for k in range(3)])
    pool_principle = _uniq([_first_sentence(s[3]) for s in same] +
                           [_first_sentence(s[3]) for s in other])

    out = []
    for j in range(3):
        qtype = QTYPES[(i * 3 + j) % 4]
        seed = seed_of(did, j, qtype)
        if qtype == "rr":
            item = _rr_item(day_no, title, did, j)
            correct = item["correct"]
            opts, ans = shuffle_options(correct, item["distractors"], seed)
            q = item["q"]
            explain = item["explain"]
        elif qtype == "definition":
            correct = _first_sentence(principle)
            opts, ans = shuffle_options(correct, pool_principle, seed)
            q = f"Day {day_no} '{title}'의 핵심 원리를 가장 정확히 옮긴 문장은?"
            explain = f"정답: {correct} 근거는 이 Day의 원리 문장이며, 나머지는 다른 Day의 원리다."
        elif qtype == "counterexample":
            correct = traps[0]
            opts, ans = shuffle_options(correct, pool_traps, seed)
            q = f"Day {day_no} '{title}'에서 '대표 함정'으로 봐야 하는 행동은?"
            explain = (f"정답: {correct} 함정을 피하는 기준은 진입 기준만큼 중요하다. "
                       f"근거: 이 Day 함정 목록 1번.")
        else:
            correct = checks[0]
            opts, ans = shuffle_options(correct, pool_checks, seed)
            q = f"Day {day_no} '{title}' — 이 장면에서 가장 먼저 확인할 판별 조건은?"
            explain = f"정답: {correct} 체크리스트는 순서대로 확인하고, 하나라도 '아니오'면 패스한다."

        if correct in q:  # 정답 누출 방지: 질문문에 정답 문구가 새면 보기를 바꾼다
            opts, ans = shuffle_options(correct + " (체크리스트 기준)", [o for o in opts if o != correct], seed)
        out.append({"q": q, "options": opts, "answer": ans, "explain": explain, "type": qtype})
    return out


def check_quiz(quiz, day_no=0):
    """문항 형식·누출·중복 검사. 문제 목록을 돌려준다(빈 목록이면 통과)."""
    bad = []
    for k, q in enumerate(quiz):
        opts = q.get("options") or []
        ans = q.get("answer")
        if len(opts) != 4 or len(set(opts)) != 4:
            bad.append(f"Day{day_no} Q{k+1}: 보기 4개 고유 아님")
        if not isinstance(ans, int) or not (0 <= ans < 4):
            bad.append(f"Day{day_no} Q{k+1}: answer 범위 이상")
            continue
        if opts and opts[ans] and str(opts[ans]) in str(q.get("q") or ""):
            bad.append(f"Day{day_no} Q{k+1}: 정답 누출")
    return bad


def answer_distribution(quizzes):
    """정답 위치(0~3) 분포 — 균등 분산 확인용."""
    dist = {0: 0, 1: 0, 2: 0, 3: 0}
    for quiz in quizzes:
        for q in quiz:
            a = q.get("answer")
            if isinstance(a, int) and a in dist:
                dist[a] += 1
    return dist


def self_test():
    """합성 3일치로 4유형 순환·셔플 결정성·누출 0건을 확인한다."""
    specs = [
        ("Liquidity", "스윕 기초", ["유동성"], "스윕은 전저점을 깨고 손절을 걷은 뒤 되돌린다.",
         "낚시와 같다.", ["꼬리가 전저점을 찍었는가", "종가가 돌아왔는가", "다음 봉이 유지되는가", "손절이 바깥인가"],
         ["꼬리만 보고 진입", "진행 중 봉 판단", "스윕 없이 돌파 추격"]),
        ("Liquidity", "스윕 심화", ["유동성", "스윕"], "스윕 뒤 구조 전환을 확인해야 체인이 시작된다.",
         "도미노와 같다.", ["구조 전환을 확인했는가", "몸통 마감인가", "상위 시간대 일치인가", "되돌림 구간인가"],
         ["스윕 직후 추격", "구조 무시", "손절 넓히기"]),
        ("FVG", "FVG 기초", ["FVG"], "FVG는 급등 뒤 남은 빈 구간으로 되돌림에서 메워진다.",
         "빈 좌석과 같다.", ["3캔들 구조인가", "빈 구간이 남았는가", "되돌림이 왔는가", "손익비가 2 이상인가"],
         ["FVG 하나로 진입", "빈 구간 무시", "손익비 생략"]),
        ("FVG", "FVG 심화", ["FVG", "IFVG"], "역 FVG는 메워진 뒤 지지·저항으로 뒤집힌 구간이다.",
         "문턱과 같다.", ["메워졌는가", "뒤집혔는가", "재이탈인가", "시간대가 맞는가"],
         ["메움 무시", "뒤집힘 무시", "시간대 무시"]),
    ]
    fails = []
    all_q = []
    for i in range(len(specs)):
        quiz = build_quiz(i, specs[i], specs, day_id="day%02d" % (i + 1))
        fails += check_quiz(quiz, i + 1)
        all_q.append(quiz)
        again = build_quiz(i, specs[i], specs, day_id="day%02d" % (i + 1))
        if quiz != again:
            fails.append("Day%d: 결정성 깨짐(같은 입력 다른 출력)" % (i + 1))
    types = {q["type"] for quiz in all_q for q in quiz}
    if len(types) < 4:
        fails.append("4유형 순환 실패: %s" % sorted(types))
    dist = answer_distribution(all_q)
    if len([v for v in dist.values() if v]) < 3:
        fails.append("정답 위치 분산 부족: %s" % dist)
    if fails:
        print("[selftest] FAIL")
        for f in fails:
            print("  - " + f)
        return 1
    print("[selftest] PASS — 유형 %d종 · 정답 분포 %s · 누출 0" % (len(types), dist))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(self_test())
