import json
from pathlib import Path
from typing import List, Dict, Any

WATCH_FILE = Path("/home/fred9303/.hermes/data/chart_watch_list.json")
WATCH_FILE.parent.mkdir(exist_ok=True, parents=True)

def get_watch_list() -> Dict[str, Any]:
    """감시 중인 종목 리스트를 가져온다."""
    if not WATCH_FILE.exists():
        return {}
    try:
        with open(WATCH_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def add_watch_ticker(ticker: str, rsi_low: float = 30.0, rsi_high: float = 70.0) -> Dict[str, Any]:
    """종목을 감시 리스트에 추가한다."""
    data = get_watch_list()
    data[ticker] = {
        "rsi_low": rsi_low,
        "rsi_high": rsi_high,
        "last_alert": None,
        "status": "active"
    }
    with open(WATCH_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    return data.get(ticker, {})

def remove_watch_ticker(ticker: str) -> bool:
    """종목을 감시 리스트에서 제거한다."""
    data = get_watch_list()
    if ticker in data:
        del data[ticker]
        with open(WATCH_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return True
    return False
