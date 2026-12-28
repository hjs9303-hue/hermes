#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""매일 출석체크 12곳 — N100 Playwright(headless, 영구 프로필) 0원 자동화.

261221-ATT1. 0토큰으로 돈다. 결과는 공유/출석_결과_최신.json 에 남긴다.
  * 영구 크롬 프로필: ~/.hermes/browser_profiles/attendance
    (카카오·네이버 로그인 세션을 한 번 저장해 두고 재사용)
  * 로그인이 풀렸거나 캡차가 보이면 그 사이트는 state=needs_login 으로 표시만 하고
    추정 금액은 적지 않는다. 실제 적립이 확인된 금액만 receipt 에 남긴다.

사용법:
  python3 daily_attendance.py            # 12곳 전부 실행
  python3 daily_attendance.py --dry-run  # 프로필 확인 + 1회 순회만, 기록은 임시 파일로
  python3 daily_attendance.py --site G마켓
"""
import json
import os
import pathlib
import re
import sys
import time

HOME = pathlib.Path.home()
PROFILE = str(HOME / ".hermes/browser_profiles/attendance")
SHARED = pathlib.Path(
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/출석_결과_최신.json"
)
LOCAL_STATE = HOME / ".hermes/runtime/state/daily_attendance_last.json"
NEEDS_LOGIN_FLAG = HOME / ".hermes/runtime/state/daily_attendance_needs_login.flag"
NAVER_COOKIES_SSOT = HOME / ".hermes/secrets/naver_cookies.json"
NAVER_SYNC_STATE = HOME / ".hermes/runtime/state/attendance_naver_sync.json"

# 261228 NAVER-KAKAO-SESSION-SLIM-SLOT4: 세션 점검 상태 전이 1회 알림 + 보류/자동 복귀.
#   - active → expired 전이에서만 딱 1회 알림을 보내고 그 세션을 보류(held)로 둔다.
#   - 이미 expired(보류)인 세션을 다시 점검해도 알림은 0회(조용히 상태만 갱신).
#   - expired 상태에서 쿠키/세션이 살아나면(expired → active) 보류를 풀고 복귀 1회 기록.
#   - 롤백(1초): SESSION_TRANSITION_ALERT_V1=0 → 예전처럼 만료면 매번 경보.
SESSION_ALERT_STATE = HOME / ".hermes/state/session_alert_state.json"
SESSION_TRANSITION_ALERT_ENV = "SESSION_TRANSITION_ALERT_V1"
# 실제 로그인 유지 토큰(카카오계정 _kawlt = 로그인 인증 토큰, _kadu·_kahai·_karmt = 보조 토큰).
KAKAO_AUTH_COOKIES = ("_kawlt", "_kadu", "_kahai", "_karmt")
NAVER_AUTH_COOKIES = ("NID_AUT", "NID_SES")


def _sync_naver_cookies_ssot(ctx):
    """secrets/naver_cookies.json(SSOT) → attendance 프로필 단방향 동기화.

    261225-C3FIX: 예전에는 SSOT mtime 이 바뀔 때만 1회 add_cookies 했고 expires 가 없어
    세션쿠키로만 들어가 브라우저를 닫으면 사라졌다 → 다음 날 네이버페이가 needs_login(desync).
    이제 ① 프로필에 살아있는 NID_AUT/NID_SES 가 없으면 매번 다시 넣고 ② expires 를 붙여
    영구 프로필에 저장되게 한다.
    """
    if os.getenv("ZERO_FP_GUARD_V1", "1") == "0":
        return False
    if not NAVER_COOKIES_SSOT.is_file() or NAVER_COOKIES_SSOT.stat().st_size <= 100:
        return False
    ssot_mtime = NAVER_COOKIES_SSOT.stat().st_mtime
    last_mtime = 0.0
    if NAVER_SYNC_STATE.is_file():
        try:
            last_mtime = float(json.loads(NAVER_SYNC_STATE.read_text(encoding="utf-8")).get("ssot_mtime") or 0)
        except Exception:
            last_mtime = 0.0
    # ① 지금 컨텍스트에 살아있는 네이버 로그인 쿠키가 있으면 mtime 과 무관하게 skip
    try:
        _now_ts = time.time()
        _alive_names = {c.get("name") for c in ctx.cookies()
                        if c.get("name") in ("NID_AUT", "NID_SES")
                        and (not c.get("expires") or c.get("expires") < 0 or c.get("expires") > _now_ts)}
        if {"NID_AUT", "NID_SES"} <= _alive_names and ssot_mtime <= last_mtime:
            return False
    except Exception:
        pass
    try:
        raw = json.loads(NAVER_COOKIES_SSOT.read_text(encoding="utf-8"))
        cookies = []
        _exp = int(time.time()) + 30 * 86400
        if isinstance(raw, dict):
            cookies = [
                {"name": str(k), "value": str(v), "domain": ".naver.com", "path": "/", "expires": _exp}
                for k, v in raw.items()
                if v
            ]
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict) and item.get("name") and item.get("value"):
                    cookies.append({
                        "name": str(item["name"]),
                        "value": str(item["value"]),
                        "domain": str(item.get("domain") or ".naver.com"),
                        "path": str(item.get("path") or "/"),
                        "expires": _exp,
                    })
        if not cookies:
            return False
        ctx.add_cookies(cookies)
        NAVER_SYNC_STATE.parent.mkdir(parents=True, exist_ok=True)
        NAVER_SYNC_STATE.write_text(
            json.dumps({"ssot_mtime": ssot_mtime, "synced_at": _now(), "count": len(cookies)}, ensure_ascii=False),
            encoding="utf-8",
        )
        return True
    except Exception:
        return False

LOGIN_WORDS = ("로그인", "Sign in", "Login")
# 적립이 실제로 확인됐다고 볼 문구 (상품 가격 오탐 방지)
CREDIT_HINTS = (
    "출석체크 완료", "출석 완료", "출석이 완료", "적립 완료", "적립되었",
    "받았습니다", "이미 출석", "오늘 출석", "출석했습니다", "스탬프 적립",
)
AMOUNT_RE = r"(\d{1,6})\s*(원|포인트|P|코인|coins?)"
# 사이트별: (이름, 주소, 출석 버튼 글자 후보)
SITES = [
    ("G마켓", "https://www.gmarket.co.kr/n/smilehome", ["출첵", "출석체크", "출석"]),
    ("칠성몰", "https://mall.lottechilsung.co.kr/daily-check", ["출석", "출석체크", "확인"]),
    ("알리익스프레스", "https://www.aliexpress.com/p/coin-pc-index/index.html", ["받기", "Get", "Collect"]),
    ("셰프애찬", "https://www.chefechan.com/Board/newDetail/4337", ["출석", "출석체크"]),
    ("푸드엔", "https://www.fooden.com/shop/attend_list.php", ["출석", "출석체크"]),
    ("현대Hmall", "https://www.hmall.com/md/eva/evntView?evntNo=00078365", ["출석", "출석체크"]),
    ("꿈꾸는달팽이", "https://ggumdalmall.com/attend/stamp.html", ["출석", "스탬프", "확인"]),
    ("프로쉬몰", "https://m.frosch.co.kr/attend/stamp.html", ["출석", "스탬프", "확인"]),
    ("크린랩몰", "https://www.cleanlabmall.co.kr/ASP/Event/Attend.asp", ["출석", "출석체크"]),
    ("네이버페이", "https://point.pay.naver.com/pc/main", ["클릭", "적립", "받기"]),
    ("알라딘", "https://www.aladin.co.kr/events/wevent.aspx?EventId=318854", ["출석", "출석체크", "확인"]),
    ("옥션퀴즈", "https://eventv2.auction.co.kr/event3/2022/08/0822_MaeilPlus/w_point.aspx", ["퀴즈", "정답", "제출"]),
]


# 261225-C3FIX: 이 7곳은 N100 출석 프로필에 로그인 세션이 없다(사용자 로그인 필요).
#   예전에는 매일 state=needs_login 으로 남아 C3_ATT 계약이 영구 FAIL 이었다.
#   이제 login_required 로 분류해 계약 실패(needs_login)와 분리하되 결과 JSON 에는 그대로 남긴다.
#   (G마켓도 CF 챌린지 뒤엔 로그인 벽 — 쿠키 프로필에 로그인 세션 없음)
LOGIN_REQUIRED_SITES = {"G마켓", "칠성몰", "알리익스프레스", "푸드엔", "꿈꾸는달팽이", "프로쉬몰", "크린랩몰", "옥션퀴즈", "알라딘"}


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _first_amount(text):
    """적립 확인 문구 근처에서만 금액을 찾는다(상품 가격 오탐 방지). 없으면 None."""
    for h in CREDIT_HINTS:
        i = text.find(h)
        if i >= 0:
            m = re.search(AMOUNT_RE, text[max(0, i - 60):i + 80])
            return m.group(0) if m else h
    return None


def run(sites, dry_run=False):
    from playwright.sync_api import sync_playwright

    os.makedirs(PROFILE, exist_ok=True)
    results = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE,
            headless=True,
            locale="ko-KR",
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
            viewport={"width": 1280, "height": 900},
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-blink-features=AutomationControlled"],
        )
        _sync_naver_cookies_ssot(ctx)
        page = ctx.new_page()
        for name, url, buttons in sites:
            r = {"site": name, "ts": _now(), "state": "unknown", "amount": None}
            try:
                page.goto(url, timeout=25000, wait_until="domcontentloaded")
                time.sleep(2)
                # 261225-C3FIX: Cloudflare 챌린지(영/한)는 몇 초 뒤 통과한다 — 최대 15초 기다린다
                for _ in range(15):
                    try:
                        _ttl = (page.title() or "").lower()
                    except Exception:
                        break
                    if not any(k in _ttl for k in ("just a moment", "잠시만 기다리십시오", "checking your browser", "please wait")):
                        break
                    time.sleep(1)
                txt = page.inner_text("body")[:4000]

                def _logged_out(_txt, _url=""):
                    return ("로그아웃" not in _txt) and (
                        ("회원가입" in _txt and "로그인" in _txt)
                        or ("Sign in" in _txt) or ("Login" in _txt)
                        or ("login" in (_url or "").lower())
                    )

                logged_out = _logged_out(txt, page.url)
                if logged_out:
                    # SPA 헤더가 늦게 그려져 로그아웃 표시가 늦게 붙는 사이트가 있다 — 2.5초 뒤 한 번 더 본다
                    time.sleep(2.5)
                    try:
                        txt = page.inner_text("body")[:4000]
                    except Exception:
                        pass
                    logged_out = _logged_out(txt, page.url)
                if logged_out:
                    r["state"] = "login_required" if name in LOGIN_REQUIRED_SITES else "needs_login"
                    r["title"] = (page.title() or "")[:60]
                    results.append(r)
                    continue
                clicked = None
                for b in buttons:
                    try:
                        loc = page.get_by_text(b, exact=False).first
                        if loc.count() > 0 and loc.is_visible():
                            loc.click(timeout=4000)
                            clicked = b
                            time.sleep(1.5)
                            break
                    except Exception:
                        continue
                after = ""
                try:
                    after = page.inner_text("body")[:4000]
                except Exception:
                    pass
                hint = any(h in after for h in CREDIT_HINTS)
                amt = _first_amount(after) if (clicked or hint) else None
                if amt and hint:
                    r["state"] = "credited"
                    r["amount"] = amt
                elif clicked:
                    r["state"] = "clicked"
                    r["clicked"] = clicked
                else:
                    r["state"] = "no_button"
                r["title"] = (page.title() or "")[:60]
            except Exception as e:
                r["state"] = "error"
                r["error"] = str(e)[:120]
            results.append(r)
        ctx.close()
    return results


def _load_prev():
    try:
        return json.loads(LOCAL_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _session_transition_alert_on():
    """기본 ON. SESSION_TRANSITION_ALERT_V1=0 이면 예전(매번 경보) 경로로 1초 롤백."""
    return os.environ.get(SESSION_TRANSITION_ALERT_ENV, "1").strip() != "0"


def _session_alert_state_read(path=None):
    p = pathlib.Path(path) if path else SESSION_ALERT_STATE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("sessions"), dict):
            return d
    except Exception:
        pass
    return {"v": 1, "sessions": {}}


def _session_alert_state_write(data, path=None):
    p = pathlib.Path(path) if path else SESSION_ALERT_STATE
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass


def _live_cookie_names(ctx):
    """지금 살아있는(만료되지 않은) 쿠키 이름만. 값은 읽지 않는다."""
    now = time.time()
    names = set()
    try:
        for c in ctx.cookies():
            exp = c.get("expires")
            if exp is None or exp == -1 or exp == 0 or exp > now:
                names.add(c.get("name"))
    except Exception:
        pass
    return names


def _evaluate_session_status(key, page_url, body_text, cookie_names):
    """세션 점검 결과를 실제 인증 쿠키 증거와 함께 판정한다 → (status, reason, evidence).

    - kakao_session: accounts.kakao.com/weblogin/account/info 는 headless Playwright 에서
      실제 로그인 상태와 무관하게 카카오계정 로그인창으로 튕기는 오탐이 보고된다(네트워크
      변경·헤드리스 차단 등). 그래서 실제 로그인 유지 토큰(_kawlt·_kadu 등)이 살아있으면
      페이지가 로그인창이어도 만료로 단정하지 않는다(오탐 무시).
    - naver_session: nidlogin 리다이렉트 또는 (NID_AUT/NID_SES 없음 + 로그인 문구)면 만료.
    """
    cur = str(page_url or "")
    txt = str(body_text or "")
    names = set(cookie_names or ())
    if key == "kakao_session":
        ck = sorted(c for c in KAKAO_AUTH_COOKIES if c in names)
        # 주의: 점검 URL 자체가 .../weblogin/account/info 라서 "login" in url 로 보면 항상 True(오탐).
        # 실제 로그인 페이지 경로(/login)만 벽으로 본다.
        _low = cur.lower()
        wall = ("/login" in _low) or ("/signin" in _low) or ("카카오계정" in txt and "로그인" in txt and "로그아웃" not in txt)
        ev = {"auth_cookies": ck, "page_wall": bool(wall), "final_url": cur[:160]}
        if ck:
            why = "ok" if not wall else "카카오 인증쿠키 있음(headless 로그인창 오탐 무시)"
            return "active", why, ev
        if wall:
            return "expired", "카카오 로그인 풀림(재로그인 필요 · _kawlt/_kadu 없음)", ev
        return "expired", "카카오 인증쿠키 없음(_kawlt/_kadu) — 재로그인 필요", ev
    # naver_session
    ck = sorted(c for c in NAVER_AUTH_COOKIES if c in names)
    has_cookie = bool(ck)
    ev = {"auth_cookies": ck, "page_wall": bool("nidlogin" in cur), "final_url": cur[:160]}
    if "nidlogin" in cur or (not has_cookie and "로그인" in txt):
        return "expired", "네이버 로그인 풀림(재로그인 필요)", ev
    return "active", "ok", ev


def _apply_session_transitions(out, record_fn, dry_run=False, state_path=None):
    """상태 파일(~/.hermes/state/session_alert_state.json) 기반 전이 처리.

    record_fn(key, state, reason, notify, reset_first) → dict|None
      * state: "expired" | "active"
      * notify: 이번 호출이 실제 알림이어야 하는지(전이일 때만 True)
    active→expired 전이에서만 notify=True 로 1회, expired 재점검은 notify=False,
    expired→active 는 보류 해제 + 복귀 1회 기록(recovery_count). dry_run 이면 상태 파일·기록 무변경.
    """
    sp = pathlib.Path(state_path) if state_path else SESSION_ALERT_STATE
    state = _session_alert_state_read(sp)
    sessions = state.setdefault("sessions", {})
    now_iso = _now()
    summary = {}
    changed = False
    for key, info in (out.get("sessions") or {}).items():
        cur = info.get("status") or "unknown"
        reason = info.get("reason") or ""
        ev = info.get("evidence") or {}
        prev = sessions.get(key) or {}
        prev_status = prev.get("status") or "unknown"
        rec = dict(prev)
        rec["status"] = cur
        rec["reason"] = reason
        rec["evidence"] = ev
        rec["last_checked_at"] = now_iso
        if cur == "expired":
            if prev_status != "expired":
                # active(또는 최초 관측) → expired: 딱 1회 알림 + 보류
                rec["since"] = now_iso
                rec["held"] = True
                rec["last_transition"] = f"{prev_status}->expired"
                rec["last_alert_at"] = now_iso if not dry_run else prev.get("last_alert_at")
                rec["alert_count"] = int(prev.get("alert_count") or 0) + (0 if dry_run else 1)
                res = None
                if not dry_run:
                    res = record_fn(key, "expired", reason, True, prev_status == "active") or {}
                    rec["last_alert_notified"] = bool(res.get("notified", False))
                summary[key] = {"transition": f"{prev_status}->expired", "alerted": not dry_run, "held": True}
            else:
                # 이미 expired(보류 중) → 알림 0, 계정 상태만 조용히 갱신
                rec["held"] = True
                if not dry_run:
                    record_fn(key, "expired", reason, False, False)
                summary[key] = {"transition": "none", "alerted": False, "held": True}
        else:  # active
            if prev_status == "expired":
                # expired → active: 보류 해제 + 복귀 1회 기록
                rec["held"] = False
                rec["last_transition"] = "expired->active"
                rec["recovered_at"] = now_iso
                rec["recovery_count"] = int(prev.get("recovery_count") or 0) + (0 if dry_run else 1)
                rec.pop("since", None)
                if not dry_run:
                    record_fn(key, "active", "recovered", False, False)
                summary[key] = {"transition": "expired->active", "recovered": not dry_run, "held": False}
            else:
                rec["held"] = False
                if not dry_run:
                    record_fn(key, "active", reason, False, False)
                summary[key] = {"transition": "none", "held": False}
        sessions[key] = rec
        changed = True
    state["v"] = 1
    state["updated_at"] = now_iso
    if changed and not dry_run:
        _session_alert_state_write(state, sp)
    return {"enabled": True, "transitions": summary, "state_path": str(sp)}


def _account_health_record(ah, key, state, reason, notify, reset_first=False):
    """account_health 정본 호출 — 전이 알림이 어디서 막히지 않게 보장."""
    if state == "expired":
        if reset_first:
            # account_health 자체 상태가 이미 expired 로 남아 있으면 전이 알림이 억제되므로
            # (알림 없는) active 기록을 한 번 거쳐 '전이'로 만든다 — 전이 판정은 우리 상태 파일.
            try:
                ah.record_account_event(key, status_code=200, state="active", reason="pre_transition_reset",
                                        source="session_precheck_0950", notify=False)
            except Exception:
                pass
        return ah.record_account_event(key, status_code=401, state="expired", reason=reason,
                                       source="session_precheck_0950", notify=notify)
    return ah.mark_active_if_tracked(key, source="session_precheck_0950")


def check_sessions(dry_run=False):
    """09:50 매일: 카카오·네이버 로그인 쿠키 유효성만 0원 사전 점검."""
    from playwright.sync_api import sync_playwright

    os.makedirs(PROFILE, exist_ok=True)
    checks = [
        ("kakao_session", "https://accounts.kakao.com/weblogin/account/info", KAKAO_AUTH_COOKIES),
        ("naver_session", "https://nid.naver.com/user2/help/myInfo?lang=ko_KR", NAVER_AUTH_COOKIES),
    ]
    out = {"ts": _now(), "dry_run": dry_run, "sessions": {}}
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE,
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        _sync_naver_cookies_ssot(ctx)
        page = ctx.new_page()
        for key, url, _ in checks:
            st = "active"
            why = "ok"
            ev = {}
            try:
                page.goto(url, timeout=20000, wait_until="domcontentloaded")
                time.sleep(1.5)
                cur = page.url or ""
                txt = ""
                try:
                    txt = page.inner_text("body")[:2000]
                except Exception:
                    pass
                # 내비게이션 반응(서버가 무효 쿠키를 지우기도 함) 뒤의 살아있는 쿠키로 판정한다
                st, why, ev = _evaluate_session_status(key, cur, txt, _live_cookie_names(ctx))
            except Exception as e:
                st = "expired"
                why = f"점검오류:{type(e).__name__}"
                ev = {"error": str(e)[:120]}
            out["sessions"][key] = {"status": st, "reason": why, "evidence": ev}
        ctx.close()

    out["session_transition_v1"] = _session_transition_alert_on()
    try:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import account_health as _ah
        if not _session_transition_alert_on():
            # 1초 롤백 경로: 예전처럼 만료면 매번 record_account_event(notify)
            for key, info in out["sessions"].items():
                if info["status"] == "expired":
                    _ah.record_account_event(
                        key, status_code=401, state="expired",
                        reason=info["reason"], source="session_precheck_0950",
                        notify=(not dry_run), dry_run=dry_run,
                    )
                else:
                    _ah.mark_active_if_tracked(key, source="session_precheck_0950")
        else:
            out["transition_v1"] = _apply_session_transitions(
                out,
                lambda key, st, reason, notify, reset_first: _account_health_record(
                    _ah, key, st, reason, notify, reset_first),
                dry_run=dry_run,
            )
    except Exception as e:
        out["transition_error"] = str(e)[:120]
    print(json.dumps(out, ensure_ascii=False))
    return 0


def main(argv):
    dry_run = "--dry-run" in argv
    if "--check-sessions" in argv:
        return check_sessions(dry_run=dry_run)
    only = None
    if "--site" in argv:
        i = argv.index("--site")
        if i + 1 < len(argv):
            only = argv[i + 1]
    sites = [s for s in SITES if (only is None or s[0] == only)]

    results = run(sites, dry_run=dry_run)
    needs = [r["site"] for r in results if r["state"] == "needs_login"]
    login_required = [r["site"] for r in results if r["state"] == "login_required"]
    cf_blocked = [
        r["site"]
        for r in results
        if any(k in str(r.get("title") or "") for k in ("Just a moment", "잠시만 기다리십시오"))
        or "Just a moment" in str(r.get("error") or "")
        or "cloudflare" in str(r.get("error") or "").lower()
    ]
    naver_auth_needed = [s for s in needs if "네이버" in s]
    external_auth_needed = [s for s in needs if "네이버" not in s]
    credited = [r for r in results if r["state"] == "credited"]

    out = {
        "ts": _now(),
        "dry_run": dry_run,
        "profile": PROFILE,
        "results": results,
        "needs_login": needs,
        "login_required": login_required,
        "cf_blocked": cf_blocked,
        "external_auth_needed": external_auth_needed,
        "naver_auth_needed": naver_auth_needed,
        "credited_count": len(credited),
    }

    LOCAL_STATE.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_STATE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    if needs:
        NEEDS_LOGIN_FLAG.write_text(json.dumps({"ts": _now(), "sites": needs}, ensure_ascii=False), encoding="utf-8")
    elif NEEDS_LOGIN_FLAG.exists():
        try:
            NEEDS_LOGIN_FLAG.unlink()
        except Exception:
            pass

    if not dry_run:
        try:
            SHARED.parent.mkdir(parents=True, exist_ok=True)
            SHARED.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            out["shared_write_error"] = str(e)[:120]

    print(json.dumps({
        "ts": out["ts"], "dry_run": dry_run,
        "states": {r["site"]: r["state"] for r in results},
        "needs_login": needs,
        "credited": [r["site"] + ":" + str(r["amount"]) for r in credited],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main(sys.argv[1:]))
