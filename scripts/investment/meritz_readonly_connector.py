#!/usr/bin/env python3
"""
Meritz Securities Open API Read-Only Connector
- 안전 원칙: 조회(Read-Only) 전용이며, 주문·취소·정정 등 금융 거래 로직을 일체 포함하지 않습니다.
- 계좌 잔고(예수금) 및 해외주식(TQQQ, SOXL 등) 보유 현황을 안전하게 수집합니다.
"""

import os
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger("meritz_connector")

ENV_PATH = Path("/home/fred9303/.hermes/runtime/config/meritz_openapi.env")


class MeritzReadOnlyConnector:
    def __init__(self, env_path: Path = ENV_PATH):
        self.env_path = env_path
        self.config = self._load_config()

    def _load_config(self) -> Dict[str, str]:
        config = {
            "base_url": "https://openapi.imeritz.com",
            "app_key": "",
            "app_secret": "",
            "account_no": "",
            "product_code": "01",
            "is_simulation": "false"
        }
        if self.env_path.exists():
            with open(self.env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        k = k.strip()
                        v = v.strip()
                        if k == "MERITZ_API_BASE_URL": config["base_url"] = v
                        elif k == "MERITZ_APP_KEY": config["app_key"] = v
                        elif k == "MERITZ_APP_SECRET": config["app_secret"] = v
                        elif k == "MERITZ_ACCOUNT_NO": config["account_no"] = v
                        elif k == "MERITZ_ACCOUNT_PRODUCT_CODE": config["product_code"] = v
                        elif k == "MERITZ_IS_SIMULATION": config["is_simulation"] = v.lower()
        return config

    def is_configured(self) -> bool:
        """API 연동에 필요한 필수 키가 모두 설정되어 있는지 확인"""
        return bool(self.config["app_key"] and self.config["app_secret"] and self.config["account_no"])

    def get_account_status(self) -> Dict[str, Any]:
        """
        계좌 연결 상태 및 샘플/실제 데이터 인터페이스 규격 반환
        """
        if not self.is_configured():
            return {
                "configured": False,
                "status": "KEY_REQUIRED",
                "message": "메리츠증권 Open API 인증키가 설정되지 않았습니다.",
                "balance_available": False,
                "balance_status": "KEY_REQUIRED",
                "cash": {"usd": 0.0, "krw": 0.0},
                "holdings": []
            }

        # 키가 설정된 경우 실제 토큰 발급 및 잔고 조회 엔드포인트 호출 (추후 연동)
        return {
            "configured": True,
            "status": "READY",
            "message": "메리츠증권 계좌 조회 준비 완료",
            # 인증정보 존재와 실제 잔고 수신은 다르다. 현재 이 커넥터는
            # 조회 호출을 수행하지 않으므로 빈 값을 계좌 잔고로 쓰지 않는다.
            "balance_available": False,
            "balance_status": "NOT_IMPLEMENTED",
            "account_no_masked": f"{self.config['account_no'][:4]}****" if self.config['account_no'] else "",
            "cash": {"usd": 0.0, "krw": 0.0},
            "holdings": []
        }


if __name__ == "__main__":
    connector = MeritzReadOnlyConnector()
    print("Configured:", connector.is_configured())
    print("Status:", json.dumps(connector.get_account_status(), ensure_ascii=False, indent=2))
