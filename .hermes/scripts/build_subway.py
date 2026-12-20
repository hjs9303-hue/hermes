#!/usr/bin/env python3
"""근무표 앱의 출근시각(st) 전부에 지하철 출발안(여유 3단계)을 계산해 넣는다.
2026-12-15 keyring_2.

- 공식 시간표(tt_*.json)를 읽어 부전 1호선 → 서면 환승 → 2호선 광안역 연결을 계산.
- 결과를 shift_data.json 의 'subway' 키에 넣는다(앱이 읽어 팝업에 보여 준다).
- 오늘 요일/공휴일로 평일·토요일·일공휴일 중 어느 표를 쓸지는 앱이 고른다.

사용: python3 build_subway.py [--apply]
"""
import json, os, sys, datetime

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
DATA = os.path.join(DASH, "shift_data.json")

# 도보·환승 상수 (분)
WALK_HOME_TO_BUJEON = 15   # 집→부전역 도보(여유 기준)
RIDE_BUJEON_SEOMYEON = 1   # 부전→서면
TRANSFER_MIN = 3           # 서면 환승 최소 여유
RIDE_SEOMYEON_GWANGAN = 18 # 서면→광안
BUF_STEPS = (23, 32, 41)   # 여유 단계(분) — 빠듯한 건 빼고 넉넉한 쪽만


def load(name):
    with open(os.path.join(SCRIPTS, name), encoding="utf-8") as f:
        return json.load(f)["days"]


def mins(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def hm(x):
    return "%02d:%02d" % (x // 60 % 24, x % 60)


def build_for_target(target_min, bd, sd):
    """목표 도착(분)에 맞춰 여유 3단계 출발안을 고른다. 각 단계는 그 여유에 가장 가까운 차."""
    opts = []
    for dep in sorted(bd):
        s_arr = dep + RIDE_BUJEON_SEOMYEON
        nxt = [x for x in sd if x >= s_arr + TRANSFER_MIN]
        if not nxt:
            continue
        board = nxt[0]
        g_arr = board + RIDE_SEOMYEON_GWANGAN
        opts.append({"bujeon": hm(dep), "seomyeon": hm(s_arr), "board": hm(board),
                     "gwangan": hm(g_arr), "buf": target_min - g_arr})
    out = []
    for want in BUF_STEPS:
        # buf 가 want 이상이면서 가장 작은(목표에 가까운) 것
        cand = [o for o in opts if o["buf"] >= want]
        if not cand:
            continue
        pick = min(cand, key=lambda o: o["buf"])
        out.append(pick)
    # 중복 제거
    seen, uniq = set(), []
    for o in out:
        k = o["bujeon"]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(o)
    return uniq


def main():
    apply = "--apply" in sys.argv
    B = load("tt_1_120.json")   # 부전 1호선 다대포해수욕장행(서면 방면)
    S = load("tt_2_219.json")   # 서면 2호선 장산행(광안 방면)

    data = json.load(open(DATA, encoding="utf-8"))
    st = data.get("st", {})

    subway = {"meta": {"walk_home_bujeon": WALK_HOME_TO_BUJEON,
                       "bujeon_seomyeon": RIDE_BUJEON_SEOMYEON,
                       "transfer": TRANSFER_MIN,
                       "seomyeon_gwangan": RIDE_SEOMYEON_GWANGAN,
                       "steps": list(BUF_STEPS),
                       "source": "부산교통공사 공식 열차시각표"},
              "by_shift": {}}

    for num, start in st.items():
        try:
            tgt = mins(start)
        except Exception:
            continue
        entry = {}
        for day in ("평일", "토요일", "일/공휴일"):
            bd = [mins(t) for t in B[day].get("다대포해수욕장행", [])]
            sd = [mins(t) for t in S[day].get("장산행", [])]
            entry[day] = build_for_target(tgt, bd, sd)
        subway["by_shift"][num] = {"start": start, "days": entry}

    data["subway"] = subway
    print("근무번호 %d개 계산 완료" % len(subway["by_shift"]))
    # 샘플
    for num in list(subway["by_shift"])[:3]:
        e = subway["by_shift"][num]
        print(" ", num, e["start"], "평일:", [(o["bujeon"], o["gwangan"], o["buf"]) for o in e["days"]["평일"]])

    if apply:
        with open(DATA, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        print("적용 완료:", DATA)
    else:
        print("(미리보기) --apply 로 저장하세요")


if __name__ == "__main__":
    main()
