#!/usr/bin/env python3
"""textbook_invest_core.py — 모듈형 투자 교재 코어 (0토큰 SSOT 조립)

설계 정본: ~/.hermes/data/gemini_replies/REPLY_ASK_2026-12-21_투자앱방향_차트구현_스킬확보_학습교재_상세자문.md (4-1, 4-2)

구조: [1개 코어 엔진 + N개 전략 플러그인 + 양방향 딥링크]
- 모든 교재는 동일한 9슬롯 JSON 스키마로 조립한다.
- 플러그인은 시각화·드릴·출처만 바꾼다(생성 스크립트 중복 금지).

9슬롯: overview, principle, analogy_4part, visual_spec, checklist,
       traps_3, live_chart_drill, quiz_3_shuffled, summary_3lines

즉시 OFF 스위치: INVEST_BOOK_V1=0  → build_chapter() 가 enabled=False 만 돌려준다.

공부앱 격리: 이 모듈은 study_review.db / study_src 를 절대 열지 않는다.
오답은 data/invest_study_mistakes.sqlite (투자 전용, 물리 분리)에만 쌓는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import sqlite3
from pathlib import Path

VERSION = "1.0.0"
SLOTS = (
    "overview",
    "principle",
    "analogy_4part",
    "visual_spec",
    "checklist",
    "traps_3",
    "live_chart_drill",
    "quiz_3_shuffled",
    "summary_3lines",
)

FLAG_ENV = "INVEST_BOOK_V1"
HERE = Path(__file__).resolve().parent
DATA_DIR = HERE.parent / "data"
MISTAKE_DB = DATA_DIR / "invest_study_mistakes.sqlite"
# 공부앱 자산 — 이 코어가 절대 건드리면 안 되는 경로(격리 검사용)
STUDY_FORBIDDEN = ("study_review.db", "study_src/")


# --------------------------------------------------------------------------
# 스위치
# --------------------------------------------------------------------------
def flag_on(env: dict | None = None) -> bool:
    """INVEST_BOOK_V1 이 '0'/'false'/'off' 면 OFF. 값이 없으면 ON(기본)."""
    env = os.environ if env is None else env
    raw = str(env.get(FLAG_ENV, "1")).strip().lower()
    return raw not in ("0", "false", "off", "no", "")


def disabled_payload(reason: str) -> dict:
    return {"enabled": False, "reason": reason, "slots": {}, "flag": FLAG_ENV}


# --------------------------------------------------------------------------
# 플러그인 로더
# --------------------------------------------------------------------------
def load_pack(name: str):
    """packs/<name>.py 를 불러온다. 파일이 없으면 조용히 넘어가지 않고 예외."""
    import importlib

    mod_name = name if name.startswith("pack_") else "pack_" + name
    try:
        return importlib.import_module("packs." + mod_name)
    except ModuleNotFoundError:
        pass
    # packs 가 패키지가 아니어도 동작하게 파일 경로로 직접 로드
    p = HERE / "packs" / (mod_name + ".py")
    if not p.exists():
        raise FileNotFoundError("pack 없음: %s (찾은 경로: %s)" % (mod_name, p))
    import importlib.util

    spec = importlib.util.spec_from_file_location(mod_name, p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------
# 딥링크 (PDF → /invest 살아있는 차트)
# --------------------------------------------------------------------------
def build_deeplink(sym: str, preset: str, chapter: str, replay_date: str = "",
                   host: str = "http://127.0.0.1:8082") -> str:
    """QR/짧은 링크가 가리킬 /invest 주소. 값은 그대로 URL 인코딩 없이 짧게 유지."""
    q = ["tab=chart", "sym=" + str(sym), "preset=" + str(preset), "chapter=" + str(chapter)]
    if replay_date:
        q.append("replay_date=" + str(replay_date))
    return host.rstrip("/") + "/invest?" + "&".join(q)


def qr_available() -> tuple[bool, str]:
    """qrcode 라이브러리 유무. 없으면 (False, 사유) — 가짜 QR 을 만들지 않는다."""
    try:
        import qrcode  # noqa: F401
    except Exception as e:  # pragma: no cover - 환경 의존
        return False, "qrcode 미설치(%s) — QR 은 만들지 않고 짧은 링크만 박는다" % type(e).__name__
    return True, ""


def qr_png_bytes(text: str):
    """QR PNG 바이트. 라이브러리가 없으면 None (호출부가 링크만 박고 사유를 남긴다)."""
    ok, _ = qr_available()
    if not ok:
        return None
    import io

    import qrcode

    img = qrcode.make(text)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# --------------------------------------------------------------------------
# 오답 DB (투자 전용 · 공부앱과 물리 분리)
# --------------------------------------------------------------------------
def open_mistake_db(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path) if path else MISTAKE_DB
    if any(s in str(p) for s in STUDY_FORBIDDEN):
        raise ValueError("공부앱 자산에는 쓰지 않는다(격리): %s" % p)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=15)
    con.execute(
        """CREATE TABLE IF NOT EXISTS invest_mistakes (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               chapter TEXT NOT NULL,
               qid TEXT NOT NULL,
               picked TEXT,
               answer TEXT,
               reason TEXT,
               created_at TEXT DEFAULT (datetime('now')),
               UNIQUE(chapter, qid, picked)
           )"""
    )
    con.commit()
    return con


def record_mistake(chapter: str, qid: str, picked: str, answer: str, reason: str = "",
                   path: Path | str | None = None) -> int:
    con = open_mistake_db(path)
    try:
        cur = con.execute(
            "INSERT OR IGNORE INTO invest_mistakes(chapter,qid,picked,answer,reason)"
            " VALUES(?,?,?,?,?)",
            (chapter, qid, picked, answer, reason),
        )
        con.commit()
        return cur.rowcount
    finally:
        con.close()


def top_mistakes(limit: int = 5, path: Path | str | None = None) -> list[dict]:
    """[부록 0] 내가 자주 틀린 투자 함정 TOP N."""
    con = open_mistake_db(path)
    try:
        rows = con.execute(
            "SELECT chapter,qid,COUNT(*) c FROM invest_mistakes"
            " GROUP BY chapter,qid ORDER BY c DESC, chapter LIMIT ?",
            (limit,),
        ).fetchall()
        return [{"chapter": r[0], "qid": r[1], "count": r[2]} for r in rows]
    finally:
        con.close()


# --------------------------------------------------------------------------
# 조립 + 검증
# --------------------------------------------------------------------------
def _prose_of(chapter: dict) -> str:
    """산문 슬롯만 이어 붙인다(도식 스펙·체크리스트 항목 제외)."""
    parts = []
    ov = chapter.get("overview") or {}
    parts += [ov.get("title", ""), ov.get("why", ""), ov.get("goal", "")]
    pr = chapter.get("principle") or {}
    parts += [pr.get("body", "")]
    for k in ("step1", "step2", "step3"):
        parts.append((pr.get("steps") or {}).get(k, ""))
    an = chapter.get("analogy_4part") or {}
    parts += [an.get(k, "") for k in ("situation", "turn", "resolution", "lesson")]
    parts.append((chapter.get("summary_3lines") or {}).get("one", ""))
    return "\n".join(x for x in parts if x)


def _unique_chars(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


BOILER = ("다음 시간에", "지금 바로 시작해 봅시다", "함께 알아보겠습니다", "살펴보겠습니다",
          "이번 챕터에서는", "본격적으로")


def validate_chapter(chapter: dict, *, min_prose: int = 900) -> dict:
    """교재 게이트. 실패 항목을 숨기지 않고 리스트로 돌려준다."""
    problems = []
    missing = [s for s in SLOTS if not chapter.get(s)]
    if missing:
        problems.append("슬롯 누락: " + ",".join(missing))

    prose = _prose_of(chapter)
    n = _unique_chars(prose)
    if n < min_prose:
        problems.append("고유 산문 부족: %d자 < %d자" % (n, min_prose))

    boiler_hits = sum(prose.count(b) for b in BOILER)
    boiler_ratio = boiler_hits / max(1, len(prose.splitlines()))
    if boiler_ratio > 0.30:
        problems.append("보일러플레이트 과다: %.0f%% > 30%%" % (boiler_ratio * 100))

    quizzes = (chapter.get("quiz_3_shuffled") or {}).get("items") or []
    if len(quizzes) < 3:
        problems.append("퀴즈 3문항 미만: %d" % len(quizzes))
    leak = 0
    for q in quizzes:
        opts = q.get("options") or []
        ans_i = q.get("answer_index")
        if not isinstance(ans_i, int) or not (0 <= ans_i < len(opts)):
            problems.append("퀴즈 정답 인덱스 불량: %s" % q.get("qid"))
            continue
        ans = opts[ans_i]
        # 정답 문구가 다른 선택지/해설에 그대로 노출되면 누출
        for i, o in enumerate(opts):
            if i != ans_i and ans and ans in o:
                leak += 1
    if quizzes and leak / len(quizzes) > 0.10:
        problems.append("정답 누출 과다: %d/%d" % (leak, len(quizzes)))

    vs = chapter.get("visual_spec") or {}
    if not vs.get("svg_kinds"):
        problems.append("visual_spec.svg_kinds 없음(SVG 4종 미만)")
    if "Noto Sans KR" not in json.dumps(vs, ensure_ascii=False):
        problems.append("SVG 한글 폰트(Noto Sans KR) 미지정")

    return {
        "ok": not problems,
        "problems": problems,
        "prose_chars": n,
        "boiler_ratio": round(boiler_ratio, 3),
        "quiz_count": len(quizzes),
        "answer_leak": leak,
    }


def shuffle_quizzes(items: list[dict], seed: str = "") -> list[dict]:
    """4지선다 보기를 고정 시드로 섞고 answer_index 를 다시 매긴다(동종축 오답 유지)."""
    out = []
    for q in items:
        opts = list(q.get("options") or [])
        ans = q.get("answer_index", 0)
        if not (0 <= ans < len(opts)):
            out.append(dict(q))
            continue
        right = opts[ans]
        order = list(range(len(opts)))
        random.Random(seed + q.get("qid", "")).shuffle(order)
        new_opts = [opts[i] for i in order]
        out.append({**q, "options": new_opts, "answer_index": new_opts.index(right)})
    return out


def build_chapter(pack_name: str, chapter_id: str, *, seed: str = "") -> dict:
    """플러그인에서 9슬롯 챕터를 조립한다."""
    if not flag_on():
        return disabled_payload("%s=0 — 모듈형 투자교재 OFF" % FLAG_ENV)
    pack = load_pack(pack_name)
    ch = pack.chapter(chapter_id)
    ch = json.loads(json.dumps(ch, ensure_ascii=False))  # 깊은 복사
    ch["quiz_3_shuffled"] = {
        "items": shuffle_quizzes((ch.get("quiz_3_shuffled") or {}).get("items") or [],
                                 seed=seed or chapter_id)
    }
    ch["pack"] = getattr(pack, "PACK_ID", pack_name)
    ch["chapter_id"] = chapter_id
    ch["core_version"] = VERSION
    ch["deeplink"] = build_deeplink(
        (ch.get("live_chart_drill") or {}).get("sym", ""),
        (ch.get("live_chart_drill") or {}).get("preset", ""),
        chapter_id,
        (ch.get("live_chart_drill") or {}).get("replay_date", ""),
    )
    ok, why = qr_available()
    ch["qr"] = {"available": ok, "note": why, "target": ch["deeplink"]}
    return ch


def fingerprint(chapter: dict) -> str:
    body = json.dumps({k: chapter.get(k) for k in SLOTS}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _cli(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="모듈형 투자교재 코어")
    ap.add_argument("--pack", default="vr_mummae")
    ap.add_argument("--chapter", default="vr_ch03")
    ap.add_argument("--json", default="", help="조립 결과를 이 경로에 저장")
    ap.add_argument("--check", action="store_true", help="게이트만 돌리고 rc 로 알린다")
    ap.add_argument("--mistakes", action="store_true", help="투자 오답 TOP5 출력")
    ap.add_argument("--version", action="store_true")
    a = ap.parse_args(argv)

    if a.version:
        print("textbook_invest_core", VERSION, "flag", flag_on())
        return 0
    if a.mistakes:
        print(json.dumps(top_mistakes(5), ensure_ascii=False, indent=1))
        return 0

    ch = build_chapter(a.pack, a.chapter)
    if not ch.get("enabled", True):
        print("[OFF] " + ch["reason"])
        return 0

    v = validate_chapter(ch)
    print("[%s] %s/%s fp=%s" % ("PASS" if v["ok"] else "FAIL", a.pack, a.chapter, fingerprint(ch)))
    print("  산문 %d자 · 보일러 %.0f%% · 퀴즈 %d · 누출 %d"
          % (v["prose_chars"], v["boiler_ratio"] * 100, v["quiz_count"], v["answer_leak"]))
    for p in v["problems"]:
        print("  - " + p)
    if ch["qr"]["available"] is False:
        print("  [알림] " + ch["qr"]["note"])
    if a.json:
        Path(a.json).write_text(json.dumps(ch, ensure_ascii=False, indent=1), encoding="utf-8")
        print("  저장: " + a.json)
    if a.check:
        return 0 if v["ok"] else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
