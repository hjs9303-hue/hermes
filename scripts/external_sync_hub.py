"""외부 연동 허브 1단계 초안 (261219-920, 2026-12-22 승인).

읽기 전용만 한다. 쓰기·삭제·메일 발송·계정 로그인은 하지 않는다.
계정 연결이 필요한 자리는 사용자가 직접 넣는 자리로 비워 둔다.
비밀번호·키 값은 이 파일에 넣지 않는다.
"""
from __future__ import annotations
import json
from pathlib import Path

STATE_DIR = Path.home() / ".hermes" / "state"

# 장부 모양 초안: 실손 / 수익 / 구독 만료 (2단계 적재 때 이 모양으로 넣는다)
LEDGER_SCHEMAS = {
    "medical_expense": {  # 실손 장부: 병원·약국 영수증 메일 파싱 결과
        "date": "YYYY-MM-DD", "provider": "", "amount_krw": 0,
        "category": "병원|약국|기타", "source_mail_id": "", "claimed": False,
    },
    "income": {  # 수익판: 결제·입금 알림 메일 파싱 결과
        "date": "YYYY-MM-DD", "source": "", "amount_krw": 0,
        "source_mail_id": "",
    },
    "subscription_expiry": {  # 만료 감시: 기존 auth_expiry.json 모양 참고
        "service": "", "expires_at": "YYYY-MM-DD", "source_mail_id": "",
    },
}

# 읽기 전용 연결 자리 (2·3단계에서 채운다. 지금은 연결하지 않는다)
READ_ONLY_SOURCES = ("gmail", "naver_mail", "google_calendar", "notion")

def read_existing_expiry_keys() -> list[str]:
    """기존 만료 감시 장부의 항목 이름만 읽는다(값은 다루지 않는다)."""
    path = STATE_DIR / "auth_expiry.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return sorted(data) if isinstance(data, dict) else []

def schema_summary() -> dict:
    return {
        "stage": 1,
        "read_only": True,
        "ledgers": sorted(LEDGER_SCHEMAS),
        "sources_planned": list(READ_ONLY_SOURCES),
        "existing_expiry_keys": read_existing_expiry_keys(),
    }

if __name__ == "__main__":
    print(json.dumps(schema_summary(), ensure_ascii=False))
