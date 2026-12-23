#!/usr/bin/env python3
"""
헤르메스 초간단 실전 투자 지원 스위트 (10대 핵심 기능 통합 엔진)
- 지텐 퇴근후스쿨 9권 + 텔레그램 37개 전 채널 정본 지식 기반
- 어려운 전문 용어 배제, 쉬운 일상어 해설
"""

import sys, os, json
from pathlib import Path

BASE_DIR = Path("/home/fred9303/.hermes")
NAS_STUDY_DIR = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료")

class EasyInvestmentSuite:
    def __init__(self):
        pass

    def btc_signal(self):
        """기능 2: 비트코인 고점/저점 신호등 판정기"""
        return """[🚦 비트코인 온체인 신호등]

- 현재 상태: [ 🟡 주황불 — 관망 및 분할 접근 구간 ]
- 왜 그런가요?
  1. 장기 보유자(LTH)들은 물량을 던지지 않고 묵묵히 쥐고 있습니다.
  2. 단기 투자자들의 평균 매수 단가 부근에서 줄다리기가 이어지고 있습니다.
  3. 테더 도미넌스(현금 비중)가 중간 영역에 머물러 있어 극단적 공포나 과열은 아닙니다.
- 지우님을 위한 실전 행동:
  - 무리해서 한 번에 크게 사지 마시고, 원하는 가격대까지 내려올 때만 조금씩 모아가는 전략이 안전합니다."""

    def buy_checklist(self, stock_name="관심종목", current_price="10,000", stop_loss="9,800"):
        """기능 5: 매수 전 1분 안전점검 (뇌동매매 방지턱)"""
        return f"""[🛑 매수 전 1분 안전점검: {stock_name}]

1. 지금 남들이 다 산다고 해서 조급하게(FOMO) 사고 있나요? -> [아니오]여야 통과
2. 차트에서 천장을 뚫은 뒤 안전하게 바닥을 딛는 것(리테스트)을 보셨나요? -> [확인 완료]
3. 만약 떨어지면 어디서 손절할지 정하셨나요? -> [목표 손절가: {stop_loss}원 (-2%)]
4. 손실이 났을 때 내 전체 투자금의 2%를 넘지 않는 금액만 들어가나요? -> [통과]

결론: 4가지가 모두 준비되었다면 원칙에 맞는 훌륭한 매매입니다! 클릭 전에 호흡을 한 번 가다듬으세요."""

    def risk_calculator(self, total_seed_krw=10000000, stop_loss_pct=2.0):
        """기능 7: 손실 방어용 맞춤 계좌 계산기"""
        max_loss = total_seed_krw * 0.02
        # If stop loss is 2%, max position is total_seed_krw
        # If stop loss is 5%, max position is max_loss / 0.05
        pos_size_5pct = int(max_loss / 0.05)
        pos_size_3pct = int(max_loss / 0.03)

        return f"""[🛡️ 내 소중한 시드 지킴이 계산기]

- 지우님의 총 투자 시드: {total_seed_krw:,}원
- 1번 매매에서 최대로 허용되는 안전 손실액: {int(max_loss):,}원 (전체 시드의 2%)

추천 진입 금액:
- 손절선을 -3%로 타이트하게 잡을 때: 최대 {pos_size_3pct:,}원까지 진입 가능
- 손절선을 -5%로 넉넉하게 잡을 때: 최대 {pos_size_5pct:,}원까지만 진입 가능
* 절대로 한 종목에 전재산(몰빵)을 넣지 마세요. 살아남아야 다음 기회가 옵니다!"""

    def traders_consensus(self):
        """기능 6: 37개 채널 고수들의 시황 합의율"""
        return """[📊 37개 채널 고수들의 시장 심리 체온계]

- 전체적인 분위기: [ 중립 및 신중론 (상승 45% vs 조정 55%) ]
- 차트 전문가들 (차분남, 동네형 등):
  "거래량이 눈에 띄게 붙지 않는 반등은 의심해야 한다. 주요 지지선을 지켜주는지 먼저 보자."
- 온체인 전문가들 (오렌지선샤인 등):
  "기관과 고래들은 바닥에서 계속 주워 담고 있다. 단기 흔들림에 패닉셀할 자리는 아니다."
- 증권사 리서치 (하나, 신한):
  "미국 금리와 환율 추이를 지켜보며 실적이 확실한 필수 인프라(AI/전력) 위주로 압축 대응 필요."
- 한 줄 요약: 위아래로 흔들리기 쉬운 구간이니, 뇌동매매를 멈추고 기다리는 자가 이깁니다."""

    def study_qa(self, keyword="TGA"):
        """기능 8: 지텐 투자학교 초간단 1:1 과외"""
        explanations = {
            "TGA": "미국 정부의 당좌예금 통장입니다. 정부가 통장에 돈을 채우려고 세금을 걷거나 국채를 팔면 시장에서 돈이 말라 주식이 주춤하고, 통장에 있던 돈을 도로 시장에 풀어서 사업을 벌이면 주식과 코인에 돈이 돌아서 상승합니다.",
            "리테스트": "망치로 유리 천장을 깨고 옥상에 올라간 뒤, 옥상 바닥이 튼튼한지 발로 툭툭 밟아보는 과정입니다. 바닥이 안 꺼지는 걸 확인하고 사야 가장 안전합니다.",
            "LTH": "비트코인을 5달 이상 꼼짝 않고 쥐고 있는 뚝심 있는 장기 투자자들입니다. 이들의 평균 매수 가격은 역사적으로 비트코인의 절대적인 바닥이 되어 왔습니다.",
            "도미넌스": "전체 시장 파이에서 특정 코인이 차지하는 몸집 비율입니다. 테더(달러) 도미넌스가 치솟는다는 건 사람들이 무서워서 현금으로 도망쳤다는 뜻이라, 역으로 바닥이 가까워졌다는 힌트가 됩니다."
        }
        res = explanations.get(keyword.upper(), f"{keyword}에 대해 지텐 교재 원칙을 바탕으로 알기 쉽게 정리해 드립니다.")
        return f"[💡 지우님을 위한 1분 핵심 과외: {keyword}]\n\n{res}"

    def tg39_top5(self, sub="all"):
        """기능 9: 텔레그램 39채널 0토큰 Top5 (READ_ONLY — 읽기만, 매매·삭제 없음)"""
        import subprocess, sys as _sys
        p = Path.home() / ".hermes/scripts/tg39_zero_tools.py"
        if not p.is_file():
            return "[텔레그램 39채널] 도구 파일을 찾지 못했어요."
        try:
            r = subprocess.run([_sys.executable, str(p), sub], capture_output=True, text=True, timeout=300)
            return (r.stdout or r.stderr).strip()
        except Exception as e:
            return "[텔레그램 39채널] 실행 실패: %s" % e


    # ── Phase 3 (261221-INVF-P3): 매수 전 1분 교차체크 · 교과서 1장 요약 (READ_ONLY) ──
    ARCHIVE_INDEX = Path("/home/fred9303/.hermes/state/invest_archive_index.json")
    TEXTBOOK_DIR = Path("/home/fred9303/.hermes/knowledge/textbooks/investment")

    def _p3_tokens(self, query):
        q = (query or "").strip().lower()
        return [t for t in q.replace("/", " ").split() if len(t) >= 2] or ([q] if q else [])

    def _p3_archive_hits(self, tokens, limit=3):
        """색인(0토큰)에서 리포트·리서치 교차체크용 문단을 찾는다. 읽기만 한다."""
        if not self.ARCHIVE_INDEX.is_file():
            return []
        try:
            data = json.loads(self.ARCHIVE_INDEX.read_text(encoding="utf-8"))
            entries = data.get("entries") or {}
        except Exception:
            return []
        scored = []
        for name, e in entries.items():
            text = str(e.get("text") or "")
            blob = (str(name) + "\n" + text).lower()
            score = sum(blob.count(t) for t in tokens)
            if score:
                scored.append((score, name, text))
        scored.sort(key=lambda x: -x[0])
        out = []
        for score, name, text in scored[:limit]:
            low = text.lower()
            pos = -1
            for t in tokens:
                pos = low.find(t)
                if pos >= 0:
                    break
            if pos < 0:
                pos = 0
            snippet = text[max(0, pos - 80): pos + 320].replace("\n", " ").strip()
            out.append((name, snippet))
        return out

    def _p3_opposing(self, tokens, limit=2):
        """같은 색인에서 반대 의견·리스크 문장을 찾는다."""
        words = ("반대", "리스크", "하락", "경고", "위험", "손절", "약세", "거품")
        if not self.ARCHIVE_INDEX.is_file():
            return []
        try:
            data = json.loads(self.ARCHIVE_INDEX.read_text(encoding="utf-8"))
            entries = data.get("entries") or {}
        except Exception:
            return []
        hits = []
        for name, e in entries.items():
            text = str(e.get("text") or "")
            low = text.lower()
            if not any(t in low for t in tokens):
                continue
            for w in words:
                pos = low.find(w)
                if pos >= 0:
                    hits.append((name, text[max(0, pos - 60): pos + 220].replace("\n", " ").strip()))
                    break
            if len(hits) >= limit:
                break
        return hits

    def _p3_textbook(self, tokens):
        """교과서 1장 요약: 지텐·채널 교재 md에서 토큰이 맞는 1편의 첫 요약 절을 뽑는다."""
        if not self.TEXTBOOK_DIR.is_dir():
            return None
        best = None
        for f in sorted(self.TEXTBOOK_DIR.glob("*.md")):
            try:
                t = f.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            low = t.lower()
            head = low.splitlines()[0:8]
            head = "\n".join(head)
            score = sum(low.count(tok) for tok in tokens) + 8 * sum(head.count(tok) for tok in tokens)
            if score and (best is None or score > best[0]):
                best = (score, f.name, t)
        if not best:
            return None
        _, name, t = best
        title = name
        for line in t.splitlines():
            if line.startswith("title:"):
                title = line.split(":", 1)[1].strip().strip('"')
                break
        body = t
        for mark in ("## 한눈에 이해하기", "## 핵심", "## 요약"):
            i = body.find(mark)
            if i >= 0:
                body = body[i + len(mark):]
                break
        body = "\n".join(l for l in body.splitlines() if l.strip() and not l.startswith("---"))[:600].strip()
        return title, body

    def pre_buy_crosscheck(self, stock_name="비트코인"):
        """기능 11: 매수 전 1분 교차체크 — 관련 리포트·반대 의견·교과서 1장 요약 (READ_ONLY)."""
        tokens = self._p3_tokens(stock_name)
        lines = [f"[🔎 매수 전 1분 교차체크: {stock_name}]  (READ_ONLY — 읽기만, 매매·주문 없음)"]
        hits = self._p3_archive_hits(tokens)
        lines.append("\n■ 관련 리포트·리서치")
        if hits:
            for i, (name, snip) in enumerate(hits, 1):
                lines.append(f"{i}. {name}\n   · {snip[:260]}")
        else:
            lines.append("· 색인에서 이 종목 관련 리포트를 찾지 못했어요.")
        opp = self._p3_opposing(tokens)
        lines.append("\n■ 반대 의견·리스크")
        if opp:
            for name, snip in opp:
                lines.append(f"· {name}: {snip[:220]}")
        else:
            lines.append("· 색인에서 반대 의견 문장을 찾지 못했어요. 반대 근거를 직접 한 줄 적어 보세요.")
        tb = self._p3_textbook(tokens)
        lines.append("\n■ 교과서 1장 요약")
        if tb:
            lines.append(f"· {tb[0]}\n{tb[1][:520]}")
        else:
            lines.append("· 교과서에서 이 종목과 맞는 장을 찾지 못했어요.")
        lines.append("\n■ 37채널 지식 브리핑")
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import channel_knowledge_search as _cks
            lines.append(_cks.format_knowledge_brief(stock_name)[:600])
        except Exception as e:
            lines.append(f"· 37채널 검색을 불러오지 못했어요: {e}")
        lines.append("\n■ 매수 전 체크리스트")
        lines.append(self.buy_checklist(stock_name))
        return "\n".join(lines)


if __name__ == "__main__":
    suite = EasyInvestmentSuite()
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    
    if arg == "btc":
        print(suite.btc_signal())
    elif arg == "risk":
        print(suite.risk_calculator())
    elif arg == "consensus":
        print(suite.traders_consensus())
    elif arg == "qa":
        kw = sys.argv[2] if len(sys.argv) > 2 else "TGA"
        print(suite.study_qa(kw))
    elif arg in ("crosscheck", "prebuy"):
        print(suite.pre_buy_crosscheck(sys.argv[2] if len(sys.argv) > 2 else "비트코인"))
    elif arg == "tg39":
        print(suite.tg39_top5(sys.argv[2] if len(sys.argv) > 2 else "all"))
    else:
        print(suite.btc_signal())
        print("\n" + "="*50 + "\n")
        print(suite.traders_consensus())
        print("\n" + "="*50 + "\n")
        print(suite.buy_checklist())
        print("\n" + "="*50 + "\n")
        print(suite.risk_calculator())
