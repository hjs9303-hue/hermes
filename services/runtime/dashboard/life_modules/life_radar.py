"""생활앱 모듈 2 — 실생활 레이더: 마감 알림·최근 결제·가족 일정.

자료 자리(실측)
- life_modules/radar_items.json      : 지우님 지시(#37070 · 티켓 261217-9920)에서 온 마감 목록(사람이 적은 값)
- NAS 01_부산교통공사_운전직/원본보관  : 지도기관사 매뉴얼 원본 zip 실물 확인
- dashboard/data/life_items.json     : 생활앱 '돈 흐름'·'가족 일정' 탭에 저장된 실제 항목

정직 표시: 계정 상태(실손24·VIBE·PayPal·네이버)는 서버에 원천 자료가 없다.
그래서 '확인 필요'로 적고, 지시에서 온 날짜는 '지시'라고 밝힌다.
"""
from __future__ import annotations

import json

from . import _base as B

META = {"id": "life_radar", "title": "실생활 레이더", "icon": "📡", "order": 20,
        "desc": "마감 알림 · 최근 결제 · 가족 일정"}

ITEMS_FILE = B.DASH / "life_modules" / "radar_items.json"
MANUAL_ZIP = (B.NAS_ROOT / "01_부산교통공사_운전직" / "원본보관"
              / "지도기관사_표준업무매뉴얼_2호선_35일차_20261215.zip")
LIFE_ITEMS = B.DASH / "data" / "life_items.json"

MONEY_KR = {"income": "수입", "fixed": "고정지출", "aptech": "앱테크", "card": "카드"}


def _won(v):
    try:
        return "%s원" % format(int(v), ",")
    except (TypeError, ValueError):
        return "금액 미입력"


def collect():
    cfg, cfg_at = B.read_json(ITEMS_FILE, None)
    deadlines = []
    notice = ""
    if isinstance(cfg, dict):
        deadlines = [d for d in (cfg.get("items") or []) if isinstance(d, dict)]
        notice = str(cfg.get("notice") or "")

    rows = []
    soonest = None
    for d in deadlines:
        left = B.dday(d.get("due"))
        if left is not None and (soonest is None or left < soonest[0]):
            soonest = (left, d)
        due_txt = B.dday_text(left)
        if d.get("due") and left is not None:
            due_txt += " · %s" % str(d.get("due"))[5:]
        label = "%s — %s (%s)" % (d.get("title"), due_txt, d.get("kind") or "마감")
        state = "warn" if (left is not None and left <= 14) or left is None else ""
        rows.append(B.item(label, state, str(d.get("checked") or "")[:120]))

    # 지도기관사 매뉴얼 원본 실물 확인(진짜 파일이 있는지)
    manual = B.file_info(MANUAL_ZIP)
    if manual:
        rows.append(B.item("지도기관사 매뉴얼 원본 zip 있음 — %s · %s" % (B.human_bytes(manual["bytes"]),
                                                                    B.ago(manual["mtime"])),
                           "ok", "NAS 원본보관"))
    elif any(d.get("id") == "manual" for d in deadlines):
        rows.append(B.item("지도기관사 매뉴얼 원본 zip을 찾지 못했어요.", "error", "NAS 원본보관"))

    life, life_at = B.read_json(LIFE_ITEMS, None)
    money_items, family_items = [], []
    if isinstance(life, dict):
        for it in life.get("items") or []:
            if not isinstance(it, dict):
                continue
            tab = str(it.get("tab") or "")
            if tab == "money":
                money_items.append(it)
            elif tab == "family":
                family_items.append(it)

    # 최근 결제: 돈 흐름 탭 항목(카드·고정지출) 중 날짜 가까운 것
    money_items.sort(key=lambda it: (str(it.get("date") or ""), -int(it.get("day") or 0)), reverse=True)
    for it in money_items[:3]:
        when = str(it.get("date") or "") or ("매월 %s일" % it.get("day") if it.get("day") else "날짜 미입력")
        rows.append(B.item("최근 결제 · %s — %s (%s)" % (str(it.get("title") or "제목 없음"), _won(it.get("amount")), when),
                           "ok" if it.get("date") else "", MONEY_KR.get(str(it.get("kind")), "돈 흐름")))

    upcoming = []
    for it in family_items:
        left = B.dday(it.get("date"))
        if left is not None and left >= -1:
            upcoming.append((left, it))
    upcoming.sort(key=lambda t: t[0])
    for left, it in upcoming[:3]:
        rows.append(B.item("가족 일정 · %s — %s (%s)" % (str(it.get("title") or "제목 없음"),
                                                     B.dday_text(left), str(it.get("who") or "담당 미지정")),
                           "ok", "생활앱 가족 탭"))

    facts = [
        B.fact("마감 임박", (B.dday_text(soonest[0]) if soonest else "날짜 미확인"),
               "warn" if soonest else "unknown",
               (str(soonest[1].get("title"))[:18] if soonest else "날짜 있는 마감 없음")),
        B.fact("결제 기록", ("%d건" % len(money_items)) if money_items else "없음",
               "ok" if money_items else "unknown", "생활앱 돈 흐름 탭"),
        B.fact("가족 일정", ("%d건 예정" % len(upcoming)) if upcoming else "없음",
               "ok" if upcoming else "unknown", "생활앱 가족 탭"),
    ]

    if not money_items:
        rows.append(B.item("생활앱 돈 흐름 탭에 결제 기록이 아직 없어요 — 카드 결제를 적으면 여기에 최근 것이 뜹니다.",
                           "unknown", "가짜 값 대신 비움"))
    if not family_items:
        rows.append(B.item("가족 일정 기록이 아직 없어요.", "unknown", "생활앱 가족 탭"))

    head = "마감일정 %d건" % len(deadlines)
    if soonest:
        head += " · 가장 급한 것 %s %s" % (B.dday_text(soonest[0]), str(soonest[1].get("title"))[:16])

    note_bits = ["마감 날짜는 지시 기준"]
    if cfg_at:
        note_bits.append("마감 목록 파일 %s" % cfg_at.strftime("%m-%d"))
    if life_at:
        note_bits.append("생활앱 기록 %s" % life_at.strftime("%m-%d %H:%M"))
    note_bits.append("계정 상태(실손24·VIBE·PayPal)는 서버에서 확인 불가")

    return B.result("warn" if not money_items else "ok", head,
                    facts=facts, items=rows,
                    links=[B.link("생활앱 열기", "/life-app", "가족·집안·돈·유주 기록"),
                           B.link("적립 화면", "/aptech.html")],
                    note=" · ".join(note_bits) + (" — " + notice if notice else ""),
                    source=str(ITEMS_FILE),
                    data_at=B.iso(cfg_at) if cfg_at else "")
