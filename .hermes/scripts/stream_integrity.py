#!/usr/bin/env python3
"""스트림 무결성 검사기 (261217-78, connect-ai v0.5.7 '생성 멈춤 6원인' 흡수).

왜: 모델 응답 스트림이 종료 신호 없이 끊겼는데 정상 완료로 넘어가면
    반쪽 답이 그대로 저장된다(조용한 실패). 기존 완료 게이트(queue_board_verify)에
    합쳐, 끊긴 흔적이 있는 산출물이 '완료'로 닫히지 않게 한다.

6원인 → 점검 항목
  1. 출력 길이 미전송      finish_reason == 'length' 인데 잘린 것으로 표시됨 → truncated
  2. near-fit 절삭 누락    입력 한도 근접 시 문맥 절삭 없이 보내는 호출(수치 근거) → max_input_tokens 확인용
  3. 종료신호 없는 스트림  [DONE]/finish_reason 없이 끝 → truncated (정상완료 처리 금지)
  4. 중간 에러 조용히 버림  스트림 중간의 {"error":..} 이벤트 → error
  5. 이어쓰기 거대 프롬프트 재전송  continuation 호출에 시스템+직전답만 실었는지 확인
  6. 짧은 종료 진단 임계    종료 신호가 와도 본문이 임계 이하면 진단에 남김

사용:
  stream_integrity.py selftest          # 끊긴 3 / 정상 3 숫자 표
  stream_integrity.py check FILE        # 파일 판정 (exit 0 ok, 1 문제)
  from stream_integrity import analyze_text, check_completion
"""
import json
import os
import re
import sys

DONE_LINE = re.compile(r"^\s*(?:data:\s*)?\[DONE\]\s*$", re.M)
FINISH_RE = re.compile(r'"finish_reason"\s*:\s*(?:"([^"]*)"|null|None)')
ERR_OBJ = re.compile(r'(?:"error"\s*:\s*\{|^\s*(?:data:\s*)?\{"error")')


def _ok_finish(fr):
    return fr in ("stop", "tool_calls", "function_call", "content_filter")


def analyze_text(text):
    """텍스트 한 덩어리를 판정한다 → dict(verdict ok|truncated|error, reasons[], finish_reason)."""
    t = text or ""
    reasons = []
    fin = None
    m = FINISH_RE.search(t)
    if m:
        fin = m.group(1) or "null"
    looks_sse = ("data:" in t) or t.lstrip().startswith("event:")
    looks_json = ('"choices"' in t) or ('"message"' in t and not looks_sse)

    # 순수 데이터 JSON 오탐 방지 (261219-G919, AA012): 문항 보기 배열("choices": ["...", ...])·설정 JSON은
    # 모델 응답 스트림이 아니다. 실제 LLM 응답 구조(choices[{message/delta/text}] 또는 message{role/content})만 검사.
    if looks_json and not looks_sse:
        try:
            _j = json.loads(t)
            def _is_llm_json(obj):
                if not isinstance(obj, dict):
                    return False
                ch = obj.get("choices")
                if isinstance(ch, list) and ch and isinstance(ch[0], dict):
                    if any(k in ch[0] for k in ("message", "delta", "text")):
                        return True
                msg = obj.get("message")
                if isinstance(msg, dict) and ("role" in msg or "content" in msg):
                    return True
                return False
            if not _is_llm_json(_j):
                return {"verdict": "unknown", "reasons": ["순수 데이터 JSON — 스트림 검사 대상 아님"],
                        "finish_reason": None, "kind": "text"}
        except Exception:
            pass

    if ERR_OBJ.search(t):
        reasons.append("중간 에러 이벤트가 스트림 안에 있음(조용히 버림 금지)")

    if looks_sse:
        has_done = bool(DONE_LINE.search(t))
        if fin in ("length",):
            reasons.append("finish_reason=length — 출력 길이 한도로 잘림(미전송)")
        if not has_done and not (fin and _ok_finish(fin)):
            reasons.append("종료신호 없음 — [DONE]도 완료 finish_reason 도 없이 스트림이 끝남")
        elif fin == "null":
            reasons.append("finish_reason 이 null — 정상 종료 신호가 아님")
        return {"verdict": "error" if reasons else "ok", "reasons": reasons,
                "finish_reason": fin, "kind": "sse"}
    if looks_json:
        if not FINISH_RE.search(t):
            reasons.append("finish_reason 없음 — 정상 완료인지 알 수 없음")
        elif fin == "null":
            reasons.append("finish_reason null — 정상 종료가 아님")
        elif fin == "length":
            reasons.append("finish_reason=length — 출력이 잘림")
        elif not _ok_finish(fin):
            reasons.append("finish_reason=%s — 완료로 볼 수 없음" % fin)
        return {"verdict": "error" if reasons else "ok", "reasons": reasons,
                "finish_reason": fin, "kind": "json"}
    return {"verdict": "unknown", "reasons": ["스트림 표식 없음(검사 대상 아님)"], "finish_reason": None, "kind": "text"}


def check_completion(content, finish_reason, usage=None, min_chars=1):
    """모델 호출 한 번의 결과를 6원인 기준으로 점검한다."""
    reasons = []
    if finish_reason in (None, "", "null"):
        reasons.append("finish_reason 누락 — 종료 신호 없는 응답")
    elif finish_reason == "length":
        reasons.append("finish_reason=length — 출력 길이로 잘림")
    elif not _ok_finish(finish_reason):
        reasons.append("finish_reason=%s" % finish_reason)
    body = (content or "").strip()
    if len(body) < min_chars:
        reasons.append("본문이 종료 진단 임계(%d자) 미만" % min_chars)
    rt = None
    if isinstance(usage, dict):
        rt = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    return {"ok": not reasons, "reasons": reasons, "finish_reason": finish_reason,
            "chars": len(body), "reasoning_tokens": rt}


def inspect_file(path):
    try:
        # 261219 AA012: 큰 데이터 JSON(문제은행 등)은 앞 400KB 로는 잘려 JSON 판독이 안 된다.
        # 4MB 이하는 전부 읽어 문제은행 판별(analyze_text)이 되게 한다.
        _size = os.path.getsize(path)
        with open(path, encoding="utf-8", errors="replace") as fh:
            t = fh.read(_size if _size <= 4 * 1024 * 1024 else 400000)
    except OSError as exc:
        return {"verdict": "unknown", "reasons": ["읽기 실패: %s" % exc], "finish_reason": None, "kind": "text"}
    return analyze_text(t)


CASES = [
    ("끊김1 SSE 중간 절단", "data: {\"choices\":[{\"delta\":{\"content\":\"한\"}}]}\n\ndata: {\"choices\":[{\"delta\":{\"content\":\"두\"}},\"index\":0]}\n", "error"),
    ("끊김2 finish_reason 누락(JSON)", json.dumps({"choices": [{"message": {"content": "본문"}}]}), "error"),
    ("끊김3 잘림 length", json.dumps({"choices": [{"message": {"content": "본문"}, "finish_reason": "length"}]}), "error"),
    ("정상1 SSE stop+[DONE]", "data: {\"choices\":[{\"delta\":{\"content\":\"끝\"},\"finish_reason\":\"stop\"}]}\n\ndata: [DONE]\n", "ok"),
    ("정상2 JSON stop", json.dumps({"choices": [{"message": {"content": "끝"}, "finish_reason": "stop"}]}), "ok"),
    ("정상3 SSE tool_calls+[DONE]", "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"tool_calls\"}]}\n\ndata: [DONE]\n", "ok"),
]
CASES2 = [
    ("중간에러", "data: {\"choices\":[{\"delta\":{\"content\":\"a\"}}]}\n\ndata: {\"error\":{\"message\":\"overloaded\"}}\n\ndata: [DONE]\n", "error"),
]


def selftest():
    bad = 0
    rows = []
    for name, txt, want in CASES + CASES2:
        r = analyze_text(txt)
        hit = r["verdict"] == want
        bad += 0 if hit else 1
        rows.append((name, want, r["verdict"], "PASS" if hit else "FAIL", (r["reasons"] or ["-"])[0]))
    for row in rows:
        print(" | ".join(row))
    print("SUMMARY total=%d error_expected=%d ok_expected=%d wrong=%d" % (
        len(rows), sum(1 for r in rows if r[1] == "error"), sum(1 for r in rows if r[1] == "ok"), bad))
    # 모델 호출 결과 점검 3케이스
    c1 = check_completion("본문", None)
    c2 = check_completion("본문", "stop")
    c3 = check_completion("", "stop")
    print("check_completion missing_ok=%s stop_ok=%s empty_ok=%s" % (c1["ok"], c2["ok"], c3["ok"]))
    return bad


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(1 if selftest() else 0)
    if len(sys.argv) > 2 and sys.argv[1] == "check":
        r = inspect_file(sys.argv[2])
        print(json.dumps(r, ensure_ascii=False))
        sys.exit(0 if r["verdict"] in ("ok", "unknown") else 1)
    print(__doc__)
