#!/usr/bin/env python3
"""
투자 파이프라인 정본 경로 SSOT.
경로 변경은 이 파일 하나만 수정한다.
"""
from __future__ import annotations

from pathlib import Path

NAS_ROOT = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료")
CHANNEL_ROOT = NAS_ROOT / "텔레그램 채널 자료"

CHANNEL_CANONICAL: dict[str, dict] = {
    "01": {"name": "Nothing coin", "dir": CHANNEL_ROOT / "Nothing coin", "html": CHANNEL_ROOT / "Nothing coin" / "messages.html"},
    "02": {"name": "Polaristimes", "dir": CHANNEL_ROOT / "Polaristimes", "html": CHANNEL_ROOT / "Polaristimes" / "messages.html"},
    "03": {"name": "Stock Trip", "dir": CHANNEL_ROOT / "Stock Trip", "html": CHANNEL_ROOT / "Stock Trip" / "messages.html"},
    "04": {"name": "TRENDSETTER GLOBAL", "dir": CHANNEL_ROOT / "TRENDSETTER GLOBAL", "html": CHANNEL_ROOT / "TRENDSETTER GLOBAL" / "messages.html"},
    "05": {"name": "[신한 리서치본부] 인터넷게임", "dir": CHANNEL_ROOT / "[신한 리서치본부] 인터넷게임", "html": CHANNEL_ROOT / "[신한 리서치본부] 인터넷게임" / "messages.html"},
    "06": {"name": "[하나 이준호] AI디지털자산인터넷게임", "dir": CHANNEL_ROOT / "[하나 이준호] AI디지털자산인터넷게임", "html": CHANNEL_ROOT / "[하나 이준호] AI디지털자산인터넷게임" / "messages.html"},
    "07": {"name": "골든포뮬러", "dir": CHANNEL_ROOT / "골든포뮬러", "html": CHANNEL_ROOT / "골든포뮬러" / "messages.html"},
    "08": {"name": "기술적 분석으로 보는 주식시장", "dir": CHANNEL_ROOT / "기술적 분석으로 보는 주식시장", "html": CHANNEL_ROOT / "기술적 분석으로 보는 주식시장" / "messages.html"},
    "09": {"name": "딘스티커 Dean's Ticker", "dir": CHANNEL_ROOT / "딘스티커 Dean's Ticker", "html": CHANNEL_ROOT / "딘스티커 Dean's Ticker" / "messages.html"},
    "10": {"name": "머니서퍼🏄🏻‍♂️ 가장빠른 주식뉴스📈", "dir": CHANNEL_ROOT / "머니서퍼🏄🏻‍♂️ 가장빠른 주식뉴스📈", "html": CHANNEL_ROOT / "머니서퍼🏄🏻‍♂️ 가장빠른 주식뉴스📈" / "messages.html"},
    "11": {"name": "미국 주식 인사이더 🇺🇸 (US Stocks Insider)", "dir": CHANNEL_ROOT / "미국 주식 인사이더 🇺🇸 (US Stocks Insider)", "html": CHANNEL_ROOT / "미국 주식 인사이더 🇺🇸 (US Stocks Insider)" / "messages.html"},
    "12": {"name": "바른투자", "dir": CHANNEL_ROOT / "바른투자", "html": CHANNEL_ROOT / "바른투자" / "messages.html"},
    "13": {"name": "불스해적단", "dir": CHANNEL_ROOT / "불스해적단", "html": CHANNEL_ROOT / "불스해적단" / "messages.html"},
    "14": {"name": "세계 시총 1위 정보 모음 채널", "dir": CHANNEL_ROOT / "세계 시총 1위 정보 모음 채널", "html": CHANNEL_ROOT / "세계 시총 1위 정보 모음 채널" / "messages.html"},
    "15": {"name": "야자반", "dir": CHANNEL_ROOT / "야자반", "html": CHANNEL_ROOT / "야자반" / "messages.html"},
    "16": {"name": "여의도 주식맛집", "dir": CHANNEL_ROOT / "여의도 주식맛집", "html": CHANNEL_ROOT / "여의도 주식맛집" / "messages.html"},
    "17": {"name": "오렌지 선샤인(비트코인)", "dir": CHANNEL_ROOT / "오렌지 선샤인(비트코인)", "html": CHANNEL_ROOT / "오렌지 선샤인(비트코인)" / "messages.html"},
    "18": {"name": "원금만 돌려줘 시즌 1", "dir": CHANNEL_ROOT / "원금만 돌려줘 시즌 1", "html": CHANNEL_ROOT / "원금만 돌려줘 시즌 1" / "messages.html"},
    "19": {"name": "자산제곱 텔레그램", "dir": CHANNEL_ROOT / "자산제곱 텔레그램", "html": CHANNEL_ROOT / "자산제곱 텔레그램" / "messages.html"},
    "20": {"name": "절대수익의 법칙", "dir": CHANNEL_ROOT / "절대수익의 법칙", "html": CHANNEL_ROOT / "절대수익의 법칙" / "messages.html"},
    "21": {"name": "정시우&상승종목", "dir": CHANNEL_ROOT / "정시우&상승종목", "html": CHANNEL_ROOT / "정시우&상승종목" / "messages.html"},
    "22": {"name": "차분남 개인매매", "dir": CHANNEL_ROOT / "차분남 개인매매", "html": CHANNEL_ROOT / "차분남 개인매매" / "messages.html"},
    "23": {"name": "차분남 개인매매 관점 공유방(2026)", "dir": CHANNEL_ROOT / "차분남 개인매매 관점 공유방(2026)", "html": CHANNEL_ROOT / "차분남 개인매매 관점 공유방(2026)" / "messages.html"},
    "24": {"name": "차분남(차트분석하는남자)", "dir": CHANNEL_ROOT / "차분남(차트분석하는남자)", "html": CHANNEL_ROOT / "차분남(차트분석하는남자)" / "messages.html"},
    "25": {"name": "차트 플레이어 코인분석", "dir": CHANNEL_ROOT / "차트 플레이어 코인분석", "html": CHANNEL_ROOT / "차트 플레이어 코인분석" / "messages.html"},
    "26": {"name": "차트쟁이 삼촌의 투자일기", "dir": CHANNEL_ROOT / "차트쟁이 삼촌의 투자일기", "html": CHANNEL_ROOT / "차트쟁이 삼촌의 투자일기" / "messages.html"},
    "27": {"name": "차트쟁이 삼촌의 투자일기 Chat", "dir": CHANNEL_ROOT / "차트쟁이 삼촌의 투자일기 Chat", "html": CHANNEL_ROOT / "차트쟁이 삼촌의 투자일기 Chat" / "messages.html"},
    "28": {"name": "퀀텀 알고리즘", "dir": CHANNEL_ROOT / "퀀텀 알고리즘", "html": CHANNEL_ROOT / "퀀텀 알고리즘" / "messages.html"},
    "29": {"name": "클레어 덱스", "dir": CHANNEL_ROOT / "클레어 덱스", "html": CHANNEL_ROOT / "클레어 덱스" / "messages.html"},
    "30": {"name": "타점읽어주는 여자", "dir": CHANNEL_ROOT / "타점읽어주는 여자", "html": CHANNEL_ROOT / "타점읽어주는 여자" / "messages.html"},
    "31": {"name": "텐랩", "dir": CHANNEL_ROOT / "텐랩", "html": CHANNEL_ROOT / "텐랩" / "messages.html"},
    "32": {"name": "해탈(解脫)투자클럽", "dir": CHANNEL_ROOT / "해탈(解脫)투자클럽", "html": CHANNEL_ROOT / "해탈(解脫)투자클럽" / "messages.html"},
}


def get_channel_html(channel_id: str) -> Path | None:
    entry = CHANNEL_CANONICAL.get(channel_id)
    return Path(entry["html"]) if entry else None


def get_channel_dir(channel_id: str) -> Path | None:
    entry = CHANNEL_CANONICAL.get(channel_id)
    return Path(entry["dir"]) if entry else None


def get_nas_root() -> Path:
    return NAS_ROOT


def list_channels() -> list[dict]:
    return [
        {"id": k, "name": v["name"], "dir": v["dir"], "html": v["html"]}
        for k, v in sorted(CHANNEL_CANONICAL.items())
    ]


def channel_ids() -> list[str]:
    return sorted(CHANNEL_CANONICAL.keys())
