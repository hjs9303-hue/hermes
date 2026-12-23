/* ===== 19-guide.js — 무한매수·VR 가이드 문서 (목차·검색·이전/다음·우리말 재작성, 261217-IB11) ===== */

const GUIDE_DOCS = [
  {
    id: "version-select",
    cat: "기초·버전",
    title: "1. 버전 선택 가이드 (V2.2 · V3.0 · V4.0 · VR 5.0)",
    summary: "내 투자 성향과 분할 수에 맞는 버전을 고르는 기준과 버전별 별% 공식 비교",
    tags: ["버전", "V2.2", "V3.0", "V4.0", "VR5.0", "별%", "분할"],
    sections: [
      {
        heading: "한눈에 보는 버전 차이",
        body: "무한매수법은 시장을 맞히려는 방식이 아니라 정해진 규칙대로 쪼개서 사고파는 방법이에요. 버전이 올라갈수록 하락장에서 자금이 너무 빨리 바닥나는 일을 줄이고 탈출 기회를 넓히는 방향으로 다듬어졌어요.",
        table: {
          headers: ["버전", "기본 분할", "TQQQ 별% 공식", "SOXL 별% 공식", "목표 매도"],
          rows: [
            ["V2.2", "40분할", "10 − (T ÷ 2)", "10 − (T ÷ 2)", "평단 +10%"],
            ["V3.0", "20분할", "15 − (1.5 × T)", "20 − (2 × T)", "TQQQ +15% / SOXL +20%"],
            ["V4.0", "40분할", "15 − (0.75 × T)", "20 − T", "TQQQ +15% / SOXL +20%"],
            ["VR 5.0", "2주 주기", "밴드(V±15%) 비교", "밴드(V±15%) 비교", "상단 초과 시 리밸런싱"]
          ]
        }
      },
      {
        heading: "어떤 버전을 고르면 좋을까?",
        list: [
          "V4.0 (40분할): 현재 가장 많이 쓰이는 기본형이에요. 남은 현금을 남은 회차(분할수−T)로 나누어 매수금을 정하고, 분할을 다 쓰면 리버스모드로 넘어가요.",
          "V3.0 (20분할): 자금 회전이 빠르지만 그만큼 하락장에서 소진이 빨라요. 수익을 다음 사이클에 바로 보태는 반복리 성격이 강해요.",
          "V2.2 (40분할): 목표 수익률이 +10%로 낮아 비교적 자주 익절하지만, 하락장 방어 규칙은 V4.0보다 단순해요.",
          "VR 5.0 (밸류 리밸런싱): 매일 주문하는 무한매수와 달리 2주에 한 번만 평가금과 목표값(V)을 비교해 사고팔아요."
        ]
      }
    ],
    note: "이 앱의 오늘의 주문 계산기는 V2.2·V3.0·V4.0 정본 엔진과 직접 연결되어 있고, VR 5.0은 전용 탭에서 계산해요."
  },
  {
    id: "fund-design",
    cat: "주문·자금",
    title: "2. 자금 설계 (시드 분할 · 예비금 · QLD 모아가기)",
    summary: "총 투자금(Seed)을 나누는 법, 1회 매수금 계산, 하락장 대비 예비 자금 설계",
    tags: ["자금설계", "시드", "분할", "1회매수금", "예비금", "QLD"],
    sections: [
      {
        heading: "총 투자금과 1회 매수금",
        list: [
          "투자원금(Seed)은 한 사이클에 넣기로 정한 전체 달러 금액이에요. 중간에 생활비로 빼지 않을 여유 자금으로 잡아요.",
          "V2.2·V3.0은 원금 ÷ 분할수로 1회 매수금을 고정하지만, V4.0은 남은 현금 ÷ (분할수 − T)로 매 회차 다시 계산해요.",
          "한 주 가격이 1회 매수금보다 비싸면 0주가 되어 주문이 안 나갈 수 있어요. 최소 1회 매수금이 대상 종목 1~2주 가격 이상이 되도록 원금과 분할수를 맞추세요."
        ]
      },
      {
        heading: "하락장 대비와 QLD 모아가기",
        list: [
          "40분할이 모두 소진된 뒤에도 주가가 더 내릴 수 있어요. V4.0에서는 소진 후 리버스모드로 넘어가 남은 현금을 4등분(쿼터매수)해 대응해요.",
          "QLD 모아가기 개념: 사이클이 끝날 때마다 나온 수익 일부를 바로 원금에 합치지 않고, 변동성이 상대적으로 완만한 QLD(나스닥100 2배)에 따로 모아 두었다가 다음 종자돈이 차면 새 사이클을 여는 방식이에요.",
          "설정 탭의 QLD 모아가기 비율은 기록·참고용이며 앱이 자동으로 이체하거나 주문하지 않아요."
        ]
      }
    ],
    note: "사이클 도중에 분할 수를 임의로 바꾸면 회차 T와 별% 기준선이 어긋날 수 있어요. 새 사이클을 시작할 때 바꾸는 편이 안전해요."
  },
  {
    id: "loc-moc",
    cat: "주문·자금",
    title: "3. LOC · MOC 주문 규칙과 큰수 주의",
    summary: "장마감 지정가(LOC)와 장마감 시장가(MOC)의 차이, 별지점 - $0.01 규칙",
    tags: ["LOC", "MOC", "별지점", "큰수", "지정가", "쿼터매도"],
    sections: [
      {
        heading: "LOC와 MOC가 무엇인가요?",
        list: [
          "LOC (Limit On Close, 장마감 지정가): 정규장이 끝날 때 종가가 내가 적은 가격보다 유리할 때만 체결되는 주문이에요. 매수 LOC는 종가가 주문가 이하일 때, 매도 LOC는 종가가 주문가 이상일 때 체결돼요.",
          "MOC (Market On Close, 장마감 시장가): 가격을 정하지 않고 정규장 마감 종가로 무조건 체결하는 주문이에요. V4.0 리버스모드에서 보유 수량 일부를 정리할 때 주로 써요.",
          "일반 지정가(Limit): 장중에도 가격이 닿으면 바로 체결돼요. 무한매수법에서는 목표 수익률(+10%/+15%/+20%) 매도에만 일반 지정가를 걸어 둬요."
        ]
      },
      {
        heading: "가격 정하는 기본 규칙",
        table: {
          headers: ["주문 종류", "가격 공식", "체결 조건", "비고"],
          rows: [
            ["전반전 평단 매수", "평단 × 1.00 (또는 LOC)", "종가 ≤ 평단", "전반전(T < 분할÷2)"],
            ["별지점 매수", "별지점 − $0.01", "종가 ≤ 별지점−0.01", "매도선과 1센트 분리"],
            ["쿼터 매도 (1/4)", "별지점 그대로", "종가 ≥ 별지점", "LOC 매도"],
            ["목표가 매도 (3/4)", "평단 × (1 + 목표%)", "장중/종가 ≥ 목표가", "일반 지정가"]
          ]
        }
      },
      {
        heading: "큰수 주문 거부 방지",
        body: "전반전 초반에는 별%가 +12%~+20%로 높아서 별지점이 전일 종가보다 훨씬 높게 나올 수 있어요. 증권사마다 전일 종가 대비 일정 비율을 넘는 LOC 주문을 막는 경우가 있으므로, 오늘의 주문 화면의 큰수 계산 카드를 함께 확인하고 증권사 주문 가능 범위를 먼저 보세요."
      }
    ],
    note: "매수가에서 $0.01을 빼는 이유는 같은 날 매수 LOC와 매도 LOC가 같은 가격에 걸려 동시에 체결되거나 주문이 꼬이는 일을 막기 위해서예요."
  },
  {
    id: "vr-guide",
    cat: "VR·운용",
    title: "4. VR 5.0 운용 유형과 G값·밴드·Pool 한도",
    summary: "2주 주기 밸류 리밸런싱의 핵심 변수(V·Pool·G·밴드), G /10~/40 비교, 유형 전환 원칙",
    tags: ["VR", "VR5.0", "V", "Pool", "G", "G값", "밴드", "적립식", "거치식", "인출식", "강세장", "편향"],
    sections: [
      {
        heading: "VR 5.0 핵심 용어 4가지",
        list: [
          "V (목표 평가금): 이번 2주 사이클에서 기준이 되는 목표 주식 평가 금액이에요. 다음 사이클 목표는 V + (Pool ÷ G) + 적립/인출금으로 정해요.",
          "Pool (대기 현금): 주식을 사기 위해 계좌에 남겨 둔 현금이에요. 주식을 팔면 Pool이 늘고, 주식을 사면 Pool이 줄어요.",
          "G (완충 계수): Pool을 얼마나 천천히 V에 반영할지 정하는 숫자예요(기본 10). G가 클수록 한 번에 늘어나는 V가 완만해져 현금 비중이 높아져요.",
          "밴드폭 (±15%): 현재 주식 평가금이 V의 ±15% 안에 있으면 매매하지 않고 그대로 기다려요. 상단을 넘으면 넘친 만큼 팔고, 하단 아래로 내려가면 모자란 만큼 사요."
        ]
      },
      {
        heading: "G값(/10 ~ /40) 선택 도우미 표 (밴드 ±15% 고정, 2011~2020년)",
        table: {
          headers: ["G값", "평균 P/V", "평균 현금 비중", "수익 배수", "위험 배수", "추천 단계"],
          rows: [
            ["/10", "0.152", "13.2%", "2.98배", "2.37배", "적립식·거치식 초기"],
            ["/20", "~0.27", "~21%", "2.74배", "2.18배", "자산 증가 후 · 인출식 시작"],
            ["/30", "~0.38", "~27%", "2.53배", "2.03배", "변동성 완화 중·대형 계좌"],
            ["/40", "0.4672", "31.84%", "2.38배", "1.91배", "보수적 운용 (QLD 2배급 위험)"]
          ]
        }
      },
      {
        heading: "밴드폭 비교 (G=/10 고정)",
        table: {
          headers: ["밴드폭", "거래 빈도", "수익·위험 영향", "특징"],
          rows: [
            ["±15% (기본)", "보통 (몇 주 쉼)", "기준선", "비용과 지루함의 균형"],
            ["±10%", "거의 매 사이클", "매우 미세", "자주 거래해 지루함은 적으나 수수료 증가"],
            ["±5%", "매우 잦음", "매우 미세", "작은 변동에도 즉시 반응"],
            ["+25% / −20%", "드묾", "매우 미세", "초기 비대칭 기준"]
          ]
        }
      },
      {
        heading: "운용 유형별 Pool 사용한도와 유형 전환 원칙",
        table: {
          headers: ["운용 방식", "기본 Pool 한도", "특징", "적합한 상황"],
          rows: [
            ["적립식", "75%", "매달/2주마다 현금을 추가 납입", "급여 등 꾸준한 현금 흐름이 있을 때"],
            ["거치식", "50%", "추가 입출금 없이 초기 자금으로 운용", "목돈을 한 번에 넣어 굴릴 때"],
            ["인출식", "25%", "정기적으로 현금을 빼서 생활비로 사용", "은퇴 자금 등에서 현금을 인출할 때"]
          ]
        },
        list: [
          "세 유형은 V 계산식이 같고 적립/인출 항 부호만 달라요. 하지만 유형을 바꾸면 Pool 한도(75%→50%→25%)도 함께 바뀌므로 전환 시 한도부터 먼저 맞춰야 해요.",
          "시황을 보고 2주마다 유형을 바꾸면 규칙 매매가 흔들려요. 전환은 수개월 단위로 미리 계획해서 실행하세요."
        ]
      },
      {
        heading: "강세장 구간 편향 경고 (2011~2020년)",
        body: "위 G값 비교 표의 숫자는 미국 증시가 10년 중 9년 상승하고 금리가 거의 0%였던 2011~2020년 구간의 결과예요. 상승장에서는 현금을 적게 쥔 /10이 유리해 보이지만, 하락·횡보장이 길어지면 /20~/40의 높은 현금 비중이 계좌를 버티게 해 줘요. 과거 숫자만으로 미래 수익을 기대하지 말고 내 계좌 규모와 생활 현금 흐름에 맞춰 정하세요."
      }
    ],
    note: "VR 5.0은 2주마다 정해진 날에만 평가금을 확인해 주문해요. 2주 중간에 가격이 오르내려도 임의로 사고팔지 않는 것이 원칙이에요."
  },
  {
    id: "tax-fee",
    cat: "세금·실수",
    title: "5. 미국 ETF 세금과 수수료 기초",
    summary: "해외주식 양도소득세 기본공제 250만원과 배당세, 수수료 확인 포인트",
    tags: ["세금", "양도소득세", "250만원", "배당세", "수수료", "환전"],
    sections: [
      {
        heading: "해외주식 양도소득세 구조",
        list: [
          "1월 1일부터 12월 31일까지 미국 주식을 팔아 확정된 순수익(이익 − 손실 − 매매수수료)을 합산해요.",
          "연간 순수익에서 기본공제 250만원을 뺀 나머지 금액에 22%(양도소득세 20% + 지방소득세 2%) 세율이 적용돼요.",
          "익절이 잦은 무한매수법 특성상 수익이 커지면 다음 해 5월 종합소득세·양도소득세 신고 기간에 납부할 세금 현금을 미리 따로 챙겨 두는 편이 좋아요."
        ]
      },
      {
        heading: "배당세와 거래 비용",
        list: [
          "미국 상장 ETF 배당금에는 지급 시점에 15% 배당소득세가 원천징수돼요.",
          "증권사마다 매매 수수료(거래세·SEC Fee 포함)와 달러 환전 스프레드 우대율이 달라요. 잦은 분할 매매를 하므로 수수료 우대 여부를 증권사 앱에서 확인하세요.",
          "같은 종목을 여러 번 나눠 사고팔 때 증권사별로 이동평균법 또는 선입선출법으로 평단과 양도차익을 계산하므로 내 증권사 기준을 확인해야 해요."
        ]
      }
    ],
    note: "세법과 공제 요건은 개인 소득 상황과 개정에 따라 달라질 수 있어요. 실제 신고 전에는 증권사 양도세 조회 화면이나 세무 전문가 안내를 확인하세요."
  },
  {
    id: "mistakes-10",
    cat: "세금·실수",
    title: "6. 초보자 실수 10가지 체크리스트",
    summary: "무한매수법·VR을 처음 쓸 때 가장 자주 겪는 입력·주문 실수 10가지",
    tags: ["실수", "체크리스트", "초보", "주의", "오류"],
    sections: [
      {
        heading: "주문 전에 꼭 확인하는 10가지",
        list: [
          "1. V4.0에서 1회 매수금을 '총원금 ÷ 분할수'로 고정 계산하는 실수 — V4.0은 남은 현금을 남은 회차(분할수−T)로 나눠요.",
          "2. 후반전(T ≥ 분할÷2)인데 별% 부호를 더하기(+)로 착각 — 후반전에는 별%가 0% 또는 마이너스(−)가 되어 평단보다 낮은 가격에도 매도 기준선이 내려와요.",
          "3. LOC 대신 일반 지정가나 시장가로 주문 — 장중 변동에 바로 체결되어 종가 기준 규칙이 깨질 수 있어요.",
          "4. 매수 LOC와 매도 LOC 가격을 똑같이 입력 — 매수가는 반드시 별지점 − $0.01로 1센트 낮춰야 해요.",
          "5. 큰수 주문 거부 미확인 — 전일 종가 대비 별지점이 너무 높으면 증권사가 주문을 막을 수 있어요.",
          "6. 리버스모드에서 매도만 하고 쿼터매수를 빠뜨리는 실수 — 리버스모드는 보유 일부 MOC 매도와 남은 현금 1/4 쿼터매수를 규칙대로 진행해요.",
          "7. 사이클 도중에 임의로 분할 수를 바꾸는 실수 — T 진행률과 별% 표가 어긋나요.",
          "8. 소수점 수량이나 수수료 차이를 방치 — 실제 체결된 주수와 누적 투입금을 일지에 맞춰 주어야 평단 오차가 안 쌓여요.",
          "9. VR 5.0을 매일 열어 보고 임의 매매 — VR은 2주 주기가 핵심이에요.",
          "10. 연말 양도소득세(250만원 초과 수익 22%) 예비 현금을 고려하지 않고 전액 재투자하는 실수."
        ]
      }
    ],
    note: "이 앱의 모든 계산 결과는 참고용이며, 실제 주문 전 증권사 주문창의 수량·주문유형·예상금액을 반드시 한 번 더 확인하세요."
  },
  {
    id: "sniper-jubjub-bot",
    cat: "주문·자금",
    title: "7. 무매 4.0 정밀 계산 · 스나이퍼 · 자동화 참고",
    summary: "평단가 소수점 오차 방지, 폭락장 보너스 줍줍 공식, 하이브리드 스나이퍼 3축과 시트·봇 참고사항",
    tags: ["별지점", "평단가", "줍줍", "스나이퍼", "자동화", "구글시트"],
    sections: [
      {
        heading: "평단가 정밀도와 폭락장 보너스 줍줍",
        list: [
          "평단가 오차 방지: 증권사 실제 평단가(소수점 4자리 등)를 반올림한 값으로 별지점을 계산하면 $0.01~$0.03 역산 오차가 생길 수 있어요. 계산 시 원평단가 기준으로 별값을 구한 뒤 마지막에 반올림하세요.",
          "별% 공식(40분할·목표 15%): 별% = 15 − 0.75×T (예: T=1.5일 때 13.875%), 별값 = 평단가 × (1 + 별%). 별지점 매수는 매도선과 겹치지 않게 별지점 − $0.01로 둬요.",
          "보너스 줍줍 공식: 기본 매수 수량(Q_Base)이 1주 이상일 때, 1회 예산 ÷ (Q_Base + n) 값을 소수 둘째 자리 버림(ROUNDDOWN)해 $0.01 초과 구간마다 1주씩 추가 LOC 덫을 세워 급락장 체결을 노려요."
        ]
      },
      {
        heading: "TQQQ 무매 하이브리드 스나이퍼 3축 (참고)",
        list: [
          "전체 잔고청산(15%): 계좌 수익률이 목표(+15%)에 도달했을 때 1/4 쿼터 물량이 종가(LOC)로 미체결되는 일을 줄이기 위한 전체 정리 기준이에요.",
          "상단 쿼터 익절: 당일 별% 가격 이상 장중 슈팅이 나올 때 쿼터 물량(1/4)을 점검하는 기준이에요.",
          "하단 스나이퍼 대기선: 볼린저밴드 하한가 등 방어선 이하 급락 시 1회 매수액 한도 안에서 대응하는 기준이에요."
        ]
      },
      {
        heading: "구글 시트 · 봇 · 매크로 활용 시 주의점",
        list: [
          "구글 시트 연동(Apps Script): 시트의 행·열을 임의로 추가하거나 삭제하면 셀 좌표가 어긋날 수 있고, 외부 AI API 키는 비공개로 유지하며 월 지출 한도를 먼저 잠그는 편이 안전해요.",
          "자동화 도구와 법규: 증권사 API나 텔레그램 알림 봇을 직접 만들더라도 타인 계좌에 자동 주문을 넣어 주는 서비스는 투자일임업 인가 대상이므로 개인 학습·조회 용도로만 구분해야 해요.",
          "이 앱은 조회·계산·알림 확인 전용(READ_ONLY)으로 동작하며 직접 주문을 실행하지 않아요."
        ]
      }
    ],
    note: "카페 실전 복기·지식팩 정리 내용을 바탕으로 연결한 참고 안내이며, 증권사별 화면 명칭과 조건은 수시로 바뀔 수 있으니 실제 창에서 확인하세요."
  }
];

let _guideState = {
  q: "",
  cat: "전체",
  docId: GUIDE_DOCS[0].id
};


/* 261220-1953A: 가이드 도움함수·검색자리 모양 방어 */
function _guideEsc(v){ try{ return (typeof esc==='function')?esc(v):String(v==null?'':v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _guideEl(id){ try{ return (typeof el==='function')?el(id):null; }catch(e){ return null; } }
function _guideRender(){ try{ if(typeof render==='function')render(); }catch(e){} }
function _guideActVal(b){ try{ return (b&&b.dataset&&typeof b.dataset.act==='string')?b.dataset.act:''; }catch(e){ return ''; } }
function _guideEnsureState(){ if(!_guideState||typeof _guideState!=='object'||Array.isArray(_guideState)) _guideState={q:'',cat:'전체',docId:(GUIDE_DOCS[0]&&GUIDE_DOCS[0].id)||''}; return _guideState; }

function _guideFiltered() {
  _guideEnsureState();
  const q = String(_guideState.q || "").trim().toLowerCase();
  const cat = _guideState.cat || "전체";
  return GUIDE_DOCS.filter((d) => {
    if (cat !== "전체" && d.cat !== cat) return false;
    if (!q) return true;
    const hay = [
      d.cat, d.title, d.summary, d.note || "",
      (d.tags || []).join(" "),
      (d.sections || []).map((s) => [
        s.heading || "", s.body || "",
        (s.list || []).join(" "),
        s.table ? s.table.headers.join(" ") + " " + s.table.rows.map((r) => r.join(" ")).join(" ") : ""
      ].join(" ")).join(" ")
    ].join(" ").toLowerCase();
    return hay.includes(q);
  });
}

function _guideDocHtml(doc, idx, total, prevDoc, nextDoc) {
  const secHtml = (doc.sections || []).map((s) => {
    let html = `<div style="margin-top:12px"><div style="font-size:13.5px;font-weight:700;color:var(--acc);margin-bottom:6px">${_guideEsc(s.heading || "")}</div>`;
    if (s.body) html += `<div class="note" style="margin-top:0;color:var(--tx);font-size:13px">${_guideEsc(s.body)}</div>`;
    if (s.list && s.list.length) {
      html += `<ul style="margin:6px 0 0;padding-left:18px;font-size:13px;line-height:1.6;color:var(--tx)">` +
        s.list.map((item) => `<li style="margin-bottom:4px">${_guideEsc(item)}</li>`).join("") + `</ul>`;
    }
    if (s.table) {
      const ths = s.table.headers.map((h) => `<th>${_guideEsc(h)}</th>`).join("");
      const trs = s.table.rows.map((r) => `<tr>${r.map((c) => `<td>${_guideEsc(c)}</td>`).join("")}</tr>`).join("");
      html += `<div class="scroll" style="margin-top:6px"><table><tr>${ths}</tr>${trs}</table></div>`;
    }
    html += `</div>`;
    return html;
  }).join("");

  const tagsHtml = (doc.tags || []).map((t) => `<span class="tag">#${_guideEsc(t)}</span>`).join("");

  return `
  <div class="card" id="guideDocCard">
    <h2>${_guideEsc(doc.title)} <span class="tag ok">${_guideEsc(doc.cat)} · ${idx + 1}/${total}</span></h2>
    <div class="note" style="margin-top:0;margin-bottom:6px">${_guideEsc(doc.summary)}</div>
    <div style="margin-bottom:8px">${tagsHtml}</div>
    ${secHtml}
    ${doc.note ? `<div class="warn" style="margin-top:12px;margin-bottom:0">${_guideEsc(doc.note)}</div>` : ""}
    <div class="row" style="margin-top:12px;justify-content:space-between">
      <button class="btn sm ghost" data-act="guideGo:${prevDoc ? prevDoc.id : ""}" ${prevDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>◀ 이전${prevDoc ? ": " + _guideEsc(prevDoc.title.split("(")[0].trim()) : ""}</button>
      <button class="btn sm ghost" data-act="guideGo:${nextDoc ? nextDoc.id : ""}" ${nextDoc ? "" : "disabled style='opacity:.45;cursor:default'"}>다음${nextDoc ? ": " + _guideEsc(nextDoc.title.split("(")[0].trim()) : ""} ▶</button>
    </div>
  </div>`;
}

function renderGuide() {
  _guideEnsureState();
  const cats = ["전체", "기초·버전", "주문·자금", "VR·운용", "세금·실수"];
  const list = _guideFiltered();
  let curIdx = list.findIndex((d) => d.id === _guideState.docId);
  if (curIdx < 0 && list.length > 0) {
    curIdx = 0;
    _guideState.docId = list[0].id;
  }
  const curDoc = curIdx >= 0 ? list[curIdx] : null;
  const prevDoc = curIdx > 0 ? list[curIdx - 1] : null;
  const nextDoc = (curIdx >= 0 && curIdx < list.length - 1) ? list[curIdx + 1] : null;

  const catBtns = cats.map((c) =>
    `<button class="btn sm ${_guideState.cat === c ? "" : "ghost"}" data-act="guideCat:${c}">${_guideEsc(c)}</button>`
  ).join("");

  const tocHtml = list.length ? list.map((d, i) => {
    const active = curDoc && d.id === curDoc.id;
    return `<button class="btn sm ${active ? "" : "ghost"}" data-act="guideGo:${d.id}" style="text-align:left;width:100%;justify-content:flex-start;margin-bottom:5px;display:flex;gap:6px;align-items:center">
      <span class="tag ${active ? "ok" : ""}" style="margin-left:0">${_guideEsc(d.cat)}</span>
      <span>${_guideEsc(d.title)}</span>
    </button>`;
  }).join("") : `<div class="empty">검색어에 맞는 문서가 없어요. <button class="btn sm ghost" data-act="guideReset">전체 보기</button></div>`;

  return `
  <div class="card">
    <h2>무한매수 · VR 가이드 <span class="tag ok">우리말 정본 ${GUIDE_DOCS.length}편</span></h2>
    <div style="margin-bottom:8px">
      <label for="guideSearchInput">문서 검색 (키워드: V4.0, LOC, 별지점, 세금, 실수 등)</label>
      <div class="row">
        <input id="guideSearchInput" type="search" value="${_guideEsc(_guideState.q)}" placeholder="찾고 싶은 용어나 주제를 입력하세요" style="flex:1;min-width:180px" oninput="guideOnSearch(this.value)">
        <button class="btn sm ghost" data-act="openTour">5단계 처음 안내</button>
        ${_guideState.q || _guideState.cat !== "전체" ? `<button class="btn sm ghost" data-act="guideReset">초기화</button>` : ""}
      </div>
    </div>
    <div class="row" style="margin-bottom:10px">${catBtns}</div>
    <div class="note" style="margin-top:0;margin-bottom:8px">검색 결과 ${list.length}건 / 전체 ${GUIDE_DOCS.length}건</div>
    <div id="guideToc">${tocHtml}</div>
  </div>
  <div id="guideBody">${curDoc ? _guideDocHtml(curDoc, curIdx, list.length, prevDoc, nextDoc) : ""}</div>
  <div class="card">
    <h2>안내 <span class="hint">학습 참고용</span></h2>
    <div class="note">
      · 이 문서는 라오어 무한매수법·VR 5.0 원리 학습을 돕기 위해 쉬운 우리말로 다시 쓴 안내서예요.<br>
      · 특정 종목 매수·매도 추천이나 자동 주문 기능은 제공하지 않아요.
    </div>
    <div class="row" style="margin-top:8px">
      <button class="btn sm ghost" data-act="stab:columns">📚 레버리지 기초 칼럼 9편 보기</button>
    </div>
    <!-- 261219-F01: 구글드라이브 원본 시트 연결 -->
    <div class="row" style="margin-top:8px;flex-wrap:wrap;gap:6px">
      <a class="btn sm ghost" style="min-height:44px;display:inline-flex;align-items:center" href="https://docs.google.com/spreadsheets/d/1Rsm9Ant1bYrcTwciT9T3XHjr2dM832aK2STMs8oYRSc/edit?usp=drivesdk" target="_blank" rel="noopener">📈 VR 루나시트 원본 ↗</a>
      <a class="btn sm ghost" style="min-height:44px;display:inline-flex;align-items:center" href="https://docs.google.com/spreadsheets/d/1vZG5-Drk6D-N1X_5Ww8YvAkwzEa2WGe4t7rsZ9dZKtE/edit?usp=drivesdk" target="_blank" rel="noopener">무매법 통합 v1.2 원본 ↗</a>
      <a class="btn sm ghost" style="min-height:44px;display:inline-flex;align-items:center" href="https://docs.google.com/spreadsheets/d/1HrV93cNaFEBliEkAY1nSSSKdf_c5J0x1tdBnaly_u8Q/edit?usp=drivesdk" target="_blank" rel="noopener">배당 로드맵 Ver2.0 원본 ↗</a>
    </div>
  </div>`;
}

function guideOnSearch(val) {
  _guideEnsureState();
  _guideState.q = val;
  const list = _guideFiltered();
  if (list.length > 0 && !list.some((d) => d.id === _guideState.docId)) {
    _guideState.docId = list[0].id;
  }
  const v = _guideEl("view");
  if (v) {
    const pos = _guideEl("guideSearchInput") ? _guideEl("guideSearchInput").selectionStart : null;
    v.innerHTML = renderGuide();
    try{ if (typeof bindView === "function") bindView(); }catch(e){}
    const inp = _guideEl("guideSearchInput");
    if (inp) {
      try{ if(typeof inp.focus==="function") inp.focus(); }catch(e){}
      if (pos !== null && typeof inp.setSelectionRange === "function") {
        try { inp.setSelectionRange(pos, pos); } catch (_) {}
      }
    }
  }
}

if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") Object.assign(ACT, {
  guideCat: (b) => { /* 261221-1959C 모르는 가이드 분류·글값은 현재 화면 유지, 투자판단 아님 */
    const _cat = _guideActVal(b).startsWith("guideCat:") ? _guideActVal(b).slice(9).trim() : "";
    if (!["전체","기초·버전","주문·자금","VR·운용","세금·실수"].includes(_cat)) return;
    _guideEnsureState(); _guideState.cat = _cat;
    const list = _guideFiltered();
    if (list.length > 0 && !list.some((d) => d.id === _guideState.docId)) {
      _guideState.docId = list[0].id;
    }
    _guideRender();
  },
  guideGo: (b) => {
    const id = _guideActVal(b).startsWith("guideGo:") ? _guideActVal(b).slice(8).trim() : "";
    if (!id || !(Array.isArray(GUIDE_DOCS) && GUIDE_DOCS.some((d) => d && d.id === id))) return;
    _guideState.docId = id;
    _guideRender();
    const card = _guideEl("guideDocCard");
    if (card && typeof card.scrollIntoView === "function") {
      card.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  },
  guideReset: () => {
    _guideEnsureState();
    _guideState.q = "";
    _guideState.cat = "전체";
    _guideState.docId = (GUIDE_DOCS[0]&&GUIDE_DOCS[0].id)||"";
    _guideRender();
  }
});
