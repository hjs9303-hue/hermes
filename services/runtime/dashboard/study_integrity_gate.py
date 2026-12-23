"""문항 무결성 자동 검수 게이트(4지선다·정답·중복 차단) — 티켓 261218-38."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_CIRCLED = {"①": 1, "②": 2, "③": 3, "④": 4, "⑤": 5}
_WS_RE = re.compile(r"\s+")


def _norm_text(text: Any) -> str:
    return _WS_RE.sub(" ", str(text or "").strip()).lower()


def parse_answer_index(ans: Any, choice_count: int) -> int | None:
    """정답을 1-based 인덱스로 변환한다. OX는 1/2 대신 별도 처리."""
    if ans is None:
        return None
    s = str(ans).strip()
    if not s:
        return None
    if s in _CIRCLED:
        idx = _CIRCLED[s]
        return idx if 1 <= idx <= choice_count else None
    if s.isdigit():
        try:
            idx = int(s)
        except (ValueError, TypeError):
            # 위첨자(² 등)는 isdigit() 이 True 이지만 int() 가 죽는다(261220-52).
            return None
        return idx if 1 <= idx <= choice_count else None
    return None


def validate_question(item: Dict[str, Any]) -> Tuple[bool, str]:
    """단일 문항의 무결성(4지선다·정답·빈 문항)을 검사한다."""
    if not isinstance(item, dict):
        return False, "invalid_type"
    # 261220-1475: 글자 아닌 문항(숫자·목록·사전)은 글자로 바꿔 통과시키지 않는다
    stem_raw = item.get("q") if isinstance(item.get("q"), str) and item.get("q").strip() else item.get("question")
    stem = _norm_text(stem_raw) if isinstance(stem_raw, str) else ""
    if not stem:
        return False, "empty_question"

    kind = str(item.get("kind") or "").strip().lower()
    _ans = item.get("answer")
    if _ans is None or (isinstance(_ans, str) and not _ans.strip()):
        _ans = item.get("a")
    ans_raw = "" if isinstance(_ans, bool) else str(_ans or "").strip().upper() if kind == "ox" else str(_ans or "").strip()
    if kind == "ox" or (not item.get("choices") and ans_raw in ("O", "X")):
        if ans_raw not in ("O", "X"):
            return False, "invalid_ox_answer"
        return True, "ok"

    choices = item.get("choices")
    if not isinstance(choices, list) or len(choices) < 4:
        return False, "lt4_choices"
    if any(not isinstance(c, str) or not _norm_text(c) for c in choices):
        return False, "empty_choice"
    # 261220-1475: 같은 보기가 겹치면 정답이 하나로 정해지지 않으므로 차단한다
    if len({_norm_text(c) for c in choices}) != len(choices):
        return False, "duplicate_choice"

    idx = parse_answer_index(ans_raw, len(choices))
    if idx is None:
        return False, "invalid_answer"
    return True, "ok"


def audit_question_bank(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """문항 목록 전체를 검수하고 유효 목록과 차단 사유 집계를 반환한다."""
    if not isinstance(items, list):
        return {"total": 1, "valid_count": 0, "blocked_count": 1,
                "reasons": {"invalid_type": 1},
                "blocked": [{"id": None, "reason": "invalid_type"}], "valid_items": []}
    seen_keys = set()
    valid: List[Dict[str, Any]] = []
    blocked: List[Dict[str, Any]] = []
    reasons: Dict[str, int] = {}

    for it in items or []:
        ok, reason = validate_question(it)
        if not ok:
            reasons[reason] = reasons.get(reason, 0) + 1
            blocked.append({"id": it.get("id") if isinstance(it, dict) else None, "reason": reason})
            continue
        stem = _norm_text(it.get("q") or it.get("question"))
        choices_key = "|".join(_norm_text(c) for c in (it.get("choices") or []))
        sig = f"{stem}::{choices_key}"
        if sig in seen_keys:
            reasons["duplicate"] = reasons.get("duplicate", 0) + 1
            blocked.append({"id": it.get("id"), "reason": "duplicate"})
            continue
        seen_keys.add(sig)
        valid.append(it)

    return {
        "total": len(items or []),
        "valid_count": len(valid),
        "blocked_count": len(blocked),
        "reasons": reasons,
        "blocked": blocked,
        "valid_items": valid,
    }


def filter_valid_questions(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """무결성 게이트를 통과한 문항만 반환한다."""
    return audit_question_bank(items)["valid_items"]

# 261222-STUDY-SCAN1: 결함 4종(보기4미만·중복·금지어·정답오류) 0원 스캔기.
# FLAG=STUDY_DEFECT_GATE_V1, "0"이면 즉시 OFF(빈 리포트). 단일 건 JSON 깨짐은
# 배치를 중단하지 않고 parse_error로 격리한다.
import json as _json
import os as _os

BANNED_TERMS = ("전기기초", "VVVF", "매수 신호", "교번 다이아")


def scan_defects(items, banned=BANNED_TERMS):
    """문항 목록(또는 id->문항 dict)을 결함 4종으로 스캔해 리포트를 반환한다."""
    if _os.environ.get("STUDY_DEFECT_GATE_V1", "1") == "0":
        return {"enabled": False, "total": 0, "lt4_choices": 0, "duplicate": 0,
                "banned_term": 0, "invalid_answer": 0, "parse_error": 0, "defects": []}
    if isinstance(items, dict):
        rows = []
        for _k, _v in items.items():
            if isinstance(_v, dict) and "id" not in _v:
                _v = {**_v, "id": _k}
            rows.append(_v)
        items = rows
    report = {"enabled": True, "total": 0, "lt4_choices": 0, "duplicate": 0,
              "banned_term": 0, "invalid_answer": 0, "parse_error": 0, "defects": []}
    seen = set()
    for raw in items or []:
        report["total"] += 1
        item = raw
        if isinstance(raw, str):
            try:
                item = _json.loads(raw)
            except Exception:
                report["parse_error"] += 1
                report["defects"].append({"id": None, "kinds": ["parse_error"]})
                continue
        if not isinstance(item, dict):
            report["parse_error"] += 1
            report["defects"].append({"id": None, "kinds": ["parse_error"]})
            continue
        kinds = []
        choices = item.get("choices")
        kind = str(item.get("kind") or "").strip().lower()
        ans = item.get("answer") if item.get("answer") is not None else item.get("a")
        is_ox = kind == "ox" or (not choices and str(ans or "").strip().upper() in ("O", "X"))
        if not is_ox and (not isinstance(choices, list) or len(choices) < 4):
            kinds.append("lt4_choices")
        if not is_ox and isinstance(choices, list) and len(choices) >= 4:
            if parse_answer_index(str(ans or "").strip(), len(choices)) is None:
                kinds.append("invalid_answer")
        stem = _norm_text(item.get("q") or item.get("question"))
        sig = stem + "::" + "|".join(_norm_text(c) for c in (choices or []))
        if stem and sig in seen:
            kinds.append("duplicate")
        elif stem:
            seen.add(sig)
        blob = " ".join([str(item.get("q") or item.get("question") or "")]
                        + [str(c) for c in (choices or [])]
                        + [str(item.get("explain") or "")])
        if any(term in blob for term in banned):
            kinds.append("banned_term")
        for k in kinds:
            report[k] += 1
        if kinds:
            report["defects"].append({"id": item.get("id"), "kinds": kinds})
    return report


def scan_defect_file(path):
    """JSON 파일 1개를 스캔한다. 파일 자체가 깨졌으면 parse_error 리포트로 격리한다."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = _json.load(fh)
    except Exception as exc:
        return {"enabled": True, "total": 0, "lt4_choices": 0, "duplicate": 0,
                "banned_term": 0, "invalid_answer": 0, "parse_error": 1,
                "defects": [{"id": None, "kinds": ["parse_error"], "error": type(exc).__name__}]}
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        data = data["items"]
    return scan_defects(data)

if __name__ == "__main__":
    import sys

    _args = sys.argv[1:]
    if len(_args) == 2 and _args[0] == '--scan':
        import json as _j
        _rep = scan_defect_file(_args[1])
        print(_j.dumps({k: v for k, v in _rep.items() if k != 'defects'}, ensure_ascii=False))
        print('defect_ids:', [d['id'] for d in _rep['defects'][:20]])
        raise SystemExit(0)
    if _args and _args not in (["-h"], ["--help"]):
        print("사용법: study_integrity_gate.py [-h|--help] (문항 무결성 검문 라이브러리라 직접 실행으로는 검수하지 않습니다)", file=sys.stderr)
        raise SystemExit(2)
    print("study_integrity_gate.py는 공부앱 문항 무결성 검문 라이브러리예요. 직접 실행으로는 아무것도 검수하지 않고, 앱 코드가 import해서 씁니다.")
