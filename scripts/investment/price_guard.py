# -*- coding: utf-8 -*-
"""price_guard.py — 261221-INV-DATA-GUARD (Wave 1)

수정주가 분할/조정 갭 감지 + 미래참조 없는 스윙 확정 유틸.
READ_ONLY: 파일 쓰기·네트워크·주문 없음. 입력만으로 계산한다.
DATA_GUARD_V1=0 이면 가드가 즉시 비활성(OK 반환 / 빈 목록).
정본 설계: ~/.hermes/data/gemini_replies/REPLY_ASK_2026-12-21_투자앱방향_차트구현_스킬확보_학습교재_상세자문.md §2-2 ①③
"""
from __future__ import annotations

import os
from typing import Any

READ_ONLY = True


def _flag_on() -> bool:
    return os.environ.get("DATA_GUARD_V1", "1").strip() != "0"


def guard_split_or_adj_jump(prev_close: float, new_open: float, new_close: float, sym: str) -> str:
    """증분 적재 직전 전일 종가 대비 비정상 갭(액면분할/수정주가 불일치) 감지.

    일반 장 변동폭을 넘는 45% 이상 급락(ratio<=0.55) 또는 85% 이상 급등(ratio>=1.85)은
    분할·수정주가 불일치로 본다. 정책: prices.db 는 수정주가 단일 정본, NEED_FULL_ADJ_REFRESH 면
    증분 append 를 중단하고 해당 종목 전체 일봉을 원자적 재적재(.bak 선행).
    """
    if not _flag_on():
        return "OK"
    try:
        pc = float(prev_close)
        no = float(new_open)
    except (TypeError, ValueError):
        return "OK"  # 값이 없으면 판단하지 않는다(깨진 값으로 차단하지 않음)
    if pc <= 0 or no <= 0:
        return "OK"
    ratio = no / pc
    if ratio <= 0.55 or ratio >= 1.85:
        return "NEED_FULL_ADJ_REFRESH:%s:ratio=%.4f" % (sym, ratio)
    return "OK"


def find_swings_no_lookahead(bars: list[dict], left: int = 3, right: int = 3) -> list[dict]:
    """프랙탈 스윙을 '확정 시점'과 함께 돌려준다.

    pivot_idx 는 차트에 표시할 위치지만, 실제 매매/백테스트가 알 수 있는 최초 시점은
    confirmed_idx = pivot_idx + right (그 봉이 마감된 뒤)다. 신호 발생 시각은 반드시
    confirmed_time 이후 봉부터만 허용한다. 미래참조(가짜 승률) 차단용.
    """
    if not _flag_on():
        return []
    if not isinstance(bars, list) or left < 1 or right < 1:
        return []
    cs = []
    for row in bars:
        if not isinstance(row, dict):
            continue
        try:
            h = float(row.get("high"))
            l = float(row.get("low"))
        except (TypeError, ValueError):
            continue
        if h < l:
            continue
        cs.append({"high": h, "low": l, "time": row.get("time", row.get("datetime"))})
    out: list[dict] = []
    for i in range(left, len(cs) - right):
        h, l = cs[i]["high"], cs[i]["low"]
        is_high = all(h > cs[j]["high"] for j in range(i - left, i)) and \
            all(h >= cs[j]["high"] for j in range(i + 1, i + right + 1))
        is_low = all(l < cs[j]["low"] for j in range(i - left, i)) and \
            all(l <= cs[j]["low"] for j in range(i + 1, i + right + 1))
        conf = i + right
        if is_high:
            out.append({"pivot_idx": i, "pivot_time": cs[i]["time"],
                        "confirmed_idx": conf, "confirmed_time": cs[conf]["time"],
                        "side": "high", "price": h})
        if is_low:
            out.append({"pivot_idx": i, "pivot_time": cs[i]["time"],
                        "confirmed_idx": conf, "confirmed_time": cs[conf]["time"],
                        "side": "low", "price": l})
    out.sort(key=lambda x: (x["confirmed_idx"], x["side"]))
    return out


def swings_usable_as_of(swings: list[dict], as_of_idx: int) -> list[dict]:
    """as_of_idx 봉까지 '알 수 있었던' 스윙만 골라 준다(백테스트 안전선)."""
    return [s for s in (swings or []) if isinstance(s, dict) and int(s.get("confirmed_idx", 10**9)) <= int(as_of_idx)]
