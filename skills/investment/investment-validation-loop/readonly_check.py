#!/usr/bin/env python3
"""투자 READ_ONLY 검문: 실거래 주문 경로 패턴 차단 (0토큰)."""
import re, sys
PATTERNS = [r"place_order", r"submit_order", r"create_order", r"/orders\b.*\bPOST",
            r"POST[^\n]*/orders\b", r"buy_stock\s*\(", r"sell_stock\s*\(",
            r"실거래\s*주문\s*(실행|전송|접수)", r"주문\s*API\s*호출"]
def check(text):
    return [p for p in PATTERNS if re.search(p, text, re.I)]
if __name__ == "__main__":
    paths = [a for a in sys.argv[1:] if not a.startswith("--")]
    text = open(paths[0], encoding="utf-8", errors="ignore").read() if paths else sys.stdin.read()
    hits = check(text)
    if hits: print("주문 경로 패턴 차단:", ", ".join(hits))
    print("OK READ_ONLY" if not hits else "FAIL")
    sys.exit(0 if not hits else 1)
