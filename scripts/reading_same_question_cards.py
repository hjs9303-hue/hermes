#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reading_same_question_cards.py — 하루서재(/reading-v2/) '같은 질문을 여러 책에 물어보기' 비교 카드 빌더.

한 줄 요약
  대표 5권(돈의 심리학·아주 작은 습관의 힘·생각에 관한 생각·명상록·렛뎀 이론)을 가지고
  같은 질문 5개를 각 책의 관점으로 비교한 카드 JSON을 만든다. 모든 문장은 reading-v2
  books.json의 정리 메모(필드)에서만 뽑고 원문 인용은 0건이다.
  90/10 해설 캐시 연동 키(source_sha256)를 카드마다 붙인다 — live HTML/JS 수정 0.

산출
  --out (기본 ~/.hermes/state/reading_same_question_cards_261229.json) · 라이브 무수정
  카드 구조: question · common(공통점) · differences(책별 차이점+근거 필드) · apply_today(실생활 적용)
            · cache(app_id=reading · source_sha256 · style · prompt_hint · fallback_summary)

CLI
  python3 ~/.hermes/scripts/reading_same_question_cards.py --selftest
  python3 ~/.hermes/scripts/reading_same_question_cards.py --books <books.json> --out <json> [--json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

SCHEMA = "haru.same_question_cards.v1"
VERSION = "1.0.0"
STYLE = "easy_korean"
PROMPT_HINT = "하루서재 같은 질문 비교 카드"
KST = dt.timezone(dt.timedelta(hours=9))

BOOK_ORDER = ["money", "habits", "thinking", "meditations", "letthem"]

# 카드 정의 — stance 문장은 books.json 정리 메모만 근거로 쓴다(각 항목 source_field로 대조 가능).
CARDS: list[dict[str, Any]] = [
    {
        "id": "sq-01-control",
        "question": "내가 통제할 수 있는 것과 없는 것은 무엇인가?",
        "common": [
            {"point": "결과와 타인의 반응은 통제 밖에 두고, 내가 고를 수 있는 행동과 기준에 힘을 모은다.",
             "books": ["money", "meditations", "letthem"], "concepts": ["감정·행동 통제"]},
            {"point": "판단이 흔들리는 순간일수록 미리 정해 둔 기준과 근거가 중심을 잡는다.",
             "books": ["money", "thinking", "meditations"], "concepts": ["판단 오류", "손실 회피"]},
            {"point": "의지보다 환경·신호를 바꾸면 통제 가능한 행동이 오래 간다.",
             "books": ["habits", "thinking"], "concepts": ["습관·반복", "감정·행동 통제"]},
        ],
        "differences": {
            "money": {"stance": "시장 수익률은 통제 밖으로 두고, 지출·저축률·유지 기간처럼 내가 바꿀 수 있는 숫자에 결정을 집중한다.",
                      "field": "core_1min.2", "concepts": ["감정·행동 통제", "안전마진"]},
            "habits": {"stance": "의지력을 탓하지 않고, 좋은 습관의 마찰을 줄이고 나쁜 습관의 마찰을 늘리도록 환경을 설계한다.",
                       "field": "life_questions.1.action_hint", "concepts": ["습관·반복"]},
            "thinking": {"stance": "빠른 직관의 결론과 근거를 따진 결론을 나눠 적고, 반대 근거를 먼저 찾는다.",
                         "field": "actions.0", "concepts": ["판단 오류"]},
            "meditations": {"stance": "내가 통제할 수 있는 생각과 행동에만 힘을 모으고, 타인의 평가와 결과는 담담히 받아들인다.",
                            "field": "core_1min.0", "concepts": ["감정·행동 통제", "회복 탄력성"]},
            "letthem": {"stance": "상대의 반응을 추측하는 대신, 지금 내가 요청할 것과 받아들일 선을 분명히 정한다.",
                        "field": "core_1min.1", "concepts": ["감정·행동 통제", "회복 탄력성"]},
        },
        "apply_today": [
            "아침에 '통제 가능 / 통제 불가능' 두 칸에 오늘 걸리는 일을 한 줄씩 적는다. (명상록·렛뎀 이론)",
            "이번 주에 바꿀 수 있는 숫자 1개 — 고정 지출 1개와 자동 저축액 1개를 점검한다. (돈의 심리학)",
            "중요한 선택 전 '빠른 직관의 결론'과 '근거를 따진 결론'을 따로 적는다. (생각에 관한 생각)",
        ],
    },
    {
        "id": "sq-02-small-action",
        "question": "오늘의 작은 행동 하나가 어떻게 1년을 바꾸는가?",
        "common": [
            {"point": "큰 결심보다 매일 반복되는 작은 행동이 쌓여 결과를 바꾼다.",
             "books": ["money", "habits", "meditations", "letthem"], "concepts": ["복리", "습관·반복"]},
            {"point": "시작을 작게 쪼개야 지친 날에도 끊기지 않는다.",
             "books": ["habits", "money", "letthem"], "concepts": ["복리", "회복 탄력성"]},
        ],
        "differences": {
            "money": {"stance": "수익률보다 오래 버티는 시간이 복리를 키우므로, 중간에 끊기지 않는 생활 구조(자동 저축·비상 자금)를 먼저 만든다.",
                      "field": "core_1min.1", "concepts": ["복리", "안전마진"]},
            "habits": {"stance": "매일 1%의 작은 개선이 1년 뒤 큰 차이를 만들고, 목표보다 정체성에서 출발해 2분 안에 시작할 만큼 작게 쪼갠다.",
                       "field": "core_1min.0", "concepts": ["습관 형성", "복리"]},
            "thinking": {"stance": "중요한 결정일수록 직관의 결론과 근거를 따진 결론을 비교하고 반대 근거를 먼저 찾는 습관이 오류를 줄인다.",
                         "field": "core_1min.2", "concepts": ["판단 오류"]},
            "meditations": {"stance": "아침에 기준을 적고 저녁에 사실과 해석을 되돌아보는 짧은 성찰이 흔들림을 줄이는 현실적인 방법이다.",
                            "field": "core_1min.2", "concepts": ["습관·반복", "회복 탄력성"]},
            "letthem": {"stance": "작은 경계의 반복이 감정 소모를 줄이고 스스로를 믿는 복리 같은 기반을 만든다.",
                        "field": "core_1min.2", "concepts": ["복리", "회복 탄력성"]},
        },
        "apply_today": [
            "오늘 1회, 2분 타이머로 실행 후 한 줄 메모한다. (아주 작은 습관의 힘)",
            "월 고정 지출과 자동 저축액을 한 장에 적는다. (돈의 심리학)",
            "아침 한 줄 적고 저녁에 사실과 해석을 돌아본다. (명상록)",
        ],
    },
    {
        "id": "sq-03-when-shaken",
        "question": "감정이 흔들릴 때 무엇으로 기준을 잡는가?",
        "common": [
            {"point": "손실과 평가가 크게 느껴질수록 즉시 결정하지 않고 미리 정한 기준으로 돌아간다.",
             "books": ["money", "thinking", "meditations"], "concepts": ["감정·행동 통제", "손실 회피", "판단 오류"]},
            {"point": "사건과 내 해석을 나누면 감정에 끌려가는 폭이 줄어든다.",
             "books": ["meditations", "thinking", "letthem"], "concepts": ["감정·행동 통제", "회복 탄력성"]},
        ],
        "differences": {
            "money": {"stance": "손실 회피와 비교 심리를 인정하고, 매수·매도 전에 미리 적어 둔 기준(안전마진·여유 자금)을 확인한다.",
                      "field": "ai_qa.1.a", "concepts": ["손실 회피", "안전마진"]},
            "habits": {"stance": "의지가 약한 날에도 버틸 수 있게, 환경과 마찰을 바꿔 좋은 행동이 기본값이 되게 한다.",
                       "field": "core_1min.1", "concepts": ["습관·반복", "감정·행동 통제"]},
            "thinking": {"stance": "손실을 크게 느끼는 순간일수록 결정을 하루 미루고 기준을 다시 본다.",
                         "field": "actions.2", "concepts": ["손실 회피", "판단 오류"]},
            "meditations": {"stance": "사건 자체보다 그 사건을 해석하는 내 판단을 나눠 보면 감정에 끌려가는 폭이 줄어든다.",
                            "field": "core_1min.1", "concepts": ["감정·행동 통제"]},
            "letthem": {"stance": "서운한 일이 생기면 상대의 속마음 추측을 멈추고 사실만 적는다.",
                        "field": "actions.0", "concepts": ["감정·행동 통제", "회복 탄력성"]},
        },
        "apply_today": [
            "흔들리는 순간 보기 위한 '나의 기준' 3줄 메모. (돈의 심리학)",
            "사실 한 줄 + 해석 한 줄로 나눠 쓴다. (명상록)",
            "결정 전에 반대 근거를 1개 이상 찾는다. (생각에 관한 생각)",
        ],
    },
    {
        "id": "sq-04-others-judgment",
        "question": "타인의 평가와 관계 앞에서 내 중심을 지키려면?",
        "common": [
            {"point": "타인의 평가·감정은 통제 밖으로 두고 내 기준과 요청을 분명히 한다.",
             "books": ["meditations", "letthem"], "concepts": ["감정·행동 통제", "회복 탄력성"]},
            {"point": "이미 믿고 싶은 쪽만 보는 확증 편향을 경계하고 반대 근거를 찾는다.",
             "books": ["thinking", "money"], "concepts": ["확증 편향", "판단 오류"]},
        ],
        "differences": {
            "money": {"stance": "손실 회피·비교 심리·확증 편향이 위험한 순간에 판단을 흔든다고 보고, 미리 적어 둔 기준으로 확인한다.",
                      "field": "deep_paras.2", "concepts": ["확증 편향", "손실 회피"]},
            "habits": {"stance": "타인의 평가에 흔들릴 때도 의지보다 환경·신호를 바꿔 내 행동이 자동으로 이어지게 한다.",
                       "field": "core_1min.1", "concepts": ["습관·반복"]},
            "thinking": {"stance": "손실 회피·확증 편향 같은 판단 오류는 노력해도 사라지지 않으므로, 반대 근거를 먼저 찾는 절차를 둔다.",
                         "field": "core_1min.1", "concepts": ["확증 편향", "판단 오류"]},
            "meditations": {"stance": "타인의 평가에 기댄 판단을 하나 골라 '내 기준'으로 다시 적는다.",
                            "field": "actions.2", "concepts": ["감정·행동 통제"]},
            "letthem": {"stance": "내가 요청할 것과 받아들일 선을 한 줄씩 정해 둔다.",
                        "field": "actions.1", "concepts": ["감정·행동 통제", "회복 탄력성"]},
        },
        "apply_today": [
            "타인의 평가에 기댄 판단 1개를 골라 '내 기준'으로 다시 적는다. (명상록)",
            "'내버려둘 것'과 '내가 요청할 것'으로 나눠 적는다. (렛뎀 이론)",
            "결정 전에 반대 근거를 1개 이상 찾는다. (생각에 관한 생각)",
        ],
    },
    {
        "id": "sq-05-after-failure",
        "question": "실패와 하락 뒤에 다시 일어서려면?",
        "common": [
            {"point": "실수 한 번이 전체를 무너뜨리지 않게 여유와 안전마진을 남긴다.",
             "books": ["money", "thinking", "meditations"], "concepts": ["안전마진", "회복 탄력성"]},
            {"point": "다시 시작할 때는 작게, 오늘 할 수 있는 최소 행동으로 돌아온다.",
             "books": ["habits", "letthem", "meditations"], "concepts": ["습관·반복", "회복 탄력성"]},
        ],
        "differences": {
            "money": {"stance": "계획이 틀릴 수 있다는 전제로 여유 자금과 안전마진을 남겨 실수 한 번이 전체 계획을 무너뜨리지 않게 한다.",
                      "field": "deep_paras.2", "concepts": ["안전마진", "손실 회피"]},
            "habits": {"stance": "목표보다 '어떤 사람이 되고 싶은가'라는 정체성에서 출발해 2분 안에 시작할 만큼 작게 쪼갠다.",
                       "field": "core_1min.2", "concepts": ["습관 형성"]},
            "thinking": {"stance": "손실을 크게 느끼는 순간일수록 결정을 하루 미루고 기준을 다시 본다.",
                         "field": "actions.2", "concepts": ["손실 회피", "판단 오류"]},
            "meditations": {"stance": "내가 통제할 수 있는 생각과 행동에만 힘을 모으고, 타인의 평가와 결과는 담담히 받아들인다.",
                            "field": "core_1min.0", "concepts": ["회복 탄력성", "감정·행동 통제"]},
            "letthem": {"stance": "타인의 감정과 선택을 바꾸려 애쓰지 않고 내버려둘 때 내 삶의 주도권이 돌아온다.",
                        "field": "core_1min.0", "concepts": ["회복 탄력성"]},
        },
        "apply_today": [
            "비상 자금으로 몇 개월을 버틸 수 있는지 계산해 안전마진을 정한다. (돈의 심리학)",
            "실패한 날에도 2분 안에 시작할 최소 행동 1개를 정한다. (아주 작은 습관의 힘)",
            "그 순간에 할 수 있었던 요청 한 문장을 써 본다. (렛뎀 이론)",
        ],
    },
]


def _load_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, UnicodeDecodeError):
        return default


def _get_field(obj: Any, path: str) -> Any:
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
        if cur is None:
            return None
    return cur


def _load_explain_module():
    cands = [
        os.environ.get("SHARED_EXPLAIN_SCRIPTS"),
        str(Path.home() / ".hermes" / "scripts"),
        str(Path(__file__).resolve().parent),
    ]
    for c in cands:
        if c and (Path(c) / "shared_explain_cache.py").is_file():
            if c not in sys.path:
                sys.path.insert(0, c)
            try:
                import shared_explain_cache  # type: ignore
                return shared_explain_cache
            except Exception:  # noqa: BLE001
                continue
    return None


def _digest(source_text: str, style: str = STYLE, hint: str = PROMPT_HINT) -> str:
    mod = _load_explain_module()
    if mod is not None and hasattr(mod, "source_sha256"):
        return mod.source_sha256(source_text, style, hint)
    blob = "\x1f".join([source_text, style, hint])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def build_cards(books_doc: dict[str, Any]) -> dict[str, Any]:
    books = {b["id"]: b for b in (books_doc.get("books") or []) if isinstance(b, dict) and b.get("id")}
    missing_books = [bid for bid in BOOK_ORDER if bid not in books]
    if missing_books:
        raise ValueError(f"books.json missing books: {missing_books}")

    out_cards: list[dict[str, Any]] = []
    for card in CARDS:
        differences: list[dict[str, Any]] = []
        for bid in BOOK_ORDER:
            b = books[bid]
            spec = card["differences"][bid]
            quote = _get_field(b, spec["field"])
            if quote is None or (isinstance(quote, str) and not quote.strip()):
                raise ValueError(f"source_field empty: {card['id']} {bid} {spec['field']}")
            if not isinstance(quote, str):
                quote = json.dumps(quote, ensure_ascii=False)
            differences.append({
                "book_id": bid,
                "book_title": b.get("title") or bid,
                "author": b.get("author") or "",
                "stance": spec["stance"],
                "concepts": spec.get("concepts") or [],
                "source_field": spec["field"],
                "source_quote": quote[:240],
            })
        # 캐시 원문 = 질문 + 공통점 + 책별 관점(요약) — 같은 카드면 해시가 항상 같다.
        source_text = "\n".join(
            [card["question"]]
            + ["공통: " + c["point"] for c in card["common"]]
            + [f"{d['book_title']}: {d['stance']}" for d in differences]
        )
        fallback_summary = (
            f"《{card['question']}》 — 5권 공통점: {card['common'][0]['point']} "
            f"책별 차이: " + " / ".join(f"{d['book_title']}는 {d['stance'][:42]}" for d in differences[:3] if True)[:220]
        )
        digest = _digest(source_text)
        out_cards.append({
            "id": card["id"],
            "question": card["question"],
            "book_count": len(differences),
            "common": card["common"],
            "differences": differences,
            "apply_today": card["apply_today"],
            "cache": {
                "app_id": "reading",
                "item_id": card["id"],
                "style": STYLE,
                "prompt_hint": PROMPT_HINT,
                "source_text": source_text,
                "fallback_summary": fallback_summary,
                "source_sha256": digest,
                "policy": "90% 무토큰(해시 일치 캐시) + 10% 무료 LLM 1회(shared_explain_cache.explain)",
            },
            "badge": {"level": 4, "label": "AI 통합 해석", "note": "books.json 정리 메모(1차 자료)만 근거로 재구성 · 원문 직접 인용 0건"},
        })

    books_json_sha = hashlib.sha256(
        json.dumps(books_doc, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {
        "ok": True,
        "schema": SCHEMA,
        "version": VERSION,
        "generated_at": dt.datetime.now(KST).isoformat(timespec="seconds"),
        "based_on": {
            "source": "reading-v2/data/books.json",
            "books_sha256": books_json_sha,
            "book_ids": BOOK_ORDER,
            "books": [{"id": bid, "title": books[bid].get("title"), "author": books[bid].get("author")} for bid in BOOK_ORDER],
            "quote_policy": "원문 직접 인용 0건 · 책별 정리 메모(source_quote)만 근거로 인용",
        },
        "live_app_modified": False,
        "cache_policy": {
            "engine": "shared_explain_cache",
            "mode": "90% 무토큰 캐시 히트 + 10% 무료 LLM 1회(해시 미스 시)",
            "hit_source": "cache_hit",
            "miss_fallback_source": "zero_token_fallback",
            "rollback": "SHARED_EXPLAIN_LLM_V1=0 → LLM 호출 0",
        },
        "cards": out_cards,
    }


def run_selftest() -> tuple[bool, int, list[str]]:
    checks = 0
    msgs: list[str] = []

    def ok(name: str, cond: bool, detail: str = "") -> None:
        nonlocal checks
        checks += 1
        if not cond:
            msgs.append(f"FAIL {name} {detail}")

    books_path = Path(os.environ.get("READING_BOOKS_JSON", str(
        Path.home() / ".hermes/services/runtime/dashboard/reading-v2/data/books.json")))
    if not books_path.is_file():
        # 로컬 시험용 미러
        alt = Path(__file__).resolve().parent.parent / ".slot4_ref" / "books.json"
        if alt.is_file():
            books_path = alt
    books_doc = _load_json(books_path, None)
    if not isinstance(books_doc, dict) or not books_doc.get("books"):
        return False, 1, [f"FAIL books.json 없음: {books_path}"]

    doc = build_cards(books_doc)
    ok("cards_5", len(doc["cards"]) == 5)
    ok("book_order_5", doc["based_on"]["book_ids"] == BOOK_ORDER)
    for c in doc["cards"]:
        ok("card_fields_" + c["id"],
           bool(c["question"]) and len(c["common"]) >= 2 and len(c["differences"]) == 5
           and len(c["apply_today"]) >= 2 and c["book_count"] == 5)
        ok("card_diff_books_" + c["id"], [d["book_id"] for d in c["differences"]] == BOOK_ORDER)
        ok("card_quotes_" + c["id"], all(d.get("source_quote") for d in c["differences"]))
        ok("card_digest_" + c["id"], c["cache"]["source_sha256"] == _digest(c["cache"]["source_text"]))
        ok("card_fallback_" + c["id"], len(c["cache"]["fallback_summary"]) > 30)
    ok("live_untouched_flag", doc["live_app_modified"] is False)

    # 90/10 캐시 연동 실제 시험 — 임시 DB에서만(운영 캐시 DB 무수정)
    mod = _load_explain_module()
    ok("explain_module_found", mod is not None)
    if mod is not None:
        with tempfile.TemporaryDirectory(prefix="rsq_") as td:
            db = Path(td) / "cache.db"
            card = doc["cards"][0]
            c = card["cache"]
            prev_llm = os.environ.get("SHARED_EXPLAIN_LLM_V1")
            try:
                # 1) 스위치 OFF → 무토큰 폴백(LLM 0회)
                os.environ["SHARED_EXPLAIN_LLM_V1"] = "0"
                r0 = mod.explain(c["app_id"], c["item_id"], c["source_text"], c["fallback_summary"],
                                 style=c["style"], prompt_hint=c["prompt_hint"], db_path=db)
                ok("cache_off_fallback", r0.get("source") == "zero_token_fallback"
                   and r0.get("llm_called") is False and r0.get("text") == c["fallback_summary"], str(r0.get("source")))
                # 2) 스위치 ON + 가짜 LLM 1회 → llm_generated
                os.environ["SHARED_EXPLAIN_LLM_V1"] = "1"
                calls = {"n": 0}

                def fake_llm(prompt: str) -> str:
                    calls["n"] += 1
                    return "이 카드는 다섯 책의 공통점과 차이를 한 줄씩 비교해 주는 학습 카드이다. " * 3

                r1 = mod.explain(c["app_id"], c["item_id"], c["source_text"], c["fallback_summary"],
                                 style=c["style"], prompt_hint=c["prompt_hint"], db_path=db, llm_fn=fake_llm)
                ok("cache_miss_llm_once", r1.get("source") == "llm_generated" and calls["n"] == 1, str(r1.get("source")))
                # 3) 같은 원문 다시 → 해시 히트(LLM 0회)
                r2 = mod.explain(c["app_id"], c["item_id"], c["source_text"], c["fallback_summary"],
                                 style=c["style"], prompt_hint=c["prompt_hint"], db_path=db, llm_fn=fake_llm)
                ok("cache_hit_no_llm", r2.get("source") == "cache_hit" and calls["n"] == 1, str(r2.get("source")))
                ok("cache_hash_matches_card", r2.get("source_sha256") == c["source_sha256"])
            finally:
                if prev_llm is None:
                    os.environ.pop("SHARED_EXPLAIN_LLM_V1", None)
                else:
                    os.environ["SHARED_EXPLAIN_LLM_V1"] = prev_llm

    return (len(msgs) == 0), checks, msgs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="하루서재 '같은 질문을 여러 책에 물어보기' 비교 카드 빌더")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--books", default=None, help="books.json 경로")
    ap.add_argument("--out", default=None, help="출력 JSON 경로(라이브 경로 금지)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        ok, n, msgs = run_selftest()
        print(json.dumps({"module": "reading_same_question_cards", "ok": ok, "tests": n,
                          "fail": msgs[:10], "version": VERSION}, ensure_ascii=False))
        return 0 if ok else 1

    books_path = Path(a.books or os.environ.get(
        "READING_BOOKS_JSON", str(Path.home() / ".hermes/services/runtime/dashboard/reading-v2/data/books.json")))
    books_doc = _load_json(books_path, None)
    if not isinstance(books_doc, dict):
        print(json.dumps({"ok": False, "error": f"books.json unreadable: {books_path}"}, ensure_ascii=False))
        return 1
    doc = build_cards(books_doc)
    if a.out:
        out = Path(a.out).expanduser()
        # 라이브 reading-v2 폴더 안으로의 덮어쓰기는 거부(라이브 무수정)
        if "reading-v2" in str(out).replace("\\", "/") and "data" in str(out):
            print(json.dumps({"ok": False, "error": "refuse to write inside live reading-v2"}, ensure_ascii=False))
            return 2
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, out)
        doc["written"] = str(out)
    if a.json:
        print(json.dumps(doc, ensure_ascii=False, indent=1))
    else:
        print(json.dumps({"ok": True, "cards": len(doc["cards"]), "schema": doc["schema"],
                          "written": doc.get("written")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
