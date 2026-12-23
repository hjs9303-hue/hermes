# 아침 투자 리포트 스크립트 패턴

이 문서는 `morning_investment_report.py` 형태의 아침 투자 리포트 스크립트를 만들 때 참조한다.

## 검증된 위치 규칙
- `cronjob create`의 `script` 필드는 `~/.hermes/scripts/` 내부 상대 경로만 허용한다.
- `~/.hermes/scripts/investment/` 하위에 둔 스크립트는 절대 경로로 참조할 수 없으므로, 반드시 `~/.hermes/scripts/` 최상위로 복사한 뒤 등록한다.

## 검증된 Telegram 발송 패턴
```python
from scripts.telegram_sender import send_message
send_message(report_text)
```

## 검증된 리포트 구조
1. 시장 한눈에 보기 (지수 + 거시 1줄)
2. 비트코인 / 이더리움
3. 나스닥·S&P500 + 관심종목
4. 거시환경 (금리·DXY·원유·금)
5. 주요 뉴스와 시장 영향
6. 오늘 예정된 이벤트
7. 오늘 주목할 가격·지표
8. 위험요인
9. 오늘의 핵심 판단 (3줄 이내)

## 검증된 데이터 소스
- yfinance: `BTC-USD`, `ETH-USD`, `^IXIC`, `^GSPC`, `DJIA`, `^TNX`, `DX-Y.NYB`, `CL=F`, `GC=F`, 관심종목 심볼
- 경제 캘린더·뉴스는 아직 미연동. "미확인"으로 표시하고 추측 금지.

## 검증된 크론 등록
- schedule: `0 9 * * 1-5`
- deliver: `origin`
- script: `morning_investment_report.py` (상대 경로)
- prompt: 아침 투자 리포트 생성 및 Telegram 전달 지시
