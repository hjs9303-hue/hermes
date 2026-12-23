#!/usr/bin/env python3
"""
Brokerage Read-Only Unified Interface & Connectors (KIS / Meritz)
- 안전 원칙: 조회(Read-Only) 전용이며, 주문·취소·정정 등 금융 거래 로직을 일체 포함하지 않습니다.
- 증권사 Open API(한국투자증권 KIS, 메리츠증권 등)를 통해 계좌 잔고(달러/원화) 및 해외주식(TQQQ, SOXL) 보유 현황을 안전하게 조회합니다.
"""

import os
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger("brokerage_connector")

KIS_ENV_PATH = Path("/home/fred9303/.hermes/runtime/config/kis_openapi.env")
MERITZ_ENV_PATH = Path("/home/fred9303/.hermes/runtime/config/meritz_openapi.env")


class KisReadOnlyConnector:
    """한국투자증권(KIS) Open API 조회 전용 커넥터"""
    def __init__(self, env_path: Path = KIS_ENV_PATH):
        self.env_path = env_path
        self.config = self._load_config()

    def _load_config(self) -> Dict[str, str]:
        config = {
            "base_url": "https://openapi.koreainvestment.com:9443",
            "app_key": "",
            "app_secret": "",
            "account_no": "",
            "account_code": "01",
            "is_simulation": "false"
        }
        if self.env_path.exists():
            with open(self.env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        k, v = k.strip(), v.strip()
                        if k == "KIS_API_BASE_URL": config["base_url"] = v
                        elif k == "KIS_APP_KEY": config["app_key"] = v
                        elif k == "KIS_APP_SECRET": config["app_secret"] = v
                        elif k == "KIS_ACCOUNT_NO": config["account_no"] = v
                        elif k == "KIS_ACCOUNT_CODE": config["account_code"] = v
                        elif k == "KIS_IS_SIMULATION": config["is_simulation"] = v.lower()
        return config

    def is_configured(self) -> bool:
        return bool(self.config["app_key"] and self.config["app_secret"] and self.config["account_no"])

    def get_account_status(self) -> Dict[str, Any]:
        if not self.is_configured():
            return {
                "broker": "KIS (한국투자증권)",
                "configured": False,
                "status": "KEY_REQUIRED",
                "message": "한국투자증권 Open API 인증키가 설정되지 않았습니다.",
                "balance_available": False,
                "balance_status": "KEY_REQUIRED",
                "account_no_masked": "",
                "cash": {"usd": 0.0, "krw": 0.0},
                "holdings": []
            }

        masked_acc = f"{self.config['account_no'][:4]}****" if len(self.config['account_no']) >= 4 else "계좌등록됨"
        return {
            "broker": "KIS (한국투자증권)",
            "configured": True,
            "status": "READY",
            "message": "한국투자증권 계좌 조회 준비 완료",
            # 이 커넥터는 아직 잔고 조회 요청을 구현하지 않았다. 0달러·빈
            # 보유 목록을 실제 계좌 결과로 오인하지 않도록 명시한다.
            "balance_available": False,
            "balance_status": "NOT_IMPLEMENTED",
            "account_no_masked": masked_acc,
            "cash": {"usd": 0.0, "krw": 0.0},
            "holdings": []
        }


def get_active_broker_status(preferred_broker: str = "auto") -> Dict[str, Any]:
    """
    설정된 증권사(KIS 또는 메리츠)를 자동으로 감지하거나 지정된 증권사 상태를 반환합니다.
    """
    kis = KisReadOnlyConnector()
    if kis.is_configured() or preferred_broker == "kis":
        return kis.get_account_status()

    # 메리츠 확인
    from scripts.investment.meritz_readonly_connector import MeritzReadOnlyConnector
    meritz = MeritzReadOnlyConnector()
    if meritz.is_configured() or preferred_broker == "meritz":
        st = meritz.get_account_status()
        st["broker"] = "Meritz (메리츠증권)"
        return st

    # 둘 다 미설정이면 기본 KIS 규격 반환
    return kis.get_account_status()


if __name__ == "__main__":
    st = get_active_broker_status()
    print("Active Broker Status:", json.dumps(st, ensure_ascii=False, indent=2))
