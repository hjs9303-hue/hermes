#!/usr/bin/env python3
# 261220-1281: 도움말·모르는 인자에는 실제 브리핑을 보내지 않고, 빈 스냅샷·빈 응답은 실패로 알린다
# 261220-1810A: 스냅샷을 먼저 자르지 않고 모양 확인 뒤 자르며, 오류 모양은 성공으로 출력하지 않는다
import json, sys, urllib.request

def _check_snapshot(text):
    if not text or not text.strip():
        raise ValueError("투자 스냅샷이 비어 있어요")
    data = json.loads(text)
    if not isinstance(data, dict) or not data or data.get("ok") is False or data.get("error"):
        raise ValueError("투자 스냅샷 모양이 달라요")
    return text[:1800]

def _check_response(text):
    if not text or not text.strip():
        raise ValueError("브리핑 응답이 비어 있어요")
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if isinstance(data, dict) and (data.get("ok") is False or data.get("error")):
        raise ValueError("브리핑 응답이 오류예요")
    return text

def main(snap_loader=None, brief_sender=None):
    try:
        raw = snap_loader() if snap_loader else urllib.request.urlopen(
            "http://127.0.0.1:8082/api/home/snapshot", timeout=5).read().decode()
        snap = _check_snapshot(raw)
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    try:
        if brief_sender:
            out = brief_sender(snap)
        else:
            from hermes_secrets import read as _hs_read
            headers = {"Authorization": "Bearer " + _hs_read("factory_supervisor"),
                       "Content-Type": "application/json"}
            req = urllib.request.Request(
                "http://127.0.0.1:8090/ask-moa",
                data=json.dumps({"prompt": f"다음 투자 대시보드 스냅샷을 보고 오늘 핵심 포인트 3줄 브리핑해줘:\n{snap}"}).encode(),
                headers=headers)
            out = urllib.request.urlopen(req, timeout=45).read().decode()
        print(_check_response(out))
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    _args = sys.argv[1:]
    _usage = "사용법: market_close_brief.py  (무인자만 장마감 브리핑 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); sys.exit(0)
    if _args:
        print(_usage, file=sys.stderr); sys.exit(2)
    sys.exit(main())
