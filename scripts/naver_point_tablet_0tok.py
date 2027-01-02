#!/usr/bin/env python3
"""0-token Naver Pay daily point missions on droidpod-2 via shared device_core.py.
Rollback: NAVER_POINT_TABLET_V1=0
"""
import datetime, json, os, re, sys
sys.path.insert(0, "/home/fred9303/.hermes/scripts/zr_modules")
import device_core

TOKEN_FILE = "/home/fred9303/.hermes/state/.droidpod2_token.json"
LOG_FILE = "/home/fred9303/.hermes/state/naver_point_tablet_log.json"
POINT_URL = "https://point.pay.naver.com/"
ENABLED = os.environ.get("NAVER_POINT_TABLET_V1", "1") != "0"

def parse_point(tree):
    m = re.search(r'포인트\s*\|\s*([0-9,]+)\s*\|\s*원', tree or "")
    if not m:
        m = re.search(r'desc="포인트\s*([0-9,]+)\s*원"', tree or "")
    return int(m.group(1).replace(",", "")) if m else None

def main():
    if not ENABLED:
        print(json.dumps({"ok": True, "skipped": True, "reason": "NAVER_POINT_TABLET_V1=0"}))
        return 0
    max_clicks = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 5
    st_pre = device_core.get_status(TOKEN_FILE)
    if st_pre.get("screen_on") is True:
        print(json.dumps({"status": "skipped_screen_in_use", "ok": True}))
        return 0
    out = {
        "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "unknown",
        "before_point": None,
        "after_point": None,
        "delta": None,
        "results": [],
        "screen_locked_after": False,
        "final_screen_on": None,
    }
    with device_core.device_account_lock("droidpod-2", "naver_pay", timeout_sec=0):
        try:
            device_core.run_ts(TOKEN_FILE, "phone.globalAction('wake'); phone.sleep(1000); return true;", timeout=20)
            st0 = device_core.get_status(TOKEN_FILE)
            if st0.get("credential_required"):
                out["status"] = "auth_required"
                return 2
            r0 = device_core.run_ts(TOKEN_FILE, f"phone.openUrl('{POINT_URL}'); phone.sleep(3000); return phone.read({{ format: 'compact', max_nodes: 50 }});")
            tree0 = ((r0.get("result") or {}).get("tree")) or ""
            out["before_point"] = parse_point(tree0)
            if "Npay 포인트" not in tree0 and out["before_point"] is None:
                out["status"] = "selector_broken"
                return 1
            for idx in range(max_clicks):
                rl = device_core.run_ts(TOKEN_FILE, f"phone.openUrl('{POINT_URL}'); phone.sleep(2500); return phone.read({{ format: 'compact', max_nodes: 50 }});")
                tree = ((rl.get("result") or {}).get("tree")) or ""
                matches = re.findall(r'^\[(\d+)\]\s+View\s+.*클릭\s*15원.*$', tree, re.M)
                if not matches:
                    out["results"].append({"step": f"click15_{idx}", "status": "no_more_card"})
                    break
                nid = int(matches[0])
                rg = device_core.run_ts(TOKEN_FILE, f"phone.click({nid}); phone.sleep(2500); return phone.read({{ format: 'compact', max_nodes: 30 }});")
                mid_tree = ((rg.get("result") or {}).get("tree")) or ""
                ok_safe, reason = device_core.check_safe_label("포인트 받기")
                if not ok_safe or "포인트 받기" not in mid_tree:
                    out["results"].append({"step": f"click15_{idx}", "status": reason if not ok_safe else "no_claim_btn"})
                    break
                rc = device_core.run_ts(TOKEN_FILE, "phone.click({ desc: '포인트 받기', index: 0 }); phone.sleep(4500); phone.sleep(4000); return { claimed: true };", timeout=45)
                out["results"].append({"step": f"click15_{idx}", "ok": bool(rc.get("ok")), "status": "claimed_8.5s"})
            re_end = device_core.run_ts(TOKEN_FILE, f"phone.openUrl('{POINT_URL}'); phone.sleep(3000); return phone.read({{ format: 'compact', max_nodes: 50 }});")
            out["after_point"] = parse_point(((re_end.get("result") or {}).get("tree")) or "")
            if out["before_point"] is not None and out["after_point"] is not None:
                out["delta"] = out["after_point"] - out["before_point"]
                out["status"] = "success" if out["delta"] > 0 else "no_work"
            else:
                out["status"] = "selector_broken"
        finally:
            locked_ok, screen_on = device_core.lock_and_verify(TOKEN_FILE)
            out["screen_locked_after"] = locked_ok
            out["final_screen_on"] = screen_on
            device_core.atomic_write_json(LOG_FILE, out, mode=0o600)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["status"] in ("success", "no_work") else 1

if __name__ == "__main__":
    raise SystemExit(main())
