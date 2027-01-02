#!/usr/bin/env python3
"""상태 기반 0토큰 제미나이 앱 자동 호출기 (droidpod-2 + device_core).
새 [통합]_ASK_*.md 파일이 공동수거함에 있고 대응 REPLY가 없을 때만 화면을 깨워 1회 호출 후 즉시 잠근다.
롤백 스위치: GEMINI_PING_TABLET_V1=0
"""
import json, os, re, subprocess, sys, time
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
from zr_modules import device_core as dc

TOKEN_FILE = "/home/fred9303/.hermes/state/.droidpod2_token.json"
STATE_FILE = "/home/fred9303/.hermes/state/gemini_ping_tablet_state.json"
REMOTE_DIR = "jiwoo:헤르메스 프로젝트/05_시스템/공동수거함"
INPUT_RES_ID = "assistant_robin_input_collapsed_text_half_sheet"
SEND_PAT = r"\[(\d+)\][^\n]*(보내기|전송|Send|제출)"

def load_state():
    try:
        return json.load(open(STATE_FILE, encoding="utf-8"))
    except Exception:
        return {"pinged": {}}

def save_state(st):
    dc.atomic_write_json(STATE_FILE, st)

def list_pending_asks():
    p = subprocess.run(["rclone", "lsjson", REMOTE_DIR, "--files-only"], capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        return []
    files = json.loads(p.stdout or "[]")
    names = {f.get("Name", "") for f in files}
    st = load_state()
    pinged = st.get("pinged", {})
    pending = []
    for f in files:
        n = f.get("Name", "")
        if n.startswith("[통합]_ASK_") and n.endswith(".md"):
            reply_name = n.replace("[통합]_ASK_", "[제미나이]_REPLY_")
            if reply_name in names or reply_name + ".docx" in names:
                continue
            if n in pinged and not os.environ.get("FORCE_PING"):
                continue
            pending.append(n)
    return sorted(pending)

def ping_tablet(ask_names):
    msg = (
        f"Google Drive 헤르메스 프로젝트/05_시스템/공동수거함/ 폴더의 "
        f"{', '.join(ask_names[:3])} 파일을 읽고 지시대로(메타루프 5회·분자/분모·ENV=0·delete=0·무접촉 구역) "
        f"같은 폴더에 대응하는 [제미나이]_REPLY_... 파일로 저장해 줘."
    )
    js_msg = json.dumps(msg, ensure_ascii=False)
    with dc.device_account_lock("droidpod-2", "hjs9303@gmail.com"):
        try:
            dc.run_ts(TOKEN_FILE, "phone.globalAction('wake'); phone.sleep(800); return true;", timeout=20)
            dc.run_ts(TOKEN_FILE, "phone.openApp('com.google.android.apps.bard'); phone.sleep(1500); const s = phone.read({ format: 'compact', max_nodes: 20 }); if (s.ime_visible) { phone.globalAction('back'); phone.sleep(800); } return true;", timeout=25)
            rt = dc.run_ts(
                TOKEN_FILE,
                f"return phone.type({js_msg}, {{ target: {{ editable: true, res_id: '{INPUT_RES_ID}' }} }});",
                timeout=30,
            )
            if not rt.get("ok"):
                return {"ok": False, "stage": "set_text", "err": rt.get("error")}
            r_after = dc.run_ts(TOKEN_FILE, "phone.sleep(700); const s = phone.read({ format: 'compact', max_nodes: 20 }); if (s.ime_visible) { phone.globalAction('back'); phone.sleep(700); } return phone.read({ format: 'compact', max_nodes: 80 });", timeout=25)
            tree = (r_after.get("result") or {}).get("tree") or ""
            m_send = re.search(SEND_PAT, tree)
            if not m_send:
                return {"ok": False, "stage": "find_send"}
            rs = dc.run_ts(TOKEN_FILE, f"phone.click({int(m_send.group(1))}); phone.sleep(1500); return {{ sent: true, id: {int(m_send.group(1))} }};", timeout=25)
            return {"ok": bool(rs.get("ok")), "stage": "sent_click", "send_res": rs.get("result")}
        finally:
            lk = dc.lock_and_verify(TOKEN_FILE)
            print("FINAL_LOCK:", lk)

def main():
    if os.environ.get("GEMINI_PING_TABLET_V1", "1") == "0":
        print("ROLLBACK_SKIPPED: GEMINI_PING_TABLET_V1=0")
        return 0
    pending = list_pending_asks()
    if not pending:
        print("NO_PENDING_ASK")
        return 0
    if "--dry-run" in sys.argv:
        print("DRY_RUN_PENDING:", pending)
        return 0
    res = ping_tablet(pending)
    print("PING_RESULT:", json.dumps(res, ensure_ascii=False))
    if res.get("ok"):
        st = load_state()
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        for n in pending:
            st.setdefault("pinged", {})[n] = now
        save_state(st)
        print("STATE_SAVED:", len(pending))
        return 0
    return 1

if __name__ == "__main__":
    raise SystemExit(main())
