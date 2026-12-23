#!/usr/bin/env python3
"""ICT 30일 공부 플랜 생성기 (261221-ICT-PLAN30) — 0토큰 정적 파싱 전용.
원천: NAS ict_circle 색인(00_) + 대본 72편 [MM:SS]. 구조: textbook_engine_v2.SECTIONS 9섹션 재사용.
출력: NAS 02_ict_circle_30일_플랜_교재.md + ~/.hermes/data/invest_overlay/ict/ict_30day_plan.json + svg/
제약: /invest 전용, study.html 혼입 0, 삭제 0, ICT_DRILL_V1=0 이면 enabled=false 로 즉시 OFF.
"""
import json, os, re, sys, random, html, subprocess, shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# ── 261221-ICT-UPG2: 공용 모듈 연결(없으면 기존 로컬 구현으로 폴백) ──
try:
    import ict_quiz_gen as _qg
except Exception:
    _qg = None
try:
    import ict_day_evidence as _de
except Exception:
    _de = None
try:
    import textbook_assets as _ta
except Exception:
    _ta = None

# 13축 → textbook_assets.svg_diagram 6종 매핑
AXIS_SVG_KIND = {
    "FVG": "fvg", "Order Block": "order_block", "Liquidity": "liquidity_sweep",
    "BOS/MSS": "bos_choch", "Premium/Discount": "ote_fib",
    "Supply/Demand": "order_block", "Killzone/Session": "killzone_bar",
    "Risk/Reward": "ote_fib", "Support/Resistance": "liquidity_sweep",
    "Trend": "bos_choch", "Candle": "liquidity_sweep", "Volume": "bos_choch",
    "Backtest": "bos_choch",
}


def svg_for_day(day, axis, title):
    """공용 textbook_assets.svg_diagram 우선, 실패하면 기존 svg_for 폴백."""
    kind = AXIS_SVG_KIND.get(axis)
    if _ta is not None and kind:
        try:
            svg = _ta.svg_diagram(kind, title=f"Day {day} · {title}")
            if svg and svg.lstrip().startswith("<svg"):
                return svg, kind
        except Exception:
            pass
    return svg_for(day, axis, title), None


def slot_from_evidence(ev):
    """day_evidence 한 Day → 6슬롯 근거 카드(교재 본문이 쓰는 모양)."""
    if not ev:
        return None
    def q(lst, n=2):
        return [it["quote"] for it in (lst or [])[:n]]
    numeric = [it for it in (ev.get("cases") or []) if any(ch.isdigit() for ch in it["quote"])]
    slot = {
        "원리": q(ev.get("principles")),
        "비유": q(ev.get("analogies")),
        "판별조건": q(ev.get("cases")),
        "함정": q(ev.get("counterexamples")),
        "영상인용": [f"[{it['t']}] \"{it['quote']}\" — {it['vid']}"
                     for it in (ev.get("quotes") or [])[:3]],
        "수치사례": [it["quote"] for it in numeric[:2]] or q(ev.get("cases"), 1),
    }
    return {k: v for k, v in slot.items()}

SRC = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료/02_소화_텍스트/external_feeds/ict_circle")
OUT_MD = SRC / "02_ict_circle_30일_플랜_교재.md"
OUT_DIR = Path.home() / ".hermes/data/invest_overlay/ict"
OUT_JSON = OUT_DIR / "ict_30day_plan.json"

# textbook_engine_v2 9섹션 구조 재사용 (LLM 호출 없음 — 구조/품질 기준만)
try:
    sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
    import textbook_engine_v2 as _eng
    SECTIONS = [s[0] for s in _eng.SECTIONS]
except Exception:
    SECTIONS = ["한눈에 이해하기","핵심 주장","내용을 쉽게 풀어 설명","핵심 논리","화자의 전망과 주장",
                "핵심적으로 알아둘 것","한계와 생각할 점","검증 필요","복습"]

# (축, 제목, 키워드, 핵심원리, 비유, 체크리스트4, 함정3)
DAYS = [
("Liquidity","오리엔테이션 — 진입 체인 전체 지도",["진입 체인","유동성","구조"],
 "ICT 진입은 단일 패턴이 아니라 유동성 스윕 → 구조 전환(MSS) → 되돌림 구간(FVG·OB) → 위치(프리미엄/디스카운트) → 시간대·손익비 확인의 체인이다. 앞 단계가 없으면 뒷 단계 신호는 가중치를 주지 않는다.",
 "도미노와 같다. 첫 조각(스윕)이 넘어지지 않았는데 마지막 조각(진입)만 세우면 체인이 아니다.",
 ["상위 시간대 방향을 먼저 적었는가","스윕이 있었는가, 아니면 그냥 돌파인가","구조 전환을 몸통 마감으로 확인했는가","되돌림 구간과 손절 자리가 진입 전에 정해졌는가"],
 ["FVG 하나만 보고 진입하기","체인의 순서를 건너뛰고 타점부터 찾기","신호가 많을수록 좋다고 착각하기"]),
("Candle","캔들 읽기 — 꼬리와 몸통",["캔들","꼬리","몸통"],
 "꼬리는 가격이 갔다가 거부당한 흔적이고, 몸통 마감은 그 시간대의 합의 가격이다. 구조 판단은 꼬리가 아니라 종가(몸통) 기준으로 한다.",
 "꼬리는 문을 두드린 손, 몸통은 실제로 들어와 앉은 자리다. 두드렸다고 입주한 게 아니다.",
 ["꼬리가 어떤 선을 찍고 돌아왔는가","종가가 선 위/아래 어디서 마감했는가","다음 봉 종가도 같은 쪽에 남는가","시간대를 바꿔도 같은 해석인가"],
 ["긴 꼬리 하나로 반전 단정하기","미완성 봉(진행 중 캔들)으로 판단하기","꼬리 끝을 구조 고점으로 기록하기"]),
("Trend","스윙 구조 — HH·HL·LH·LL",["HH","HL","스윙","구조"],
 "고점과 저점의 높낮이 배열이 구조다. HH+HL이면 상승 구조, LH+LL이면 하락 구조이며, MSS는 이 배열이 반대 방향으로 깨지는 순간이다.",
 "계단과 같다. 오르는 계단은 발판이 점점 높아지고, 방향 전환은 발판이 처음으로 낮아질 때 드러난다.",
 ["최근 스윙 고점·저점을 표시했는가","HH/HL 또는 LH/LL 배열이 유지되는가","깨진 지점이 몸통 마감인가 꼬리인가","상위 시간대 구조와 같은 방향인가"],
 ["모든 작은 굴곡을 스윙으로 세기","구조가 깨지기 전에 전환을 예단하기","하위 시간대 구조만으로 방향 정하기"]),
("Support/Resistance","지지·저항과 가짜 고점",["지지","저항","고점"],
 "지지·저항은 과거 반응이 반복된 가격대이며, 그 바깥에는 손절·돌파 주문(유동성)이 몰린다. 선 자체보다 선 바깥을 쓸고 돌아오는지가 핵심이다.",
 "댐의 수위선과 같다. 물이 선을 살짝 넘었다가 돌아오면 범람이 아니라 출렁임이다.",
 ["반응이 최소 두 번 반복된 선인가","선 바깥에 같은 높이의 고점/저점이 몰렸는가","돌파 후 종가가 선 밖에 머무는가","ICT 구간(FVG·OB)과 겹치는가"],
 ["한 번 닿은 가격을 강한 선으로 믿기","선에 닿자마자 반등을 단정하기","돌파 매수를 스윕과 구분하지 않기"]),
("Liquidity","유동성 풀 — 손절이 몰린 자리",["유동성","손절"],
 "같은 높이의 고점 위, 저점 아래에는 손절과 돌파 주문이 쌓인다. 가격은 종종 그 주문을 체결시키러 먼저 그쪽으로 움직인다.",
 "자석 근처 철가루와 같다. 주문이 몰린 곳은 가격을 끌어당기는 힘이 생긴다.",
 ["같은 높이 고점/저점이 두 개 이상인가","그 바깥에 손절이 몰릴 이유가 있는가","가격이 그쪽으로 가면 누가 강제로 체결되는가","스윕 뒤 돌아올 구간이 보이는가"],
 ["유동성을 방향 예측으로 쓰기","모든 고점을 유동성 풀로 부르기","스윕 전에 미리 진입하기"]),
("Liquidity","유동성 스윕 판별 — 쓸고 돌아오기",["스윕","유동성 스윕"],
 "스윕은 선 바깥까지 거래된 뒤 다시 범위 안으로 돌아와 마감하는 움직임이다. 돌아오지 못하고 밖에 마감이 이어지면 스윕이 아니라 이탈(돌파)이다.",
 "낚싯줄을 당겼다 놓는 것과 같다. 미끼만 건드리고 돌아오면 스윕, 줄째 끌고 가면 돌파다.",
 ["선 바깥까지 꼬리가 닿았는가","종가가 범위 안으로 돌아왔는가","다음 봉도 범위 안에 머무는가","스윕 뒤 구조 전환이 뒤따르는가"],
 ["꼬리만 보고 스윕 확정하기","돌파를 스윕으로 오독해 역방향 진입하기","스윕 직후 확인 없이 진입하기"]),
("Liquidity","스윕 vs 돌파 — 다섯 가지 구분",["스윕","돌파","구분"],
 "스윕과 돌파의 차이는 종가 위치, 되돌림 속도, 구조 전환 동반 여부, 시간대, 거래량으로 가른다. 다섯 중 최소 세 가지가 같은 쪽을 가리킬 때만 판정한다.",
 "같은 문을 여는 두 사람과 같다. 한 명은 엿보고 닫고(스윕), 한 명은 들어가 산다(돌파).",
 ["종가가 선 안/밖 어디인가","되돌림이 빠르고 깊은가","반대 방향 MSS가 나왔는가","킬존 시간대 안의 움직임인가"],
 ["한 가지 기준만으로 판정하기","판정이 갈리는데도 진입하기","시간대를 바꿔 유리하게 해석하기"]),
("BOS/MSS","BOS — 구조 지속 신호",["BOS","구조","돌파"],
 "BOS(Break of Structure)는 기존 방향으로 구조 고·저점을 몸통 마감으로 깨는 지속 신호다. 추세가 계속된다는 확인이지, 그 자리에서 쫓아 들어가는 신호가 아니다.",
 "계단을 한 칸 더 오른 것과 같다. 방향 확인 후에는 되돌림 발판을 기다린다.",
 ["기존 구조 방향과 같은 쪽 돌파인가","몸통 마감으로 깨졌는가","돌파 뒤 되돌림 구간(FVG·OB)이 생겼는가","손익비가 맞는 되돌림 자리인가"],
 ["BOS 캔들에서 추격 진입하기","꼬리 돌파를 BOS로 세기","상위 구조와 반대인 BOS를 따르기"]),
("BOS/MSS","MSS·CHoCH — 구조 전환 신호",["MSS","CHoCH","구조 전환"],
 "MSS/CHoCH는 반대 방향으로 구조를 깨는 전환 신호다. 스윕 뒤에 나온 MSS가 가장 신뢰도가 높고, 스윕 없는 MSS는 가짜 전환이 잦다.",
 "강물이 방향을 트는 지점과 같다. 물살(스윕)이 먼저 부딪힌 뒤에야 흐름이 바뀐다.",
 ["전환 전에 유동성 스윕이 있었는가","몸통 마감으로 반대 구조를 깼는가","깨진 지점이 실제 스윙인가","되돌림 진입 구간이 정해졌는가"],
 ["스윕 없는 작은 전환에 베팅하기","CHoCH와 BOS를 혼동하기","전환 확인 전에 선행 진입하기"]),
("BOS/MSS","꼬리 돌파 vs 종가 마감",["꼬리","종가","마감"],
 "꼬리로만 선을 넘은 것은 구조가 바뀐 게 아니다. 종가가 선 밖에 남고 다음 봉이 이를 지키는지를 봐야 전환과 스윕이 갈린다.",
 "시험 답안과 같다. 연필로 썼다 지운 흔적(꼬리)이 아니라 제출된 답(종가)이 채점된다.",
 ["종가가 선 밖에 있는가","다음 봉 종가가 이를 지키는가","시간대 마감까지 기다렸는가","같은 판정을 상위 시간대에서도 유지하는가"],
 ["진행 중 봉의 꼬리로 구조 선언하기","마감 직전 흔들림에 반응하기","시간대마다 기준 바꾸기"]),
("FVG","FVG — 가격 불균형 구간",["FVG","불균형"],
 "FVG(Fair Value Gap)는 세 캔들 사이 가격이 건너뛴 불균형 구간이다. 되돌림 때 지지·저항 후보가 되지만, 구조 전환·스윕 뒤에 나온 것만 우선한다.",
 "계단에서 한 칸을 건너뛴 자리와 같다. 발이 다시 그 빈칸을 디디러 돌아오기 쉽다.",
 ["세 캔들 사이 빈 구간이 실제로 있는가","스윕·MSS 뒤에 생긴 FVG인가","이미 메워진 구간은 아닌가","프리미엄/디스카운트 위치가 맞는가"],
 ["모든 FVG를 진입 자리로 보기","메워진 FVG를 재사용하기","방향과 반대 위치의 FVG 잡기"]),
("FVG","버려야 할 FVG — 무효 조건",["FVG","버려야","무효"],
 "이미 메워졌거나, 구조와 반대 방향이거나, 유동성을 쓸지 않고 생긴 FVG는 버린다. FVG를 버리는 기준이 진입 기준만큼 중요하다.",
 "유통기한 지난 쿠폰과 같다. 모양이 같아도 쓸 수 없는 건 쓸 수 없다.",
 ["구간이 이미 완전히 메워졌는가","상위 구조 방향과 맞는가","생성 전에 스윕이 있었는가","구간을 몸통으로 관통한 적이 있는가"],
 ["아까워서 무효 FVG를 붙잡기","부분 메움과 완전 메움을 구분 안 하기","무효 조건 없이 FVG 수집하기"]),
("FVG","IFVG·VI·LV — FVG 가족 구분",["IFVG","VI","LV"],
 "IFVG는 메워진 FVG가 반대로 작용하는 구간, VI는 캔들 사이 벌어진 틈, LV는 유동성 공백이다. 셋을 함께 봐야 되돌림 자리의 질이 갈린다.",
 "같은 가족의 형제와 같다. 닮았지만 역할이 다르니 이름표부터 붙인다.",
 ["원래 FVG가 메워져 IFVG가 됐는가","VI·LV가 같은 자리에 겹치는가","구조 전환 방향과 일치하는가","손절 자리가 구간 바깥에 잡히는가"],
 ["IFVG를 원래 방향으로 쓰기","틈이면 전부 FVG로 부르기","겹침 없이 단독 신호로 쓰기"]),
("Order Block","오더블록 — 강한 움직임 직전 캔들",["오더블록","Order Block","OB"],
 "오더블록은 강한 움직임 직전의 마지막 반대 캔들 구간이다. 구조를 깨고 나간 움직임 뒤의 것만 유효하며, 되돌림 진입 후보로 쓴다.",
 "활시위를 당긴 손과 같다. 화살이 날아가기 직전, 힘이 모인 자리가 OB다.",
 ["직후 움직임이 구조를 깼는가","마지막 반대 캔들을 정확히 표시했는가","구간이 아직 되돌림으로 소진되지 않았는가","위치가 프리미엄/디스카운트와 맞는가"],
 ["아무 반대 캔들이나 OB로 부르기","구조를 못 깬 움직임의 OB 쓰기","소진된 OB 재진입하기"]),
("Order Block","진짜 vs 가짜 오더블록 4가지",["오더블록","가짜","진짜"],
 "진짜 OB는 ①구조 돌파 동반 ②스윕 선행 ③FVG 동반 ④올바른 위치를 갖춘다. 넷 중 빠진 게 많을수록 가짜일 확률이 높다.",
 "지폐 감별과 같다. 한 가지 표식만으로는 부족하고 겹쳐 봐야 한다.",
 ["구조를 깬 움직임이 뒤따랐는가","생성 전 스윕이 있었는가","FVG가 함께 생겼는가","할인/프리미엄 위치가 맞는가"],
 ["모양만 보고 OB 확정하기","위치 필터 없이 진입하기","가짜 OB에서 물타기하기"]),
("Order Block","OB 리턴 — 되돌림 진입 설계",["OB 리턴","되돌림","진입"],
 "OB 리턴은 가격이 OB 구간으로 되돌아올 때 하위 시간대 확인(스윕·MSS)을 거쳐 진입하는 설계다. 구간에 닿았다는 것만으로 진입하지 않는다.",
 "버스가 정류장으로 돌아오는 것과 같다. 도착(도달)과 승차(확인)는 다른 일이다.",
 ["되돌림이 OB 구간에 도달했는가","하위 시간대 전환 확인이 있는가","손절이 OB 바깥에 있는가","목표까지 손익비가 2 이상인가"],
 ["도달 즉시 시장가 진입하기","손절 없이 구간 안에서 버티기","손익비 계산 없이 진입하기"]),
("Premium/Discount","프리미엄·디스카운트 — 위치 필터",["프리미엄","디스카운트","할인"],
 "구간 중간값 위는 비싼 자리(프리미엄), 아래는 싼 자리(디스카운트)다. 매수 후보는 할인 구간, 매도 후보는 프리미엄 구간에서만 찾는다.",
 "같은 물건도 세일 기간에 사야 한다. 신호가 좋아도 비싼 자리면 건너뛴다.",
 ["구간 고·저점과 중간값을 그었는가","현재 위치가 할인/프리미엄 어디인가","신호 방향과 위치가 맞는가","중간값을 넘으면 계획을 폐기하는가"],
 ["프리미엄에서 매수 신호 쫓기","구간을 임의로 다시 그어 합리화하기","위치 필터 없이 패턴만 보기"]),
("Premium/Discount","OTE — MSS 뒤 되돌림 비율 구간",["OTE","되돌림","피보나치"],
 "OTE(Optimal Trade Entry)는 MSS 뒤 되돌림이 깊어지는 비율 구간에서 진입 후보를 좁히는 방법이다. 구간 도달이 아니라 구간 안 확인 신호가 진입 조건이다.",
 "그네가 가장 높이 되돌아오는 지점과 같다. 그 지점에서 방향이 바뀌는지 확인하고 탄다.",
 ["MSS가 먼저 확인됐는가","되돌림이 OTE 구간에 들어왔는가","구간 안에 FVG·OB가 겹치는가","구간을 관통하면 무효로 처리하는가"],
 ["OTE 구간 도달만으로 진입하기","MSS 없이 OTE 긋기","무효 관통 뒤에도 계획 유지하기"]),
("Premium/Discount","피보나치 올바르게 긋기",["피보나치","Fibonacci"],
 "피보나치는 스윙 시작과 끝을 정확히 잡아야 의미가 있다. 잘못 그은 비율은 없는 것과 같으며, FVG·OB와 겹치는 비율만 가중치를 준다.",
 "자(尺)와 같다. 영점을 잘못 잡으면 모든 눈금이 틀어진다.",
 ["스윙 시작·끝이 구조 기준인가","방향(상승/하락)에 맞게 그었는가","비율 구간에 ICT 구간이 겹치는가","여러 비율을 겹쳐 합리화하지 않는가"],
 ["원하는 답이 나오게 스윙 고르기","모든 비율선을 신호로 보기","겹침 없는 비율에서 진입하기"]),
("Supply/Demand","수급 구간 — OB와 겹칠 때만",["수급","Supply","Demand"],
 "수급(Supply/Demand) 구간은 매수·매도가 몰린 자리다. 단독으로 쓰지 않고 오더블록·FVG와 겹칠 때만 가중치를 준다.",
 "두 지도를 겹쳐 보는 것과 같다. 겹치는 지점만 표시가 진해진다.",
 ["수급 구간이 명확히 표시되는가","OB·FVG와 겹치는가","위치 필터와 맞는가","소진 여부를 확인했는가"],
 ["수급 구간 단독 진입하기","겹침을 억지로 만들어내기","소진된 구간 재사용하기"]),
("Killzone/Session","킬존·세션 — 시간대 가중치",["킬존","세션","시간대"],
 "런던·뉴욕 개장처럼 변동성이 몰리는 시간대(킬존)에서는 같은 신호의 가중치가 높다. 킬존 밖 신호는 낮춰 보고, 국내 주식 시간대와 분리해 적용한다.",
 "시장이 문을 여는 시간과 같다. 사람이 몰릴 때 가격 발견이 일어난다.",
 ["지금이 킬존 시간대인가","신호가 킬존 안에서 완성됐는가","자산별 거래 시간과 맞는가","킬존 밖이면 비중·확신을 낮췄는가"],
 ["새벽 한산한 시간 신호를 과신하기","해외 세션을 국내 주식에 그대로 적용하기","시간대를 무시하고 신호 수집하기"]),
("Trend","상위·하위 시간대 정렬",["시간대","상위","하위"],
 "상위 시간대가 방향, 하위 시간대가 타점을 정한다. 4시간봉이 상승인데 5분봉이 하락이면, 하위 하락은 되돌림으로 보고 상위 방향의 진입 자리만 찾는다.",
 "지도와 내비게이션과 같다. 큰 지도가 목적지를, 내비가 골목 진입을 정한다.",
 ["상위 시간대 방향을 적었는가","하위 신호가 상위와 같은 방향인가","반대면 되돌림으로 분류했는가","시간대 조합을 고정해 쓰는가"],
 ["하위 시간대만 보고 방향 뒤집기","유리한 시간대로 계속 갈아타기","상위 구조 무효화를 놓치기"]),
("Volume","SMT 다이버전스 — 상관 쌍 비교",["다이버전스","SMT","상관"],
 "SMT는 상관 높은 두 자산 중 하나만 신고점/신저점을 만들고 다른 하나는 못 만드는 불일치다. 단독 신호가 아니라 스윕·구조 확인의 보조로만 쓴다.",
 "쌍둥이 중 한 명만 뛰는 것과 같다. 이상 신호일 뿐, 방향 확정은 아니다.",
 ["상관 쌍이 실제로 동행하는가","한쪽만 고점/저점을 갱신했는가","스윕·MSS가 뒤따르는가","단독으로 진입하지 않는가"],
 ["SMT만으로 역방향 진입하기","상관 없는 자산끼리 비교하기","불일치를 구조 전환으로 착각하기"]),
("Volume","거래량 — 움직임에 실렸는가",["거래량","Volume"],
 "거래량은 움직임에 실제 거래가 실렸는지 확인하는 보조 지표다. 돌파에 거래량이 실리고 되돌림에 줄면 구조 해석의 신뢰도가 오른다.",
 "박수 소리와 같다. 환호가 크면 진심일 확률이 높지만, 소리만으로 공연이 좋다고 단정하진 않는다.",
 ["돌파 봉 거래량이 평균 이상인가","되돌림에서 거래량이 주는가","스윕 봉의 거래량이 튀었는가","단독 신호로 쓰지 않는가"],
 ["거래량 하나로 진입 결정하기","자산별 거래량 특성을 무시하기","지표 10개를 켜고 신호를 희석하기"]),
("Risk/Reward","손익비 — 진입 전 계산",["손익비","리스크","목표"],
 "진입 전에 손절 자리와 목표 자리를 먼저 정하고, 보상 대비 위험이 낮으면 신호가 좋아도 건너뛴다. 손익비는 진입 후가 아니라 진입 전의 필터다.",
 "내기 전에 배당률을 보는 것과 같다. 확률이 높아도 배당이 나쁘면 좋은 내기가 아니다.",
 ["손절 자리가 구조 기준으로 정해졌는가","목표 자리가 유동성 기준으로 정해졌는가","손익비가 기준(예: 2) 이상인가","미달이면 실제로 건너뛰는가"],
 ["진입 후 손익비 합리화하기","목표를 희망 가격으로 잡기","손절을 넓혀 손익비를 속이기"]),
("Risk/Reward","손절·청산 회피 — 살아남기",["손절","청산","리스크"],
 "청산을 피하는 핵심은 포지션 크기와 손절 위치를 진입 전에 고정하는 것이다. 스윕 구간 안에 손절을 두면 정상 흔들림에도 털린다.",
 "안전벨트와 같다. 사고 뒤에 매는 벨트는 없다.",
 ["1회 손실 한도를 정했는가","손절이 스윕 구간 바깥인가","포지션 크기가 한도 안에 있는가","연속 손실 시 중단 규칙이 있는가"],
 ["손절 없이 버티며 물타기하기","스윕 꼬리 안에 손절 두기","손실 복구 매매하기"]),
("Risk/Reward","셋업 등급 — 좋은 셋업만 골라내기",["셋업","등급","구분"],
 "좋은 셋업은 체인 전 단계(스윕→MSS→구간→위치→시간대→손익비)가 갖춰진 것이다. 빠진 단계 수로 등급을 매기고, 낮은 등급은 기록만 하고 진입하지 않는다.",
 "시험 문제 선별과 같다. 아는 문제(높은 등급)만 풀어도 점수는 오른다.",
 ["체인 6단계를 모두 점검했는가","빠진 단계가 몇 개인가","등급 기준을 사전에 고정했는가","낮은 등급을 실제로 건너뛰는가"],
 ["등급을 진입 후 정당화에 쓰기","기준을 매번 바꾸기","모든 셋업을 A등급으로 부르기"]),
("Backtest","백테스트 — 규칙 검증 먼저",["백테스트","검증"],
 "규칙은 과거 구간에서 먼저 검증하고, 검증 안 된 규칙은 실전 가중치를 주지 않는다. 검증은 규칙을 고정하고 표본을 충분히 모아 승률·손익비를 함께 본다.",
 "신약 임상시험과 같다. 효능이 검증되기 전에는 처방하지 않는다.",
 ["규칙을 문장으로 고정했는가","표본이 충분한가(최소 수십 건)","승률과 손익비를 함께 봤는가","과최적화(규칙 짜맞추기)를 경계했는가"],
 ["좋은 구간만 골라 검증하기","규칙을 바꾸며 결과를 맞추기","검증 없이 실전 투입하기"]),
("Backtest","마인드셋 — 과최적화와 조급함 함정",["마인드셋","함정","심리"],
 "차트 앞에 오래 앉아 있다고 돈을 버는 게 아니다. 기다림이 전략의 일부이며, 수익 직후의 자만과 손실 직후의 복구 심리가 가장 비싼 함정이다.",
 "낚시와 같다. 찌가 움직일 때까지 기다리는 시간이 실력이다.",
 ["오늘 진입 조건이 실제로 왔는가","수익/손실 직후 감정 상태인가","계획 외 진입을 기록했는가","쉬는 날 규칙을 지켰는가"],
 ["지루해서 진입하기","수익 후 비중 키우기","남의 수익 인증에 흔들리기"]),
("Liquidity","종합 실전 — 진입 체인 풀코스 복습",["진입 체인","종합","실전"],
 "30일차는 체인 전체를 한 차트에서 순서대로 점검하는 날이다. 스윕→MSS→FVG·OB→위치→킬존→손익비가 모두 갖춰진 장면만 골라 기록하고, 하나라도 빠지면 '패스'라고 적는 연습을 한다.",
 "오케스트라 합주와 같다. 악기 하나가 아니라 전 파트가 맞아야 곡이 된다.",
 ["체인 6단계를 순서대로 적었는가","빠진 단계에서 멈췄는가","패스한 장면도 기록했는가","다음 30일 반복 계획을 세웠는가"],
 ["복습 없이 새 기법으로 넘어가기","패스 기록을 실패로 여기기","실거래로 복습을 대신하기"]),
]

AXIS_KW = {"FVG":["FVG"],"Order Block":["오더블록","Order Block","OB"],"Liquidity":["유동성","스윕"],
 "BOS/MSS":["MSS","BOS","CHoCH","구조"],"Premium/Discount":["프리미엄","디스카운트","할인"],
 "Supply/Demand":["수급","Supply"],"Killzone/Session":["킬존","세션","시간대"],
 "Risk/Reward":["손익비","리스크","손절"],"Support/Resistance":["지지","저항"],
 "Trend":["추세","구조","시간대"],"Candle":["캔들","꼬리"],"Volume":["거래량","다이버전스"],
 "Backtest":["백테스트","검증"]}

def parse_transcripts():
    vids = []
    for p in sorted(SRC.glob("*.md")):
        if p.name.startswith(("00_","01_","02_")): continue
        t = p.read_text(encoding="utf-8", errors="ignore")
        m_id = re.search(r'^id:\s*"?([\w-]+)"?', t, re.M)
        m_ti = re.search(r'^title:\s*"?(.+?)"?\s*$', t, re.M)
        if not m_id: continue
        lines = re.findall(r'\[(\d{2}):(\d{2})\]\s*(.*)', t)
        vids.append({"id": m_id.group(1), "title": (m_ti.group(1) if m_ti else p.stem),
                     "lines": [(int(a)*60+int(b), c) for a,b,c in lines], "text": t})
    return vids

def pick_videos(vids, axis, kws, used):
    keys = list(dict.fromkeys(kws + AXIS_KW.get(axis, [])))
    scored = []
    for v in vids:
        s = 0
        for k in keys:
            s += v["title"].lower().count(k.lower()) * 10
            s += min(v["text"].count(k), 20)
        s -= used.get(v["id"], 0) * 15  # 같은 영상 반복 완화
        scored.append((s, v))
    scored.sort(key=lambda x: -x[0])
    out = []
    for s, v in scored[:3]:
        sec, stamp = 0, "[00:00]"
        for tsec, line in v["lines"]:
            if tsec >= 20 and any(k.lower() in line.lower() for k in keys):
                sec, stamp = tsec, f"[{tsec//60:02d}:{tsec%60:02d}]"; break
        out.append({"id": v["id"], "title": v["title"], "timestamp": stamp, "seconds": sec,
                    "url": f"https://www.youtube.com/watch?v={v['id']}&t={sec}s"})
        used[v["id"]] = used.get(v["id"], 0) + 1
    return out

def svg_for(day, axis, title):
    rnd = random.Random(day * 7919)
    W, H, n = 640, 300, 18
    price, pts = 150.0, []
    drift = -3 if day % 2 else 3
    for i in range(n):
        o = price; c = price + rnd.uniform(-14, 14) + (drift if i > n//2 else -drift*0.4)
        hi, lo = max(o,c)+rnd.uniform(2,10), min(o,c)-rnd.uniform(2,10)
        pts.append((o,c,hi,lo)); price = c
    lo_all, hi_all = min(p[3] for p in pts), max(p[2] for p in pts)
    def Y(v): return 30 + (hi_all - v) / max(hi_all-lo_all,1) * (H-70)
    zone_y1, zone_y2 = Y(pts[n//2][2]), Y(pts[n//2][3])
    els = [f'<rect width="{W}" height="{H}" fill="#101418"/>',
           f'<rect x="{40+n//2*30}" y="{zone_y1:.0f}" width="{W-80-n//2*30}" height="{max(zone_y2-zone_y1,8):.0f}" fill="#f5c542" opacity="0.25"/>',
           f'<text x="{48+n//2*30}" y="{zone_y1-6:.0f}" fill="#f5c542" font-size="13">{html.escape(axis)} 구간</text>']
    for i,(o,c,hi,lo) in enumerate(pts):
        x = 50 + i*30; col = "#26a69a" if c >= o else "#ef5350"
        els.append(f'<line x1="{x+7}" y1="{Y(hi):.0f}" x2="{x+7}" y2="{Y(lo):.0f}" stroke="{col}" stroke-width="2"/>')
        els.append(f'<rect x="{x}" y="{Y(max(o,c)):.0f}" width="14" height="{max(abs(Y(o)-Y(c)),3):.0f}" fill="{col}"/>')
    els.append(f'<text x="16" y="24" fill="#e8e8e8" font-size="15">Day {day} · {html.escape(title)}</text>')
    els.append(f'<text x="16" y="{H-10}" fill="#9aa4ad" font-size="11">0토큰 도식(SVG) — 개념 설명용, 실거래 신호 아님</text>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">' + "".join(els) + "</svg>"


# ── 261221-ICT-PLAN30-V2: 6슬롯 근거 카드 + 구어체 정제 + 동종 축 오답 + 차트 프레임 2차 필터 ──
SLOT_KEYS = ("원리", "비유", "판별조건", "함정", "영상인용", "수치사례")
SLOT_PAT = {
    "원리": re.compile(r"(원리|왜|때문|의미|기준은|이유|구조는|이다|입니다)"),
    "비유": re.compile(r"(비유|같다|같아요|처럼|마치|쉽게 말하면|예를 들면)"),
    "판별조건": re.compile(r"(종가|마감|확인|기준|조건|돌아오|유지|지키)"),
    "함정": re.compile(r"(함정|조심|주의|틀리|착각|오해|실수|위험|속지)"),
    "수치사례": re.compile(r"\d+(?:\.\d+)?\s*(?:%|달러|원|배|분|초|봉|개|년|월|일|시간)"),
}
FILLER_RE = re.compile(r"(?<![가-힣])(어|음|아|이제|약간|되게|보시면은|보시면|그죠|뭐|좀|그러면|그래서|이렇게|저렇게|요거|이거|그거|저거|봐요|있죠|있어요)(?![가-힣])")
END_RE = re.compile(r"(습니다|합니다|해요|예요|이에요|거든요|잖아요|죠|다|요|까|니다|\.|\?|!)")

def clean_speech(t):
    """구어체 자막 문장 정제 — 군더더기 말버릇 제거 + 공백 정리 (0토큰)."""
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    t = FILLER_RE.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^[,.\s]+", "", t)
    return t


def split_sentences(lines):
    """[MM:SS] 줄 묶음을 문장 단위로 자른다 (마침표/물음표 또는 200자 상한)."""
    out, buf, start = [], [], None
    for sec, ln in lines:
        if start is None:
            start = sec
        buf.append(ln)
        txt = " ".join(buf).strip()
        if len(txt) >= 28 and END_RE.search(txt):
            out.append((start, txt)); buf = []; start = None
        elif len(txt) > 200:
            out.append((start, txt)); buf = []; start = None
    if buf and " ".join(buf).strip():
        out.append((start or 0, " ".join(buf).strip()))
    return out


def build_evidence_slot(day_no, spec, videos, by_id):
    """영상 대본에서 6슬롯 근거 카드(원리/비유/판별조건/함정/영상인용/수치사례)를 뽑는다."""
    axis, title, kws, principle, analogy, checks, traps = spec
    keys = list(dict.fromkeys(list(kws) + AXIS_KW.get(axis, [])))
    cands = []
    for v in videos:
        vv = by_id.get(v["id"])
        if not vv:
            continue
        for sec, sent in split_sentences(vv["lines"]):
            c = clean_speech(sent)
            if len(c) < 30 or len(c) > 220:
                continue
            h = len(re.findall(r"[가-힣]", c)); a = len(re.findall(r"[A-Za-z]", c))
            if h < 12 or h < a:      # 한국어 대본만 본문 인용
                continue
            score = sum(c.lower().count(k.lower()) for k in keys)
            cands.append((score, sec, c, v))
    cands.sort(key=lambda x: -x[0])
    seen, uniq = set(), []
    for score, sec, c, v in cands:
        k = c[:26]
        if k in seen:
            continue
        seen.add(k); uniq.append((score, sec, c, v))
    slots = {k: [] for k in SLOT_KEYS}
    used = set()
    for slot, pat in SLOT_PAT.items():
        for score, sec, c, v in uniq:
            if len(slots[slot]) >= 2:
                break
            if c[:26] in used or not pat.search(c):
                continue
            slots[slot].append(c); used.add(c[:26])
    slots["영상인용"] = [f"[{sec//60:02d}:{sec%60:02d}] \"{c}\" — {v['title']}"
                     for score, sec, c, v in uniq[:3]]
    for slot in SLOT_KEYS:
        if slot == "영상인용":
            continue
        if not slots[slot]:
            for score, sec, c, v in uniq:
                if c[:26] in used:
                    continue
                slots[slot].append(c); used.add(c[:26]); break
    return slots


def quiz_for(i, spec, all_specs):
    """동종 축(Same-Axis) 오답 풀에서만 보기를 뽑는다 — 다른 날 개념 오답 섞기 방지."""
    axis, title, kws, principle, analogy, checks, traps = spec
    same = [s for j, s in enumerate(all_specs) if j != i and s[0] == axis]
    pool_checks = [s[5][k] for s in same for k in range(4)]
    pool_traps = [s[6][k] for s in same for k in range(3)]
    if len(pool_checks) < 6:
        pool_checks += [s[5][0] for j, s in enumerate(all_specs) if j != i and s[0] != axis]
        pool_traps += [s[6][0] for j, s in enumerate(all_specs) if j != i and s[0] != axis]
    pool_checks = [x for x in dict.fromkeys(pool_checks)]
    pool_traps = [x for x in dict.fromkeys(pool_traps)]

    def opts(correct, pool, seed):
        r = random.Random(seed)
        cand = [x for x in pool if x != correct and x != correct.strip()]
        ds = r.sample(cand, min(3, len(cand)))
        while len(ds) < 3:
            ds.append("해당 없음" if len(ds) == 0 else f"보기 {len(ds)+1}")
        o = ds + [correct]; r.shuffle(o)
        return o, o.index(correct)

    o1, a1 = opts(checks[0], pool_checks, i * 3 + 1)
    o2, a2 = opts(traps[0], pool_traps, i * 3 + 2)
    o3, a3 = opts(checks[3], pool_checks, i * 3 + 3)
    return [
      {"q": f"Day {i+1} '{title}'에서 가장 먼저 확인할 판별 조건은?", "options": o1, "answer": a1,
       "explain": f"정답은 '{checks[0]}'. {principle.split('.')[0]}."},
      {"q": f"Day {i+1} '{title}'에서 대표적인 함정은?", "options": o2, "answer": a2,
       "explain": f"정답은 '{traps[0]}'. 함정을 피하는 기준이 진입 기준만큼 중요하다."},
      {"q": "진입(또는 패스) 결정 직전 마지막 확인으로 맞는 것은?", "options": o3, "answer": a3,
       "explain": f"정답은 '{checks[3]}'. 체크리스트 마지막 항목까지 통과해야 체인이 완성된다."}]


def build_sections(day):
    """9섹션 완성본 — 섹션마다 다른 근거를 배치해 겹치지 않게 한다."""
    ev = day["evidence_slot"]
    S = SECTIONS
    out = {}
    out[S[0]] = (f"오늘은 '{day['title']}'({day['axis']})를 배운다. 핵심 질문: 차트에서 이 개념을 "
                 f"판별하고, 함정을 피해, 진입 체인의 제자리에 놓을 수 있는가?")
    out[S[1]] = day["principle"] + ("\n" + "\n".join("- " + x for x in ev.get("원리", [])) if ev.get("원리") else "")
    out[S[2]] = "비유: " + day["analogy"] + ("\n" + "\n".join("- " + x for x in ev.get("비유", [])) if ev.get("비유") else "")
    out[S[3]] = ("영상에서 확인된 판별 조건:\n" + "\n".join("- " + x for x in ev.get("판별조건", []))
                 + "\n\n실전 체크리스트:\n" + "\n".join(f"- [ ] {c}" for c in day["checklist"]))
    out[S[4]] = ("화자 원문 인용(대본 발췌):\n" + "\n".join("- " + x for x in ev.get("영상인용", []))
                 + "\n\n조건이 갖춰질 때만 다음 단계로 간다. 체크리스트 중 하나라도 '아니오'면 오늘의 결론은 '패스'이며, 패스도 기록으로 남긴다.")
    out[S[5]] = ("핵심적으로 알아둘 것:\n" + "\n".join("- " + x for x in ev.get("함정", []))
                 + "\n\n흔한 함정·오답 포인트:\n" + "\n".join("- " + t for t in day["traps"]))
    out[S[6]] = ("한계와 생각할 점:\n" + "\n".join("- " + x for x in ev.get("수치사례", []))
                 + "\n\n이 교재는 개념 학습용이며 매매 신호가 아니다. 드릴은 기록 연습이고 실거래가 아니다.")
    v0 = (day.get("videos") or [{}])[0]
    v_ref = f"{v0.get('id', '')} {v0.get('timestamp', '')}".strip() or "대표 영상 미지정"
    chk0 = (day.get("checklist") or [""])[0]
    trap0 = (day.get("traps") or [""])[0]
    q0 = ((day.get("quiz") or [{}])[0]).get("q") or ""
    d0 = ((day.get("drills") or [{}])[0]).get("prompt") or ""
    out[S[7]] = (f"검증 필요(Day {day['day']} · {day['title']}): 대표 구간({v_ref}) 캡처가 차트 프레임인지 "
                 f"2차 필터(직선 에지 + 캔들 색 비율)로 확인하고, 도식({day.get('svg_kind') or 'svg'})과 함께 "
                 f"'{chk0}' 기준을 대조한다. 프레임 판정: {day.get('frame_note') or '미확인'}")
    out[S[8]] = (f"복습(Day {day['day']} · {day['axis']}): '{day['title']}' 4지선다 3문항(첫 문항: {q0}) + "
                 f"타점 드릴 3개(우선 과제: {d0}). 특히 함정 '{trap0}'에 걸리지 않았는지 해설과 함께 다시 점검한다.")
    return out


def is_chart_frame(path):
    """휘도/대비 컷을 통과한 프레임에서 얼굴·배너·슬라이드를 거르는 2차 필터(0토큰 PIL/NumPy)."""
    try:
        from PIL import Image
        import numpy as np
        im = Image.open(path).convert("RGB").resize((240, 135))
        a = np.asarray(im).astype(float)
        g = a.mean(axis=2)
        dx = np.abs(np.diff(g, axis=1)); dy = np.abs(np.diff(g, axis=0))
        edge = float((dx > 26).mean() + (dy > 26).mean())
        r, gg, b = a[..., 0], a[..., 1], a[..., 2]
        green = float(((gg > r + 16) & (gg > b + 6)).mean())
        red = float(((r > gg + 16) & (r > b + 6)).mean())
        color = green + red
        return bool(edge >= 0.015 and color >= 0.004)
    except Exception:
        return False


def capture_frame(day):
    """대표 영상 [MM:SS] 1프레임 0토큰 캡쳐 (yt-dlp 구간 + ffmpeg). 차트 프레임 아니면 버린다."""
    v = day["videos"][0]; sec = v["seconds"]
    out_jpg = OUT_DIR / "frames" / f"day{day['day']:02d}.jpg"
    if out_jpg.exists() and out_jpg.stat().st_size > 1000:
        if is_chart_frame(out_jpg):
            return f"frames/day{day['day']:02d}.jpg"
        day["frame_note"] = "기존 캡처가 차트 프레임 아님(2차 필터 탈락) → svg_only"
        return None
    tmp = OUT_DIR / "frames" / f".tmp{day['day']:02d}"
    try:
        subprocess.run(["yt-dlp", "-q", "-f", "bv*[height<=480]/b[height<=480]",
                        "--download-sections", f"*{sec//60:02d}:{sec%60:02d}-{sec//60:02d}:{sec%60+1:02d}",
                        "-o", str(tmp) + ".%(ext)s", f"https://www.youtube.com/watch?v={v['id']}"],
                       timeout=90, capture_output=True)
        clips = list((OUT_DIR / "frames").glob(f".tmp{day['day']:02d}.*"))
        if not clips:
            return None
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(clips[0]),
                        "-frames:v", "1", "-vf", "scale=480:-1", "-q:v", "6", str(out_jpg)],
                       timeout=30, capture_output=True)
        for c in clips:
            c.unlink(missing_ok=True)
        if out_jpg.exists() and out_jpg.stat().st_size > 1000:
            if not is_chart_frame(out_jpg):
                day["frame_note"] = "차트 프레임 아님(2차 필터 탈락) → svg_only"
                out_jpg.unlink(missing_ok=True)
                return None
            day["frame_note"] = "차트 프레임 통과"
            nas = SRC / "frames_30day"; nas.mkdir(exist_ok=True)
            shutil.copyfile(out_jpg, nas / out_jpg.name)
            return f"frames/day{day['day']:02d}.jpg"
    except Exception:
        pass
    return None


def main():
    enabled = os.environ.get("ICT_DRILL_V1", "1") != "0"
    vids = parse_transcripts()
    assert len(vids) == 72, f"대본 {len(vids)}편 (72 기대)"
    by_id = {v["id"]: v for v in vids}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "svg").mkdir(exist_ok=True)
    # 261221-ICT-UPG2: day_evidence 를 먼저 조립해 교재 본문 근거로 쓴다
    ev_path = OUT_DIR / "day_evidence.json"
    ev_stats, _evs = {}, []
    if _de is not None:
        try:
            _evs = _de.build_all(DAYS, vids, by_id, AXIS_KW)
            _payload = _de.write_json(_evs, ev_path)
            ev_stats = dict(_payload.get("stats") or {})
            print(f"day_evidence {ev_path} {ev_path.stat().st_size}B stats={ev_stats}")
        except Exception as _e:
            print(f"day_evidence 실패: {_e}")
            _evs = []

    used, days, md = {}, [], []
    md.append("# ICT 30일 공부 플랜 교재 (@ict_circle 72편 기반)\n")
    md.append("- 원천: 같은 폴더 색인 `00_ict_circle_전영상_목록_및_개념색인.md` + 대본 72편 `[MM:SS]` (0토큰 정적 파싱, 삭제 0건)")
    md.append("- 구조: `textbook_engine_v2.py` 9섹션 재사용 · 품질 기준: 기계 올인원교재(원리·비유/체크리스트/함정/대표 구간/드릴·퀴즈)")
    md.append("- 전용 범위: 투자앱 `/invest` 전용. 공부앱(`study.html`)·시험 DB 혼입 0건. 진행 상태 키: `localStorage['ict_30d_progress']`")
    md.append("- 즉시 OFF: 환경변수 `ICT_DRILL_V1=0` 으로 생성하면 JSON `enabled:false`")
    md.append("- 주의: 개념 공부용이며 매매 신호가 아니다. 드릴은 기록 연습, 실거래 아님.\n")
    for i, spec in enumerate(DAYS):
        axis, title, kws, principle, analogy, checks, traps = spec
        day = i + 1
        videos = pick_videos(vids, axis, kws, used)
        svg, svg_kind = svg_for_day(day, axis, title)
        (OUT_DIR / "svg" / f"day{day:02d}.svg").write_text(svg, encoding="utf-8")
        ev_slot = None
        if _evs and i < len(_evs):
            ev_slot = slot_from_evidence(_evs[i])
        if not ev_slot:
            ev_slot = build_evidence_slot(day, spec, videos, by_id)
        drills = [
          {"type": "찾기", "prompt": f"최근 차트 3개에서 '{title}' 장면을 찾아 날짜·시간대·근거를 기록하라. 없으면 '없음'이라고 적어라."},
          {"type": "반례", "prompt": f"겉보기엔 맞지만 함정({traps[0]})에 해당하는 반례 1개를 찾아 왜 무효인지 적어라."},
          {"type": "계획", "prompt": "가상 진입 계획을 세워라: 진입 구간 / 손절(구조 기준) / 목표(유동성 기준) / 손익비. 손익비 2 미만이면 '패스'로 기록하라. 실거래 금지."}]
        if _qg is not None:
            try:
                quiz = _qg.build_quiz(i, spec, DAYS, day_id=f"day{day:02d}")
            except Exception as _e:
                print(f"quiz_gen 실패 Day{day}: {_e}")
                quiz = quiz_for(i, spec, DAYS)
        else:
            quiz = quiz_for(i, spec, DAYS)
        d = {"day": day, "axis": axis, "title": title, "principle": principle, "analogy": analogy,
             "checklist": checks, "traps": traps, "videos": videos, "drills": drills, "quiz": quiz,
             "evidence_slot": ev_slot,
             "svg": f"svg/day{day:02d}.svg", "svg_kind": svg_kind, "frame": None, "frame_note": "캡처 안 함",
             "progress_key": "ict_30d_progress"}
        d["sections"] = build_sections(d)
        days.append(d)
        md.append(f"\n## Day {day} — {title} ({axis})\n")
        md.append(f"### 1. {SECTIONS[0]}\n{d['sections'][SECTIONS[0]]}")
        md.append(f"### 2. {SECTIONS[1]}\n{d['sections'][SECTIONS[1]]}")
        md.append(f"### 3. {SECTIONS[2]}\n{d['sections'][SECTIONS[2]]}\n\n"
                  f"![Day {day} 도식](svg/day{day:02d}.svg)")
        md.append(f"### 4. {SECTIONS[3]}\n{d['sections'][SECTIONS[3]]}")
        md.append(f"### 5. {SECTIONS[4]}\n{d['sections'][SECTIONS[4]]}")
        md.append(f"### 6. {SECTIONS[5]}\n{d['sections'][SECTIONS[5]]}\n\n대표 영상 구간:\n" + "\n".join(
            f"- {v['timestamp']} [{v['title']}]({v['url']})" for v in videos))
        md.append(f"대표 구간 캡쳐: ![Day {day} 대표 구간](frames_30day/day{day:02d}.jpg)")
        md.append(f"### 7. {SECTIONS[6]}\n{d['sections'][SECTIONS[6]]}")
        md.append(f"### 8. {SECTIONS[7]}\n{d['sections'][SECTIONS[7]]}")
        md.append(f"### 9. {SECTIONS[8]}\n{d['sections'][SECTIONS[8]]}\n\n차트 타점 드릴:\n" + "\n".join(
            f"{j+1}. ({x['type']}) {x['prompt']}" for j, x in enumerate(drills)))
        for j, q in enumerate(quiz):
            md.append(f"\n**Q{j+1}. {q['q']}**")
            md += [f"{k+1}) {o}" for k, o in enumerate(q["options"])]
            md.append(f"<details><summary>정답</summary>{q['answer']+1}번 — {q['explain']}</details>")
        md.append(f"\n- [ ] Day {day} 완료 체크 (앱에서는 `ict_30d_progress`에 저장)")
    if os.environ.get("ICT_FRAMES") == "1":
        (OUT_DIR / "frames").mkdir(exist_ok=True)
        with ThreadPoolExecutor(max_workers=4) as ex:
            for d, fr in zip(days, ex.map(capture_frame, days)):
                d["frame"] = fr
        print("frames", sum(1 for d in days if d["frame"]), "/30")
    data = {"schema": "ict_30day_plan/v2", "ticket": "261221-ICT-UPG2", "enabled": enabled,
            "flag_env": "ICT_DRILL_V1", "quality_flag_env": "ICT_QUALITY_V1",
            "app_scope": "/invest only (study.html 혼입 0)",
            "progress_storage": "localStorage['ict_30d_progress']", "source_videos": len(vids),
            "evidence_slots": list(SLOT_KEYS),
            "day_evidence": "day_evidence.json", "day_evidence_stats": ev_stats,
            "axes": sorted({d['axis'] for d in days}), "days": days}
    OUT_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    # 대시보드 API 가 읽는 자리에도 같은 JSON 을 둔다 (SSOT: invest_overlay 원본 → 대시보드 복사)
    dash_json = Path.home() / ".hermes/services/runtime/dashboard/data/ict_30day_plan.json"
    try:
        dash_json.parent.mkdir(parents=True, exist_ok=True)
        dash_json.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as _e:
        print("dashboard copy 실패:", _e)
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"OK days={len(days)} videos_src={len(vids)} enabled={enabled}")
    print(f"JSON {OUT_JSON} {OUT_JSON.stat().st_size}B")
    print(f"MD {OUT_MD} {OUT_MD.stat().st_size}B")
    print(f"SVG {len(list((OUT_DIR/'svg').glob('*.svg')))}개")


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
