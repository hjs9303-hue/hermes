#!/usr/bin/env python3
import hashlib, json, pathlib, sys, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
STATE = pathlib.Path.home() / ".hermes/runtime/state/humetro_watch.json"
URL = "https://www.humetro.busan.kr/homepage/default/board/list.do?board_no=&category_cd=&conf_no=149&menu_no=1001060803"

def main():
    _watch_rc = 0
    try:
        html = urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent":"Mozilla/5.0"}), timeout=15).read().decode("utf-8", "ignore")
        # 261220-1118: 빈 응답을 정상 해시로 저장하지 않는다
        if not html.strip():
            raise ValueError("공고 페이지 응답이 비었어요")
        h = hashlib.sha256(html[:20000].encode()).hexdigest()[:16]
        # 261220-1118: 깨진·목록 상태는 빈 상태로 회복한다
        try:
            prev = json.loads(STATE.read_text()) if STATE.exists() else {}
        except Exception:
            prev = {}
        if not isinstance(prev, dict):
            prev = {}
        changed = prev.get("hash") and prev.get("hash") != h
        if changed:
            req = urllib.request.Request("http://127.0.0.1:8090/events", data=json.dumps({"from":"hermes","to":"pickle","type":"notice","title":"부교공 채용공고 페이지 변동 감지","body":URL}).encode(), headers={"Authorization":"Bearer " + _hs_read("factory_supervisor"),"Content-Type":"application/json"})
            urllib.request.urlopen(req, timeout=5)
            try:
                import ntfy_core_push
                ntfy_core_push.push_core(
                    "humetro",
                    "채용공고 변동 감지",
                    f"부산교통공사 채용공고 페이지 변동 감지\n{URL}",
                    dedup_key=f"humetro:{h}",
                )
            except Exception:
                pass
        # 261220-1118: 알림 성공 뒤에만 저장해 실패 시 다음 회차에 다시 알린다. 폴더가 없어도 만든다
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({"hash": h, "len": len(html)}))
        print(json.dumps({"ok": True, "hash": h, "changed": bool(changed)}))
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        _watch_rc = 1  # 261220-956: 공고 감시 실패도 성공 종료로 숨기지 않는다
    try:
        import study_live_sync
        _rc = study_live_sync.main()
        # 261220-956: 동기화 실패 반환값(둘 다 실패·화면복사 실패)을 성공 종료로 숨기지 않는다
        if _rc:
            print(json.dumps({"ok": False, "sync_error": "study_live_sync rc=%s" % _rc}))
            return int(_rc)
    except Exception as e:
        print(json.dumps({"ok": False, "sync_error": str(e)[:120]}))
        return 1
    return _watch_rc

if __name__ == "__main__":
    # 261220-399: 도움말/오타 인자에도 공고 페이지 조회·상태 저장·변동 알림·공부 동기화이 돌지 않게 (호출처는 무인자)
    _args = sys.argv[1:]
    _usage = "사용법: humetro_watch.py  (무인자만 부교공 공고 감시자 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    raise SystemExit(main())
