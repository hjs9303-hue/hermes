/* ===== 21-columns.js — 레버리지 기초 칼럼 9편 (변동성 끌림·분할 수학·20 vs 40·TQQQ vs SOXL, AX30 용어사전 연결, 261217-IB12) ===== */

const COL_GLOSSARY = {
  "변동성 끌림": "기초지수가 오르내리며 제자리로 돌아와도, 일간 3배 복리 구조 때문에 3배 ETF 원금이 조금씩 줄어드는 현상이에요.",
  "일간 수익률 3배": "TQQQ·SOXL은 지수 가격 자체가 아니라 '오늘 하루 등락률'의 3배를 따라가도록 매일 새로 계산되는 상품이에요.",
  "조화평균": "매번 같은 금액(정액)으로 나눠 살 때 만들어지는 평균단가예요. 1회 매수 금액이 얼마든 같은 가격대에 샀다면 평단은 똑같이 나와요.",
  "별지점": "현재 보유 평단에 그날의 별%를 더한 기준 가격이에요. V2.2·V3.0·V4.0에서 매수·쿼터매도 기준선으로 써요.",
  "리버스모드": "정해진 분할(예: 40회)을 다 쓴 뒤에도 매도가 안 됐을 때, 남은 현금으로 4등분 쿼터매수와 5일 종가 평균 기준 MOC 매도를 번갈아 쓰는 방어 규칙이에요.",
  "경기순환 업종": "반도체처럼 호황과 불황(설비 증설→공급 과잉→감산→부족) 주기가 뚜렷해 주가 등락폭이 큰 업종을 말해요.",
  "손실·회복 비대칭": "원금이 반토막(-50%) 나면 본전을 찾으려면 +50%가 아니라 +100%가 올라야 하는 비대칭 수학 성질이에요.",
  "생존 편향": "끝까지 살아남아 성과가 좋았던 종목·기간만 골라 테스트해서 실제보다 훨씬 안전해 보이게 만드는 착시예요.",
  "G값 (완충 계수)": "VR 5.0에서 대기 현금(Pool)을 목표 평가금(V)에 얼마나 천천히 반영할지 정하는 숫자예요. G가 클수록 보수적으로 움직여요.",
  "VIX": "앞으로 30일 시장 변동성 기대를 나타내는 지수예요. 높을수록 투자자들이 불안해한다는 뜻으로 읽어요.",
  "공포탐욕지수": "시장 심리를 0(극단적 공포)~100(극단적 탐욕)으로 나타낸 지표예요. 숫자 자체보다 방향과 극단 구간을 봐요.",
  "낙폭": "고점에서 현재까지 얼마나 떨어졌는지를 %로 나타낸 값이에요. -10%면 고점 대비 10% 하락했다는 뜻이에요.",
  "환율": "달러 1개를 사는 데 필요한 원화예요. 오르면 원화 가치가 떨어진 것이고, 미국 주식 원화 평가액에는 플러스로 작용해요.",
  "기준금리": "중앙은행이 정하는 정책 금리예요. 오르면 돈 빌리는 비용이 비싸져 주식 밸류에이션에 부담이 돼요.",
  "하이일드 스프레드": "신용등급 낮은 회사채 금리와 국채 금리의 차이예요. 벌어질수록 신용 불안을 크게 본다는 신호예요.",
  "역레포": "은행·펀드가 남는 현금을 연준에 하룻밤 맡기는 창구예요. 잔액이 줄면 그 돈이 시장으로 나왔다는 뜻으로 읽어요.",
  "TGA": "미국 재무부의 연준 계좌 잔액이에요. 늘면 시중 유동성이 흡수되고, 줄면 풀리는 방향으로 봐요.",
  "MMF": "단기 국채 등에 투자하는 머니마켓펀드예요. 잔액이 크면 대기 자금이 많다는 뜻으로 읽어요.",
  "섹터": "비슷한 업종끼리 묶은 분류예요. 반도체·금융처럼 섹터별로 강약을 비교하면 돈이 어디로 가는지 보여요.",
  "상관관계": "두 자산이 같이 움직이는 정도예요. 1에 가까우면 같은 방향, -1에 가까우면 반대 방향으로 움직여요.",
  "백테스트": "과거 데이터로 규칙을 시험해 보는 거예요. 과거에 잘 됐다고 미래가 보장되지는 않아요.",
  "평단": "평균단가의 줄임말로, 내가 산 주식의 평균 매수 가격이에요.",
  "쿼터매도": "보유량의 4분의 1만 파는 규칙이에요. 리버스모드에서 현금을 조금씩 만들 때 써요.",
  "MOC": "장 마감 가격으로 체결되는 주문 방식이에요. 종가 기준 규칙에서 써요."
};

const COL_DOCS = [
  {
    id: "volatility-decay",
    cat: "레버리지 원리",
    title: "1. 변동성 끌림 — 제자리에 와도 왜 손실이 날까?",
    summary: "일간 3배 복리 구조 때문에 횡보장에서 원금이 깎이는 이유와 왕복·10일 횡보 숫자 예시",
    source: "quantstack.app/analysis/volatility-decay/",
    terms: ["변동성 끌림", "일간 수익률 3배"],
    sections: [
      {
        heading: "핵심 원리: 가격 3배가 아니라 '하루 수익률 3배'",
        body: "TQQQ나 SOXL은 지수가 한 달간 +10% 올랐다고 +30% 오르는 상품이 아니에요. 매일 장이 끝날 때마다 '그날 하루 등락률 × 3'을 적용해 새로 시작하기 때문에, 오르내림이 반복되면 기준점이 달라져 원금이 조금씩 줄어들어요."
      },
      {
        heading: "숫자 예시 ①: 한 번 오르고 원점 복귀할 때",
        table: {
          headers: ["구분", "시작", "1일차 (+10%)", "2일차 (-9.09%)", "최종 손익"],
          rows: [
            ["기초지수 (1배)", "100.00", "110.00", "100.00", "0.00% (제자리)"],
            ["3배 ETF (일간 3배)", "100.00", "130.00 (+30%)", "94.55 (-27.27%)", "-5.45% (원금 감소)"]
          ]
        }
      },
      {
        heading: "숫자 예시 ②: 매일 ±5%씩 10일(5회 왕복) 횡보할 때",
        list: [
          "1배 기초지수: (1.05 × 0.95)를 5번 곱하면 98.76이 되어 -1.24% 손실에 그쳐요.",
          "3배 ETF: 하루 +15%, 다음 날 -15%가 5번 반복되면 (1.15 × 0.85)^5 = 89.24가 되어 -10.76%가 빠져요.",
          "결론: 방향 없이 위아래로 크게 흔들리는 장이 길어질수록 3배 상품은 가만히 있어도 원금이 녹아요."
        ]
      }
    ],
    note: "변동성 끌림은 규칙이 고장 나서 생기는 게 아니라 일간 3배 상품의 수학적 성질이에요. 그래서 무한매수법은 한 번에 다 넣지 않고 나눠 사는 규칙을 씁니다."
  },
  {
    id: "split-buying-math",
    cat: "분할 수학",
    title: "2. 분할 매수 수학 — 나눠 사면 평단이 어떻게 움직일까?",
    summary: "한 번에 살 때와 4일 나눠 살 때의 평단·수익률 차이, 감정적 물타기와의 구분",
    source: "quantstack.app/analysis/split-buying-math/",
    terms: ["조화평균", "별지점"],
    sections: [
      {
        heading: "평단의 기본 공식",
        body: "평균단가(평단)는 '내가 넣은 총 달러 ÷ 내가 가진 총 주식 수'예요. 같은 금액을 넣더라도 주가가 내려갔을 때 사면 주식을 더 많이 받기 때문에 평단이 아래로 내려와요."
      },
      {
        heading: "숫자 예시: 주가 100 → 90 → 80 → 90 (4일째 $90 종료)",
        table: {
          headers: ["방식", "매수 내역", "보유 수량", "평단", "최종 평가금 (손익)"],
          rows: [
            ["일시불 ($400)", "1일차 $100에 전액", "4.0000주", "$100.00", "$360.00 (-10.00%)"],
            ["4일 분할 ($100×4)", "1.00 + 1.1111 + 1.25 + 1.1111주", "4.4722주", "$89.44", "$402.50 (+0.63%)"]
          ]
        }
      },
      {
        heading: "감정적 물타기와 무엇이 다를까?",
        list: [
          "감정적 물타기: '이제 바닥이겠지' 하는 느낌으로 금액과 시점을 즉흥적으로 정해 실탄이 금방 마릅니다.",
          "규칙 분할 매수: 총 시드를 미리 쪼개 두고(V2.2·V4.0은 40분할, V3.0은 20분할) 정해진 가격 공식(평단·별지점)으로만 기계적으로 나눠 삽니다."
        ]
      }
    ],
    note: "분할 매수는 주가가 떨어질 때 싸게 수량을 모아 반등 시 탈출 문턱을 낮춰 주는 계산법이에요."
  },
  {
    id: "split-count",
    cat: "분할 수학",
    title: "3. 20분할 vs 40분할 — 실제로 무엇이 달라질까?",
    summary: "정액 분할의 평단은 조화평균이라 같지만, 투입 속도와 평가 손실 금액이 2배 차이 나는 이유",
    source: "quantstack.app/analysis/split-count/",
    terms: ["조화평균"],
    sections: [
      {
        heading: "흔한 오해: '40분할이 20분할보다 평단이 더 잘 내려간다?'",
        body: "매일 같은 금액 M을 가격 p₁, p₂, … pₙ에 나눠 사면 평단은 'n ÷ (1/p₁ + 1/p₂ + … + 1/pₙ)'가 돼요. 이 식에서 1회 매수 금액 M이 위아래로 약분되어 사라지므로, 같은 날 같은 가격에 샀다면 20분할이든 40분할이든 평단과 수익률(%)은 완전히 같아요."
      },
      {
        heading: "숫자 예시: $100에서 10거래일간 매일 -2% 하락 ($83.37 도달, 시드 $4,000)",
        table: {
          headers: ["항목", "40분할 ($100/일)", "20분할 ($200/일)", "차이"],
          rows: [
            ["10일간 총 투입금", "$1,000 (시드의 25%)", "$2,000 (시드의 50%)", "투입 속도 2배"],
            ["조화평균 평단", "$91.16", "$91.16", "동일"],
            ["수익률 (종가 $83.37 기준)", "-8.54%", "-8.54%", "동일"],
            ["실제 평가 손익 금액", "-$85.36", "-$170.73", "손실 금액 2배"]
          ]
        }
      },
      {
        heading: "결국 무엇을 고르는 선택인가요?",
        list: [
          "20분할 (V3.0 기본): 20일 만에 실탄을 다 쓰므로 상승장에선 회전이 빠르지만, 긴 하락장에선 2배 빨리 현금이 바닥나요.",
          "40분할 (V2.2·V4.0 기본): 같은 하락장에서 절반만 투입한 채 버틸 수 있어 하락장 방어 여유가 더 큽니다."
        ]
      }
    ],
    note: "분할 수를 늘리는 건 평단을 더 낮추기 위해서가 아니라, 하락이 길어질 때 내 현금이 버티는 날짜를 늘리기 위해서예요."
  },
  {
    id: "tqqq-vs-soxl",
    cat: "종목·버전",
    title: "4. TQQQ vs SOXL — 왜 숫자 기준이 다를까?",
    summary: "나스닥100(100종목)과 반도체(약 30종목)의 구조 차이와 IB01 검증 별% 공식 비교",
    source: "quantstack.app/analysis/tqqq-vs-soxl/",
    terms: ["경기순환 업종", "별지점", "리버스모드"],
    sections: [
      {
        heading: "기초지수의 성격 차이",
        list: [
          "TQQQ (나스닥100 3배): 빅테크·소프트웨어·소비재·헬스케어 등 100개 대형주가 섞여 있어 한 업종 충격이 어느 정도 분산돼요.",
          "SOXL (반도체 3배): 약 30개 반도체 기업에 집중된 경기순환 업종이라 호황·불황에 따라 일간 등락폭이 훨씬 커요."
        ]
      },
      {
        heading: "IB01 정본 기준 두 종목의 공식 차이",
        table: {
          headers: ["기준 항목", "TQQQ", "SOXL"],
          rows: [
            ["목표 수익률 (V3.0·V4.0)", "+15%", "+20%"],
            ["40분할 별% 공식 (V4.0)", "15 − (0.75 × T)", "20 − T"],
            ["20분할 별% 공식 (V3.0)", "15 − (1.5 × T)", "20 − (2 × T)"],
            ["리버스모드 탈출 기준", "평단 대비 -15% 회복", "평단 대비 -20% 회복"]
          ]
        }
      }
    ],
    note: "SOXL은 하루 변동폭이 크기 때문에 목표 수익률(+20%)과 별% 폭을 TQQQ(+15%)보다 넓게 잡아 잦은 흔들림을 견디게 설계됐어요."
  },
  {
    id: "five-misconceptions",
    cat: "레버리지 원리",
    title: "5. 시작 전 바로잡는 3배 레버리지 오해 5가지",
    summary: "수익률 3배 착각, 무패 신화, 기한 있는 자금 투입 등 계좌가 흔들리는 대표 이유 5가지",
    source: "quantstack.app/analysis/five-misconceptions/",
    terms: ["변동성 끌림", "일간 수익률 3배"],
    sections: [
      {
        heading: "규칙보다 먼저 짚어야 할 5가지 착각",
        list: [
          "1. '지수가 10% 오르면 30% 번다' — 횡보 구간이 끼면 일간 3배 복리 때문에 30%보다 적게 오르거나 오히려 손실이 날 수 있어요.",
          "2. '규칙대로만 하면 절대 안 잃는다' — 분할 매수는 반등 확률과 회복 속도를 높이는 관리 도구이지 무패 보증서가 아니에요.",
          "3. '곧 쓸 돈도 분할이니 괜찮다' — 전세금·세금처럼 기한이 정해진 돈은 가장 싸게 담아야 할 하락 구간에서 강제로 팔게 만들어요.",
          "4. '40분할이면 무조건 버틴다' — 큰 하락장에서는 40회차가 모두 찰 수 있으므로 소진 후 리버스모드(또는 예비금) 규칙을 미리 알아둬야 해요.",
          "5. '장중에 싸 보이면 바로 산다' — LOC 종가 기준 규칙을 어기고 장중 감으로 매수하면 회차(T)와 별% 기준선이 꼬여요."
        ]
      }
    ],
    note: "투자앱은 규칙 계산과 기록을 도와주는 도구일 뿐이며, 언제 사고팔지 최종 판단은 본인의 자금 계획에 따라 직접 결정해야 해요."
  },
  {
    id: "version-evolution",
    cat: "종목·버전",
    title: "6. 무한매수법 버전 진화 (V2.2 → V3.0 → V4.0)",
    summary: "IB01 검증 정본 기준으로 정리한 버전별 핵심 변화와 설계 의도",
    source: "quantstack.app/analysis/version-evolution/",
    terms: ["별지점", "리버스모드"],
    sections: [
      {
        heading: "왜 버전이 계속 바뀌었을까?",
        body: "버전이 올라갈수록 핵심 목표는 세 가지였어요. ① 사람마다 다르게 해석하지 않게 가격 규칙을 딱 정하기, ② 후반전과 실탄 소진 뒤 탈출 방법 만들기, ③ 수익을 다음 사이클에 자연스럽게 이어 주기."
      },
      {
        heading: "IB01 검증 정본 버전 비교",
        table: {
          headers: ["버전", "기본 분할", "1회 매수금", "핵심 특징"],
          rows: [
            ["V2.2", "40분할", "총원금 ÷ 40 (고정)", "별%=10−T÷2, 평단+10% 목표, 단순 표준형"],
            ["V3.0", "20분할", "총원금 ÷ 20 (고정)", "TQQQ +15%/SOXL +20%, 반복리·빠른 회전"],
            ["V4.0", "40분할", "남은현금 ÷ (분할−T)", "소진 시 5일 종가 평균 기반 리버스모드 전환"]
          ]
        }
      }
    ],
    note: "구버전(V2.0·V2.1)은 현재 실사용 빈도가 낮아 별도 계산기 화면을 두지 않고, 앱에서는 V2.2·V3.0·V4.0 정본 엔진만 연결해요."
  },
  {
    id: "loss-recovery",
    cat: "레버리지 원리",
    title: "7. 손실과 회복의 비대칭 — -50%면 왜 +100%가 필요할까?",
    summary: "낙폭이 깊어질수록 본전 회복에 필요한 상승률이 기하급수적으로 커지는 수학",
    source: "quantstack.app/basics/loss-recovery/",
    terms: ["손실·회복 비대칭"],
    sections: [
      {
        heading: "회복률 공식: 손실률 ÷ (1 − 손실률)",
        body: "100달러가 50% 빠져 50달러가 되면, 다시 100달러가 되기 위해서는 50달러 기준으로 +50달러(+100%)가 올라야 해요. 기준 금액이 줄어들었기 때문이에요."
      },
      {
        heading: "주요 낙폭별 본전 회복 필요 수익률",
        table: {
          headers: ["현재 손실률", "남은 원금 ($100 기준)", "본전 회복 필요 상승률"],
          rows: [
            ["-10%", "$90.00", "+11.1%"],
            ["-30%", "$70.00", "+42.9%"],
            ["-50%", "$50.00", "+100.0%"],
            ["-80%", "$20.00", "+400.0%"]
          ]
        }
      }
    ],
    note: "3배 레버리지 ETF는 큰 하락이 오면 -50% 이상 빠지는 경우가 잦아서, 처음부터 시드를 쪼개 평단을 낮추는 구조가 중요해요."
  },
  {
    id: "backtest-trap",
    cat: "리스크·VR",
    title: "8. 백테스트 함정과 검수 기준 (IB14 연계)",
    summary: "과거 수익률 그래프만 보고 안심하면 위험한 3가지 이유와 검수 체크포인트",
    source: "quantstack.app/analysis/backtest-trap/",
    terms: ["생존 편향"],
    sections: [
      {
        heading: "과거 숫자를 그대로 믿으면 안 되는 이유",
        list: [
          "1. 구간 선택 편향: 2011~2021년처럼 미국 빅테크가 길게 오른 기간만 자르면 어떤 규칙도 좋아 보여요.",
          "2. 생존 편향: 지금 살아남아 인기 있는 종목만 골라 돌리면 망하거나 상장폐지된 위험이 빠져요.",
          "3. 비용·세금 누락: 매매 수수료, 환전 비용, 연 22% 양도소득세(250만원 공제 후)를 빼고 계산하면 실제 손에 쥐는 돈과 크게 달라져요."
        ]
      }
    ],
    note: "우리 앱의 '전략 > 백테스트' 탭은 수수료(bp)와 기간·종목을 함께 표시하며, 261217-IB14 검수 기준에 따라 세금 미반영 한계를 함께 고지해요."
  },
  {
    id: "vr-parameters",
    cat: "리스크·VR",
    title: "9. VR 5.0 파라미터(G·밴드·Pool)와 자금 설계 (IB13 연계)",
    summary: "G값 10과 20의 차이, ±15% 밴드, 적립·거치·인출식 Pool 한도 이해하기",
    source: "quantstack.app/analysis/vr-parameters/",
    terms: ["G값 (완충 계수)"],
    sections: [
      {
        heading: "핵심 공식: 다음 V = 현재 V + (Pool ÷ G) + 적립/인출",
        list: [
          "G값(완충 계수): Pool이 $2,000일 때 G=10이면 다음 V가 +$200 오르지만, G=20이면 +$100만 올라 더 천천히 보수적으로 늘어나요.",
          "밴드폭 ±15%: V가 $10,000이면 평가금이 $8,500 ~ $11,500 사이에 있을 땐 매매하지 않고 2주를 그냥 넘겨요.",
          "유형별 Pool 한도: 적립식은 현금 유입이 있어 Pool을 75%까지 쓰고, 거치식은 50%, 인출식은 현금 확보를 위해 25% 한도로 보수적 운용을 해요."
        ]
      }
    ],
    note: "실제 내 숫자를 넣어 계산해 보려면 '전략 > VR 5.0' 탭을 이용하세요."
  }
];

let _colState = {
  q: "",
  cat: "전체",
  docId: COL_DOCS[0].id,
  showGlossary: false,
  calcUpPct: 10,
  calcLossPct: 50
};

function _colFiltered() {
  const q = String(_colState.q || "").trim().toLowerCase();
  const cat = _colState.cat || "전체";
  return COL_DOCS.filter((d) => {
    if (cat !== "전체" && d.cat !== cat) return false;
    if (!q) return true;
    const hay = [
      d.cat, d.title, d.summary, d.source, d.note || "",
      (d.terms || []).join(" "),
      (d.sections || []).map((s) => [
        s.heading || "", s.body || "",
        (s.list || []).join(" "),
        s.table ? s.table.headers.join(" ") + " " + s.table.rows.map((r) => r.join(" ")).join(" ") : ""
      ].join(" ")).join(" ")
    ].join(" ").toLowerCase();
    return hay.includes(q);
  });
}

function _colNum(v) { if (typeof v === "number" && isFinite(v)) return v; if (typeof v !== "string") return 0; const s = v.trim(); return /^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$/.test(s) ? Number(s.replace(/,/g, "")) : 0; } /* 261221-1726A 16진·지수·쉼표 표기가 엉뚱한 퍼센트로 계산됨 방지, 투자판단 아님 */ /* 261221-1228A 참값·배열이 숫자로 둔갑 방지, 판단 생성 아님 */
function calcColVolatility(upPct) {
  const u = Math.max(0, Math.min(30, _colNum(upPct) || 0)) / 100;
  // 왕복 원점 복귀: 올랐다가(1+u) 정확히 원점(1)으로 돌아오는 하락률 d = u / (1 + u)
  const d = u / (1 + u);
  const etf3 = 100 * (1 + 3 * u) * (1 - 3 * d);
  const ret3 = etf3 - 100;
  return { upPct: u * 100, downPct: d * 100, etf3, ret3 };
}

function calcColRecovery(lossPct) {
  const l = Math.max(0, Math.min(99, _colNum(lossPct) || 0)) / 100; /* 261221-1228A */
  const need = l > 0 ? (1 / (1 - l) - 1) * 100 : 0;
  return { lossPct: l * 100, remain: 100 * (1 - l), need };
}

function _colGlossaryHtml(terms) {
  const full = !(terms && terms.length);
  const keys = full ? Object.keys(COL_GLOSSARY) : terms;
  const search = full ? '<input type="search" placeholder="용어 검색 (예: VIX, 낙폭)" aria-label="용어 검색" style="width:100%;box-sizing:border-box;padding:10px;margin-bottom:8px" oninput="var q=this.value.trim();document.querySelectorAll(\'.gloss-card\').forEach(function(c){c.style.display=(!q||c.textContent.indexOf(q)>=0)?\'\':\'none\'})"><div class="note" style="margin:0 0 8px">카드를 누르면 설명이 뒤집혀 나와요. 용어 ' + keys.length + '개</div>' : "";
  return search + keys.map((k) => {
    const desc = COL_GLOSSARY[k];
    if (!desc) return "";
    const flip = full ? ' onclick="var d=this.querySelector(\'.gloss-desc\');d.style.display=d.style.display===\'none\'?\'\':\'none\'" role="button" tabindex="0" title="눌러서 설명 보기"' : "";
    const descStyle = full ? "display:none;" : "";
    return `<div class="gloss-card" data-term="${esc(k)}"${flip} style="padding:7px 9px;background:var(--inp-bg);border:1px solid var(--line);border-radius:9px;margin-bottom:6px;cursor:${full ? "pointer" : "default"}">
      <div style="font-size:12.5px;font-weight:700;color:var(--acc)">${esc(k)}${full ? " · 눌러보기" : ""}</div>
      <div class="gloss-desc" style="${descStyle}font-size:12px;color:var(--tx);margin-top:2px;line-height:1.5">${esc(desc)}</div>
    </div>`;
  }).join("");
}

function _colDocHtml(doc, idx, total, prevDoc, nextDoc) {
  const secHtml = (doc.sections || []).map((s) => {
    let html = `<div style="margin-top:12px"><div style="font-size:13.5px;font-weight:700;color:var(--acc);margin-bottom:6px">${esc(s.heading || "")}</div>`;
    if (s.body) html += `<div class="note" style="margin-top:0;color:var(--tx);font-size:13px">${esc(s.body)}</div>`;
    if (s.list && s.list.length) {
      html += `<ul style="margin:6px 0 0;padding-left:18px;font-size:13px;line-height:1.6;color:var(--tx)">` +
        s.list.map((item) => `<li style="margin-bottom:4px">${esc(item)}</li>`).join("") + `</ul>`;
    }
    if (s.table) {
      const ths = s.table.headers.map((h) => `<th>${esc(h)}</th>`).join("");
      const trs = s.table.rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("");
      html += `<div class="scroll" style="margin-top:6px"><table><tr>${ths}</tr>${trs}</table></div>`;
    }
    html += `</div>`;
    return html;
  }).join("");

  const termTags = (doc.terms || []).map((t) => `<span class="tag re">용어: ${esc(t)}</span>`).join("");

  return `
  <div class="card" id="colDocCard">
    <h2>${esc(doc.title)} <span class="tag ok">${esc(doc.cat)} · ${idx + 1}/${total}</span></h2>
    <div class="note" style="margin-top:0;margin-bottom:6px">${esc(doc.summary)}</div>
    <div class="note" style="margin-top:0;margin-bottom:8px">출처: ${esc(doc.source)} ${termTags}</div>
    ${secHtml}
    ${(doc.terms && doc.terms.length) ? `<div style="margin-top:12px"><div style="font-size:12px;font-weight:700;color:var(--dim);margin-bottom:6px">AX30 용어사전 연결</div>${_colGlossaryHtml(doc.terms)}</div>` : ""}
    ${doc.note ? `<div class="warn" style="margin-top:10px;margin-bottom:0">${esc(doc.note)}</div>` : ""}
    <div class="row" style="margin-top:12px;justify-content:space-between">
      <button class="btn sm ghost" data-act="colGo:${prevDoc ? prevDoc.id : ""}" ${prevDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>◀ 이전${prevDoc ? ": " + esc(prevDoc.title.split("—")[0].trim()) : ""}</button>
      <button class="btn sm ghost" data-act="colGo:${nextDoc ? nextDoc.id : ""}" ${nextDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>다음${nextDoc ? ": " + esc(nextDoc.title.split("—")[0].trim()) : ""} ▶</button>
    </div>
  </div>`;
}

function renderColumns() {
  const cats = ["전체", "레버리지 원리", "분할 수학", "종목·버전", "리스크·VR"];
  const list = _colFiltered();
  let curIdx = list.findIndex((d) => d.id === _colState.docId);
  if (curIdx < 0 && list.length > 0) {
    curIdx = 0;
    _colState.docId = list[0].id;
  }
  const curDoc = curIdx >= 0 ? list[curIdx] : null;
  const prevDoc = curIdx > 0 ? list[curIdx - 1] : null;
  const nextDoc = (curIdx >= 0 && curIdx < list.length - 1) ? list[curIdx + 1] : null;

  const catBtns = cats.map((c) =>
    `<button class="btn sm ${_colState.cat === c ? "" : "ghost"}" data-act="colCat:${c}">${esc(c)}</button>`
  ).join("");

  const tocHtml = list.length ? list.map((d) => {
    const active = curDoc && d.id === curDoc.id;
    return `<button class="btn sm ${active ? "" : "ghost"}" data-act="colGo:${d.id}" style="text-align:left;width:100%;justify-content:flex-start;margin-bottom:5px;display:flex;gap:6px;align-items:center">
      <span class="tag ${active ? "ok" : ""}" style="margin-left:0">${esc(d.cat)}</span>
      <span>${esc(d.title)}</span>
    </button>`;
  }).join("") : `<div class="empty">검색어에 맞는 칼럼이 없어요. <button class="btn sm ghost" data-act="colReset">전체 보기</button></div>`;

  const vCalc = calcColVolatility(_colState.calcUpPct);
  const rCalc = calcColRecovery(_colState.calcLossPct);

  return `
  <div class="card">
    <h2>레버리지 기초 칼럼 <span class="tag ok">${COL_DOCS.length}편 · 쉬운말 재작성</span></h2>
    <div style="margin-bottom:8px">
      <label for="colSearchInput">칼럼 검색 (예: 변동성 끌림, 조화평균, 20분할, SOXL, 회복)</label>
      <div class="row">
        <input id="colSearchInput" type="search" value="${esc(_colState.q)}" placeholder="찾고 싶은 주제나 용어를 입력하세요" style="flex:1;min-width:180px" oninput="colOnSearch(this.value)">
        <button class="btn sm ghost" data-act="colToggleGlossary">${_colState.showGlossary ? "용어사전 닫기" : "AX30 용어사전"}</button>
        ${_colState.q || _colState.cat !== "전체" ? `<button class="btn sm ghost" data-act="colReset">초기화</button>` : ""}
      </div>
    </div>
    <div class="row" style="margin-bottom:10px">${catBtns}</div>
    <div class="note" style="margin-top:0;margin-bottom:8px">검색 결과 ${list.length}편 / 전체 ${COL_DOCS.length}편 · 공식 검증은 261217-IB01 기준</div>
    ${_colState.showGlossary ? `<div style="margin-bottom:10px">${_colGlossaryHtml()}</div>` : ""}
    <div id="colToc">${tocHtml}</div>
  </div>
  <div id="colBody">${curDoc ? _colDocHtml(curDoc, curIdx, list.length, prevDoc, nextDoc) : ""}</div>
  <div class="card">
    <h2>숫자 직접 확인해 보기 <span class="hint">공부용 미니 계산</span></h2>
    <div class="grid">
      <div>
        <label for="colUpInput">기초지수 왕복 등락폭 (+%, 최대 30)</label>
        <input id="colUpInput" type="number" min="0" max="30" step="1" value="${esc(_colState.calcUpPct)}" oninput="colCalcChange('up', this.value)">
        <div class="note" id="colVolOut">기초 +${vCalc.upPct.toFixed(0)}% 후 -${vCalc.downPct.toFixed(2)}% (원점) → 3배 ETF ${vCalc.etf3.toFixed(2)} (${vCalc.ret3.toFixed(2)}%)</div>
      </div>
      <div>
        <label for="colLossInput">계좌 손실률 (-%, 0~99)</label>
        <input id="colLossInput" type="number" min="0" max="99" step="1" value="${esc(_colState.calcLossPct)}" oninput="colCalcChange('loss', this.value)">
        <div class="note" id="colRecOut">-${rCalc.lossPct.toFixed(0)}% 하락(남은 돈 $${rCalc.remain.toFixed(0)}) → 본전 회복 필요 +${rCalc.need.toFixed(1)}%</div>
      </div>
    </div>
  </div>
  <div class="card">
    <h2>출처 및 안내 <span class="hint">참고 학습용</span></h2>
    <div class="note">
      · 출처: quantstack.app/analysis/ · quantstack.app/basics/ 칼럼을 바탕으로 우리 쉬운 말로 다시 썼어요.<br>
      · 공식·수치는 261217-IB01 검증 기준을 따르며, 사라·팔라 판단이나 자동 주문 기능은 제공하지 않아요.
    </div>
  </div>`;
}

function colOnSearch(val) {
  _colState.q = val;
  const list = _colFiltered();
  if (list.length > 0 && !list.some((d) => d.id === _colState.docId)) {
    _colState.docId = list[0].id;
  }
  const v = el("view");
  if (v) {
    const pos = el("colSearchInput") ? el("colSearchInput").selectionStart : null;
    v.innerHTML = renderColumns();
    if (typeof bindView === "function") bindView();
    const inp = el("colSearchInput");
    if (inp) {
      inp.focus();
      if (pos !== null && typeof inp.setSelectionRange === "function") {
        try { inp.setSelectionRange(pos, pos); } catch (_) {}
      }
    }
  }
}

function colCalcChange(kind, val) {
  if (kind === "up") {
    _colState.calcUpPct = val;
    const vCalc = calcColVolatility(val);
    const out = el("colVolOut");
    if (out) out.textContent = `기초 +${vCalc.upPct.toFixed(0)}% 후 -${vCalc.downPct.toFixed(2)}% (원점) → 3배 ETF ${vCalc.etf3.toFixed(2)} (${vCalc.ret3.toFixed(2)}%)`;
  } else if (kind === "loss") {
    _colState.calcLossPct = val;
    const rCalc = calcColRecovery(val);
    const out = el("colRecOut");
    if (out) out.textContent = `-${rCalc.lossPct.toFixed(0)}% 하락(남은 돈 $${rCalc.remain.toFixed(0)}) → 본전 회복 필요 +${rCalc.need.toFixed(1)}%`;
  }
}

function _colBtnVal(b,prefix){ try{ const a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; return a.startsWith(prefix)?a.slice(prefix.length).trim():""; }catch(e){ return ""; } } /* 261221-1805A 모르는 분류·글 버튼값은 현재 화면 유지하고 무시, 투자판단 아님 */
Object.assign(ACT, {
  colCat: (b) => {
    const cat = _colBtnVal(b,"colCat:"); if (["전체","레버리지 원리","분할 수학","종목·버전","리스크·VR"].indexOf(cat)<0) return; _colState.cat = cat;
    const list = _colFiltered();
    if (list.length > 0 && !list.some((d) => d.id === _colState.docId)) {
      _colState.docId = list[0].id;
    }
    render();
  },
  colGo: (b) => {
    const id = _colBtnVal(b,"colGo:");
    if (!id || !COL_DOCS.some((d)=>d&&d.id===id)) return;
    _colState.docId = id;
    render();
    const card = el("colDocCard");
    if (card && typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  },
  colToggleGlossary: () => {
    _colState.showGlossary = !_colState.showGlossary;
    render();
  },
  colReset: () => {
    _colState.q = "";
    _colState.cat = "전체";
    _colState.docId = COL_DOCS[0].id;
    render();
  }
});
