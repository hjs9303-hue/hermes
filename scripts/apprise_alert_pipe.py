#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""apprise_alert_pipe.py — Apprise 0원 긴급 푸시 출력 파이프라인.

긴급 이벤트 3종
  ① humetro : 부산교통공사 채용게시판에 새 '운전직(운전분야) 채용공고' 또는 새 채용공고 감지
  ② docker  : 도커 컨테이너가 실행 중 → Down(exited/restarting) 또는 unhealthy 로 바뀜
  ③ watchlist : 관심종목 급등·급락(기본 주식 5%·코인 7%, 직전 관측가 대비) / RSI 과열(≥70)·과매도(≤30)

채널 자동 탐색(비밀 값은 출력·저장하지 않음)
  - ~/.hermes/.env 의 알림 관련 키(TELEGRAM_BOT_TOKEN·TELEGRAM_ADMIN_CHAT_ID·GOTIFY_URL·GOTIFY_TOKEN·
    NTFY_URL·NTFY_TOPIC·DISCORD_WEBHOOK_URL·SLACK_WEBHOOK_URL·APPRISE_URLS) — 현재 .env 에 없으면 통과
  - ~/.secret (TELEGRAM_ADMIN_CHAT_ID=...), ~/.hermes/resources/secrets/telegram/bots/*.secret +
    resources/config/*_channels.json (텔레그램 봇 토큰 + 지우 DM chat_id)
  - 로컬 ntfy(ntfy_core_push.ntfy_health_url() 200 이면) → ntfy_core_push.apprise_url("jiwoo-alert")
  - 설정 파일 ~/.hermes/config/apprise_alert_config.json (선택): ignore_containers, 임계값, cooldown

사용 예
  python3 apprise_alert_pipe.py --dry-run            # 탐색 채널·감지 이벤트만 출력(발송 없음)
  python3 apprise_alert_pipe.py --dry-run --simulate all
  python3 apprise_alert_pipe.py --selftest           # 로컬 임시 HTTP 싱크로 Apprise 실제 전달 검증
  python3 apprise_alert_pipe.py --json               # 실제 실행(timer_hub 15m)
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

HOME = pathlib.Path("/home/fred9303")
HERMES = HOME / ".hermes"
STATE_PATH = HERMES / "state" / "apprise_alert_pipe.json"
CONFIG_PATH = HERMES / "config" / "apprise_alert_config.json"
ENV_PATH = HERMES / ".env"
SECRET_FILE = HOME / ".secret"
TG_BOTS_DIR = HERMES / "resources" / "secrets" / "telegram" / "bots"
TG_CONF_DIR = HERMES / "resources" / "config"

HUMETRO_STATE = HERMES / "runtime" / "state" / "humetro_watch.json"
HUMETRO_URL = ("https://www.humetro.busan.kr/homepage/default/board/list.do"
               "?board_no=&category_cd=&conf_no=149&menu_no=1001060803")
INVEST_BOARD = HERMES / "state" / "invest_entry_board.json"
DOCKER_SUMMARY = HERMES / "state" / "docker_ops_summary.json"

KST = timezone(timedelta(hours=9))
DEFAULT_CONFIG = {
    "ignore_containers": [],
    "move_pct_stock": 5.0,
    "move_pct_crypto": 7.0,
    "rsi_hot": 70.0,
    "rsi_cold": 30.0,
    "night_quiet": True,
    "cooldown_sec": {"humetro": 6 * 3600, "docker": 30 * 60, "watchlist": 6 * 3600, "masters": 3600},
}


def _now() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _is_night_quiet() -> bool:
    """야간 무음(기존 ntfy_core_push / 교번 리듬 가드 기준). 실패 시 22~08 KST."""
    try:
        import ntfy_core_push

        return bool(ntfy_core_push.is_night_quiet())
    except Exception:
        h = datetime.now(KST).hour
        return h >= 22 or h < 8


def _read_json(path: pathlib.Path, default=None):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _atomic_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    cfg["cooldown_sec"] = dict(DEFAULT_CONFIG["cooldown_sec"])
    d = _read_json(CONFIG_PATH, None)
    if isinstance(d, dict):
        for k, v in d.items():
            if k == "cooldown_sec" and isinstance(v, dict):
                cfg["cooldown_sec"].update({k2: float(v2) for k2, v2 in v.items() if isinstance(v2, (int, float))})
            else:
                cfg[k] = v
    return cfg


def _load_state() -> dict:
    st = _read_json(STATE_PATH, None)
    if not isinstance(st, dict):
        st = {}
    st.setdefault("schema", "apprise_alert_pipe.v1")
    st.setdefault("dedup", {})
    st.setdefault("sent", [])
    st.setdefault("humetro", {})
    st.setdefault("docker", {})
    st.setdefault("watchlist", {"prices": {}})
    return st


def _load_env(path: pathlib.Path = ENV_PATH) -> dict:
    env: dict[str, str] = {}
    try:
        for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


# ───────────────────────── 채널 자동 탐색 (비밀 값 비출력) ─────────────────────────
def _mask_tail(s: str, keep: int = 3) -> str:
    s = str(s or "")
    return ("…" + s[-keep:]) if len(s) > keep else "…"


def _parse_kv_file(path: pathlib.Path) -> dict:
    out: dict[str, str] = {}
    try:
        for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            if "=" in ln:
                k, v = ln.split("=", 1)
                out[k.strip().upper()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def _tg_bot_token(name: str) -> str:
    p = TG_BOTS_DIR / f"{name}.secret"
    try:
        if p.exists():
            tok = p.read_text(encoding="utf-8", errors="replace").strip()
            if ":" in tok:
                return tok
    except OSError:
        pass
    return ""


def _tg_chat_id(bot_name: str) -> str:
    """channels json 에서 지우 DM chat_id 를 꺼낸다(값은 내부용, 출력은 마스킹)."""
    p = TG_CONF_DIR / f"{bot_name}_channels.json"
    d = _read_json(p, None)
    if not isinstance(d, dict):
        return ""
    for _plat, v in (d.get("platforms") or {}).items():
        if not isinstance(v, dict):
            continue
        for cid, meta in (v.get("channels") or {}).items():
            if str(cid).lstrip("-").isdigit():
                return str(cid)
    return ""


def discover_channels(probe_ntfy: bool = True) -> list[dict]:
    """알림 채널을 자동 탐색해 [{id, kind, label, url, source}] 로 돌려준다. url 은 비밀 포함."""
    env = _load_env()
    secret = _parse_kv_file(SECRET_FILE)
    chans: list[dict] = []
    seen_ids: set[str] = set()

    def add(cid: str, kind: str, label: str, url: str, source: str):
        if cid in seen_ids or not url:
            return
        seen_ids.add(cid)
        chans.append({"id": cid, "kind": kind, "label": label, "url": url, "source": source})

    # 0) APPRISE_URLS 명시(쉼표 구분) — 있으면 그대로 채널로
    for u in [x.strip() for x in str(env.get("APPRISE_URLS", "")).split(",") if x.strip()]:
        scheme = u.split("://", 1)[0] if "://" in u else "apprise"
        add(f"explicit:{scheme}:{len(chans)}", scheme, f"명시 URL({scheme})", u, "env:APPRISE_URLS")

    # 1) 텔레그램 — .env 키 우선
    tok = env.get("TELEGRAM_BOT_TOKEN") or env.get("TG_BOT_TOKEN") or ""
    chat = (env.get("TELEGRAM_ADMIN_CHAT_ID") or env.get("TELEGRAM_CHAT_ID")
            or env.get("ADMIN_CHAT_ID") or secret.get("TELEGRAM_ADMIN_CHAT_ID") or secret.get("ADMIN_CHAT_ID") or "")
    if tok and chat:
        add("telegram:env", "telegram", f"텔레그램(env 봇→DM {_mask_tail(chat)})",
            f"tgram://{tok}/{chat}", "env:TELEGRAM_BOT_TOKEN")
    #    없으면 Hermes 비밀 파일(Alert Hub 정본 dispatch_hermes_bot → 지우 DM)
    if "telegram:env" not in seen_ids:
        order = ["dispatch_hermes_bot", "jiwoo_hermes_bot", "supervisor_bot", "jiwoo_investing_bot",
                 "hermes_gpt3_bot", "hermes_gpt4_bot", "hermes_gpt12_bot"]
        for name in order:
            t = _tg_bot_token(name)
            if not t:
                continue
            c = chat or _tg_chat_id(name)
            if c:
                add("telegram:hermes", "telegram", f"텔레그램({name}→지우 DM {_mask_tail(c)})",
                    f"tgram://{t}/{c}", f"secret:{name}.secret")
                break

    # 2) Gotify — .env 에 있을 때만
    gurl = env.get("GOTIFY_URL") or env.get("GOTIFY_BASE_URL") or ""
    gtok = env.get("GOTIFY_TOKEN") or env.get("GOTIFY_APP_TOKEN") or ""
    if gurl and gtok:
        host = re.sub(r"^https?://", "", gurl).strip("/")
        scheme = "gotifys" if gurl.startswith("https://") else "gotify"
        add("gotify:env", "gotify", f"Gotify({host.split('/')[0]})", f"{scheme}://{host}/{gtok}", "env:GOTIFY_URL")

    # 3) ntfy — .env 또는 로컬 ntfy 서버 자동 감지
    nurl = env.get("NTFY_URL") or env.get("JIWOO_ALERT_URL") or ""
    ntopic = env.get("NTFY_TOPIC") or ""
    if nurl:
        m = re.match(r"^https?://([^/]+)/?(.*)$", nurl)
        if m:
            host, topic = m.group(1), (m.group(2).split("?")[0].strip("/") or ntopic or "jiwoo-alert")
            scheme = "ntfys" if nurl.startswith("https://") else "ntfy"
            add(f"ntfy:{host}/{topic}", "ntfy", f"ntfy({host}/{topic})", f"{scheme}://{host}/{topic}", "env:NTFY_URL")
    if probe_ntfy and not any(c["kind"] == "ntfy" for c in chans):
        try:
            import ntfy_core_push as _ncp
            _nh = _ncp.ntfy_health_url()
            with urllib.request.urlopen(_nh, timeout=2) as r:
                if getattr(r, "status", 200) == 200:
                    _au = _ncp.apprise_url("jiwoo-alert")
                    _host = _au.split("://", 1)[-1]
                    add("ntfy:" + _host, "ntfy", "ntfy(%s)" % _host, _au, "probe:" + _nh)
        except Exception as _e:
            print(f"[silent-io] apprise_alert_pipe ntfy probe failed: {_e}", file=sys.stderr)

    # 4) Discord / Slack 웹훅이 .env 에 있으면
    durl = env.get("DISCORD_WEBHOOK_URL") or env.get("DISCORD_WEBHOOK") or ""
    if durl:
        m = re.search(r"discord(?:app)?\.com/api/webhooks/(\d+)/([\w-]+)", durl)
        if m:
            add("discord:env", "discord", "Discord(웹훅)", f"discord://{m.group(1)}/{m.group(2)}", "env:DISCORD_WEBHOOK_URL")
    surl = env.get("SLACK_WEBHOOK_URL") or ""
    if surl:
        m = re.search(r"hooks\.slack\.com/services/([A-Z0-9]+)/([A-Z0-9]+)/(\w+)", surl)
        if m:
            add("slack:env", "slack", "Slack(웹훅)", f"slack://{m.group(1)}/{m.group(2)}/{m.group(3)}", "env:SLACK_WEBHOOK_URL")

    return chans


def channels_public(chans: list[dict]) -> list[dict]:
    """비밀 URL 을 뺀 공개 요약만."""
    return [{"id": c["id"], "kind": c["kind"], "label": c["label"], "source": c["source"]} for c in chans]


# ───────────────────────── 이벤트 감지 ① 부산교통공사 채용공고 ─────────────────────────
_RECRUIT_EXCLUDE = ("합격자", "선거", "노동이사", "임원", "입찰", "결과", "면접시험", "체력검정", "서류전형")


def _busan_post_title(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _busan_tier(title: str) -> str | None:
    """운전직 공고면 'urgent', 그 외 새 채용공고면 'recruit', 아니면 None."""
    t = _busan_post_title(title)
    if not t or any(x in t for x in _RECRUIT_EXCLUDE):
        return None
    if "운전" in t and any(k in t for k in ("채용", "모집", "공고", "신입", "공개")):
        return "urgent"
    if any(k in t for k in ("채용", "모집")) and any(k in t for k in ("공고", "신입", "공개채용")):
        return "recruit"
    return None


def _fetch_busan_posts(timeout: int = 12) -> list[tuple[str, str]]:
    req = urllib.request.Request(HUMETRO_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        html = r.read().decode("utf-8", "ignore")
    if not html.strip():
        raise ValueError("빈 응답")
    blocks = re.findall(
        r"<a[^>]+href=['\"]/homepage/default/board/view\.do\?board_no=([A-Za-z0-9]+)[^>]*>(.*?)</a>",
        html, re.S)
    import html as _html
    posts: list[tuple[str, str]] = []
    seen: set[str] = set()
    for bn, inner in blocks:
        if bn in seen:
            continue
        seen.add(bn)
        t = _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner))).strip()
        if t:
            posts.append((bn, t))
    if not posts:
        raise ValueError("게시글 파싱 0건")
    return posts


def detect_humetro(state: dict, cfg: dict, fetch: bool = True) -> tuple[list[dict], dict]:
    st = state.setdefault("humetro", {})
    seen: dict = st.setdefault("seen", {})
    events: list[dict] = []
    info: dict = {}
    try:
        cur_hash = (_read_json(HUMETRO_STATE, {}) or {}).get("hash")
    except Exception:
        cur_hash = None
    prev_hash = st.get("hash")
    if not fetch:
        info["fetch"] = "skipped"
        return events, info
    try:
        posts = _fetch_busan_posts()
    except Exception as e:
        info["fetch_error"] = f"{type(e).__name__}: {str(e)[:100]}"
        # 게시판 해시만 바뀌었는데 긁기 실패 → 보수적으로 변동 알림 1회
        if prev_hash and cur_hash and prev_hash != cur_hash:
            events.append({
                "kind": "humetro",
                "key": f"humetro:hash:{cur_hash}",
                "title": "부산교통공사 채용게시판 변동 감지",
                "body": f"게시판 해시가 바뀌었지만 자동 파싱에 실패했습니다.\n{HUMETRO_URL}",
                "tier": "check",
            })
            st["hash"] = cur_hash
        return events, info
    info["posts"] = len(posts)
    first = not seen
    new_posts = [(bn, t) for bn, t in posts if bn not in seen]
    for bn, t in new_posts:
        seen[bn] = t[:120]
        if first:
            continue  # 첫 기준선
        tier = _busan_tier(t)
        if not tier:
            continue
        prefix = "🚆 [운전직 채용공고]" if tier == "urgent" else "🚆 [부산교통공사 새 채용공고]"
        events.append({
            "kind": "humetro",
            "key": f"humetro:{bn}",
            "title": f"{prefix} {t[:60]}",
            "body": f"{t}\n{HUMETRO_URL}",
            "tier": tier,
        })
    st["hash"] = cur_hash
    if first:
        st["initialized_at"] = _now()
        info["initialized"] = len(posts)
    info["new_posts"] = len(new_posts)
    # seen 은 최근 400건만
    if len(seen) > 400:
        for k in list(seen.keys())[: len(seen) - 400]:
            seen.pop(k, None)
    return events, info


# ───────────────────────── 이벤트 감지 ② 도커 컨테이너 Down ─────────────────────────
def _docker_status_cli(timeout: int = 10) -> dict[str, str]:
    r = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}"],
        capture_output=True, text=True, timeout=timeout, check=False)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "docker ps rc=%s" % r.returncode)[:120])
    out: dict[str, str] = {}
    for ln in (r.stdout or "").splitlines():
        if "\t" in ln:
            n, s = ln.split("\t", 1)
            out[n.strip()] = s.strip()
    if not out:
        raise RuntimeError("docker ps 결과 0건")
    return out


def _docker_status_summary() -> dict[str, str]:
    """docker CLI 실패 시 docker_ops_summary.json 의 stopped_containers 로 대체."""
    d = _read_json(DOCKER_SUMMARY, {}) or {}
    dok = d.get("docker") or {}
    out: dict[str, str] = {}
    for it in dok.get("stopped_containers") or []:
        name = it.get("name") if isinstance(it, dict) else str(it)
        if name:
            out[name] = str(it.get("status") if isinstance(it, dict) else "stopped")
    return out


def detect_docker(state: dict, cfg: dict) -> tuple[list[dict], dict]:
    st = state.setdefault("docker", {})
    ignore = set(str(x) for x in (cfg.get("ignore_containers") or []))
    events: list[dict] = []
    info: dict = {}
    status: dict[str, str] = {}
    try:
        status = _docker_status_cli()
        info["source"] = "docker cli"
    except Exception as e:
        info["cli_error"] = f"{type(e).__name__}: {str(e)[:80]}"
        try:
            status = _docker_status_summary()
            info["source"] = "docker_ops_summary"
        except Exception:
            status = {}
    if not status:
        info["skipped"] = "no_docker_status"
        return events, info

    if info.get("source") == "docker cli":
        running = {n for n, s in status.items() if s.startswith("Up") and "unhealthy" not in s}
        unhealthy = sorted(n for n, s in status.items() if "unhealthy" in s)
        restarting = sorted(n for n, s in status.items() if s.startswith("Restarting"))
        prev = st.get("known_running")
        if prev is None:
            st["known_running"] = sorted(running)
            st["baseline_at"] = _now()
            info["baseline"] = len(running)
            info["unhealthy"] = unhealthy
            return events, info
        prev_set = set(prev)
        for n in sorted(prev_set - running):
            if n in ignore:
                continue
            events.append({
                "kind": "docker",
                "key": f"docker:down:{n}",
                "title": f"🐳 도커 컨테이너 Down: {n}",
                "body": f"{n} 이(가) 실행 중 → Down 으로 바뀌었습니다.\n상태: {status.get(n, '목록에 없음')}",
            })
        for n in restarting:
            if n in ignore or n in prev_set:
                continue
            events.append({
                "kind": "docker",
                "key": f"docker:restart:{n}",
                "title": f"🐳 도커 컨테이너 재시작 반복: {n}",
                "body": f"{n} 상태: {status.get(n)}",
            })
        prev_unhealthy = set(st.get("unhealthy") or [])
        for n in unhealthy:
            if n in ignore or n in prev_unhealthy:
                continue
            events.append({
                "kind": "docker",
                "key": f"docker:unhealthy:{n}",
                "title": f"🐳 도커 컨테이너 unhealthy: {n}",
                "body": f"{n} 상태: {status.get(n)}",
            })
        st["unhealthy"] = unhealthy
        st["known_running"] = sorted(running)
        info["running"] = len(running)
    else:
        # 요약 파일만 있을 때: stopped_containers 가 비어있지 않으면 Down 알림(사블리어 관리 대상 제외)
        summary = _read_json(DOCKER_SUMMARY, {}) or {}
        sablier = {x.get("name") for x in ((summary.get("docker") or {}).get("sablier_managed") or [])
                   if isinstance(x, dict)}
        for n, s in status.items():
            if n in ignore or n in sablier:
                continue
            events.append({
                "kind": "docker",
                "key": f"docker:down:{n}",
                "title": f"🐳 도커 컨테이너 Down: {n}",
                "body": f"{n} 이(가) 멈춰 있습니다.\n상태: {s}",
            })
    return events, info


# ───────────────────────── 이벤트 감지 ③ 관심종목 급변 / RSI 과열 ─────────────────────────
def detect_watchlist(state: dict, cfg: dict) -> tuple[list[dict], dict]:
    st = state.setdefault("watchlist", {})
    prices: dict = st.setdefault("prices", {})
    board = _read_json(INVEST_BOARD, None)
    info: dict = {}
    events: list[dict] = []
    if not isinstance(board, dict) or not board.get("symbols"):
        info["skipped"] = "invest_entry_board 없음"
        return events, info
    try:
        age = float(board.get("source_age_sec") or 0)
    except (TypeError, ValueError):
        age = 0.0
    if age and age > 3600:
        info["skipped"] = f"보드 자료 오래됨({int(age)}s)"
        return events, info
    hot = float(cfg.get("rsi_hot", 70))
    cold = float(cfg.get("rsi_cold", 30))
    pad = {}
    for s in board.get("symbols") or []:
        sym = str(s.get("sym") or "").strip()
        price = s.get("price")
        rsi = s.get("rsi")
        sigs = [str(x) for x in (s.get("signals") or [])]
        name = str(s.get("name") or sym)
        if not sym or not isinstance(price, (int, float)):
            continue
        is_crypto = sym.endswith("-USD") or "USDT" in sym
        th = float(cfg.get("move_pct_crypto" if is_crypto else "move_pct_stock", 5.0))
        if "RSI과열" in sigs or (isinstance(rsi, (int, float)) and rsi >= hot):
            events.append({
                "kind": "watchlist",
                "key": f"watch:rsi_hot:{sym}",
                "title": f"📈 관심종목 RSI 과열: {name}({sym})",
                "body": f"가격 {price} · RSI {rsi} · 신호 {', '.join(sigs) or 'RSI과열'}",
            })
        elif "RSI과매도" in sigs or (isinstance(rsi, (int, float)) and rsi <= cold):
            events.append({
                "kind": "watchlist",
                "key": f"watch:rsi_cold:{sym}",
                "title": f"📉 관심종목 RSI 과매도: {name}({sym})",
                "body": f"가격 {price} · RSI {rsi} · 신호 {', '.join(sigs) or 'RSI과매도'}",
            })
        if "저항돌파" in sigs and os.environ.get("INVEST_RESIST_BREAK_ALERT", "0") == "1":
            events.append({
                "kind": "watchlist",
                "key": f"watch:resistance_break:{sym}",
                "title": f"🚀 관심종목 저항돌파: {name}({sym})",
                "body": f"가격 {price} · RSI {rsi} · 신호 {', '.join(sigs)}",
            })
        prev = prices.get(sym)
        if isinstance(prev, (int, float)) and prev > 0:
            pct = (float(price) - float(prev)) / float(prev) * 100.0
            if abs(pct) >= th:
                word = "급등" if pct > 0 else "급락"
                arrow = "▲" if pct > 0 else "▼"
                events.append({
                    "kind": "watchlist",
                    "key": f"watch:move:{sym}:{word}",
                    "title": f"{arrow} 관심종목 {word} {abs(pct):.1f}%: {name}({sym})",
                    "body": f"직전 {prev} → 현재 {price} ({pct:+.2f}%) · RSI {rsi}",
                })
        prices[sym] = float(price)
        pad[sym] = price
    info["symbols"] = len(pad)
    return events, info


# ───────────────────────── 이벤트 감지 ④ 10대 대가 신호등 전환(outbox) ─────────────────────────
def detect_masters(state: dict, cfg: dict) -> tuple[list[dict], dict]:
    """261225-P1-INVEST-FULL-LOOP: invest_full_loop outbox 의 '대기' 신호등 알림을 꺼낸다."""
    events: list[dict] = []
    info: dict = {}
    if os.environ.get("INVEST_LOOP_V1", "1") == "0":
        info["skipped"] = "INVEST_LOOP_V1=0"
        return events, info
    try:
        _inv = str(HERMES / "scripts" / "investment")
        if _inv not in sys.path:
            sys.path.insert(0, _inv)
        import invest_full_loop as _ifl
        pending = _ifl.pending_alerts()
    except Exception as e:  # noqa: BLE001
        info["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        return events, info
    for it in pending:
        aid = str(it.get("id") or "")
        if not aid:
            continue
        events.append({
            "kind": "masters",
            "key": f"masters:{aid}",
            "title": it.get("title") or "📈 10대 대가 신호등 알림",
            "body": it.get("body") or "",
        })
    info["pending"] = len(events)
    return events, info


def ack_master_alerts(results: list[dict]) -> int:
    """실제 발송된 masters 이벤트를 outbox 에서 sent 로 표시한다."""
    ids = []
    for r in results or []:
        k = str(r.get("key") or "")
        if k.startswith("masters:") and r.get("sent"):
            ids.append(k.split("masters:", 1)[1])
    if not ids:
        return 0
    try:
        _inv = str(HERMES / "scripts" / "investment")
        if _inv not in sys.path:
            sys.path.insert(0, _inv)
        import invest_full_loop as _ifl
        return int(_ifl.ack_alerts(ids) or 0)
    except Exception:
        return 0


# ───────────────────────── 발송(Apprise) ─────────────────────────
def _notify_type(kind: str):
    import apprise

    if kind == "docker":
        return apprise.NotifyType.FAILURE
    if kind in ("watchlist", "masters"):
        return apprise.NotifyType.WARNING
    return apprise.NotifyType.INFO


def send_apprise(url: str, title: str, body: str, kind: str = "humetro") -> dict:
    import apprise

    a = apprise.Apprise()
    if not a.add(url):
        return {"ok": False, "error": "apprise_add_failed"}
    try:
        ok = a.notify(title=title, body=body, notify_type=_notify_type(kind))
        return {"ok": bool(ok)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


def dispatch(events: list[dict], chans: list[dict], state: dict, cfg: dict,
             dry_run: bool = False) -> list[dict]:
    cd = cfg.get("cooldown_sec") or {}
    now = time.time()
    dedup = state.setdefault("dedup", {})
    results: list[dict] = []
    for ev in events:
        kind = ev.get("kind") or "humetro"
        key = ev.get("key") or ev.get("title")
        cool = float(cd.get(kind, 3600))
        last = float(dedup.get(key) or 0)
        if last and now - last < cool:
            results.append({"key": key, "skipped": "cooldown", "title": ev.get("title")})
            continue
        rec = {"key": key, "kind": kind, "title": ev.get("title"), "ts": _now()}
        if dry_run:
            rec["dry_run"] = True
            rec["would_send"] = [c["label"] for c in chans]
            results.append(rec)
            continue
        sent_any = False
        attempts = []
        for c in chans:
            r = send_apprise(c["url"], ev.get("title", ""), ev.get("body", ""), kind)
            attempts.append({"channel": c["id"], "ok": r.get("ok"), "error": r.get("error")})
            sent_any = sent_any or bool(r.get("ok"))
        rec["attempts"] = attempts
        rec["sent"] = sent_any
        if sent_any:
            dedup[key] = now
        results.append(rec)
    # dedup 7일 초과 정리
    cutoff = now - 7 * 86400
    for k in [k for k, v in dedup.items() if isinstance(v, (int, float)) and v < cutoff]:
        dedup.pop(k, None)
    if not dry_run:
        sent = state.setdefault("sent", [])
        sent.extend([r for r in results if r.get("sent")])
        state["sent"] = sent[-80:]
        state["last_run_at"] = _now()
    return results


# ───────────────────────── 시뮬레이션·셀프테스트 ─────────────────────────
def simulate_events(which: str) -> list[dict]:
    evs: list[dict] = []
    if which in ("all", "humetro"):
        evs.append({"kind": "humetro", "key": "sim:humetro:1",
                    "title": "🚆 [운전직 채용공고] 2027년 운전직 신입사원 공개채용 공고(시뮬레이션)",
                    "body": f"[시뮬레이션] 부산교통공사 운전직 채용공고 감지 예시\n{HUMETRO_URL}"})
    if which in ("all", "docker"):
        evs.append({"kind": "docker", "key": "sim:docker:1",
                    "title": "🐳 도커 컨테이너 Down: immich_server(시뮬레이션)",
                    "body": "immich_server 이(가) 실행 중 → Down 으로 바뀌었습니다.\n상태: Exited (137) 1 minute ago"})
    if which in ("all", "watchlist"):
        evs.append({"kind": "watchlist", "key": "sim:watchlist:1",
                    "title": "▲ 관심종목 급등 5.4%: 현대차(005380.KS)(시뮬레이션)",
                    "body": "직전 309500.0 → 현재 326250.0 (+5.42%) · RSI 83.1 (RSI과열)"})
    if which in ("all", "masters"):
        evs.append({"kind": "masters", "key": "sim:masters:1",
                    "title": "🟢 [시뮬레이션] 10대 대가 신호등 '매수 참고' 전환: 엔비디아(NVDA)",
                    "body": "신호등 YELLOW → GREEN 전환 · 점수 43.18pt\n📖 복습 단원: 03. 이동평균선(20·50·200선) 지지와 저항\n참고용 신호등입니다. 주문·매매가 아닙니다(READ_ONLY)."})
    return evs


def selftest() -> dict:
    """로컬 임시 HTTP 싱크로 Apprise(json://) 실제 전달 경로를 검증한다(외부 발송 없음)."""
    import http.server
    import threading

    got: list[dict] = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            ln = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(ln) if ln else b""
            try:
                payload = json.loads(body.decode("utf-8", errors="replace"))
            except Exception:
                payload = {"raw": body[:200].decode("utf-8", "replace")}
            got.append({"path": self.path, "payload": payload})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        url = f"json://127.0.0.1:{port}/selftest"
        r = send_apprise(url, "Apprise 자가시험", "로컬 싱크로 전달 확인(외부 발송 아님)", "watchlist")
        time.sleep(0.2)
        ok = bool(r.get("ok")) and len(got) >= 1
        return {"ok": ok, "apprise_ok": r, "sink_received": len(got),
                "received_title": (got[0]["payload"].get("title") if got else None),
                "received_type": (got[0]["payload"].get("type") if got else None)}
    finally:
        srv.shutdown()
        srv.server_close()


# ───────────────────────── main ─────────────────────────
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Apprise 긴급 푸시(부교공 운전직·도커 Down·관심종목 급변/RSI)")
    ap.add_argument("--dry-run", action="store_true", help="탐색 채널·감지 이벤트만 출력(발송·상태저장 없음)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-fetch", action="store_true", help="부교공 게시판 HTTP 조회 생략")
    ap.add_argument("--simulate", choices=["humetro", "docker", "watchlist", "masters", "all"], default=None,
                    help="이벤트 감지 시뮬레이션(dry-run 전용)")
    ap.add_argument("--force", action="store_true", help="야간 무음 무시하고 발송")
    ap.add_argument("--selftest", action="store_true", help="로컬 싱크로 Apprise 전달 경로 자가시험")
    args = ap.parse_args(argv)

    if args.selftest:
        res = selftest()
        print(json.dumps(res, ensure_ascii=False, indent=1) if args.json else
              ("✅ Apprise self-test 통과: " if res.get("ok") else "❌ Apprise self-test 실패: ")
              + json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    if args.simulate and not args.dry_run:
        print("--simulate 는 --dry-run 과 함께만 쓸 수 있습니다(실제 발송 금지).")
        return 2

    cfg = _load_config()
    chans = discover_channels(probe_ntfy=True)
    state = _load_state()
    work = copy.deepcopy(state) if args.dry_run else state

    events: list[dict] = []
    info: dict = {}
    if args.simulate:
        events = simulate_events(args.simulate)
        info["simulate"] = args.simulate
    else:
        try:
            e1, i1 = detect_humetro(work, cfg, fetch=not args.no_fetch)
            events.extend(e1)
            info["humetro"] = i1
        except Exception as e:
            info["humetro"] = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
        try:
            e2, i2 = detect_docker(work, cfg)
            events.extend(e2)
            info["docker"] = i2
        except Exception as e:
            info["docker"] = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
        try:
            e3, i3 = detect_watchlist(work, cfg)
            events.extend(e3)
            info["watchlist"] = i3
        except Exception as e:
            info["watchlist"] = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
        try:
            e4, i4 = detect_masters(work, cfg)
            events.extend(e4)
            info["masters"] = i4
        except Exception as e:
            info["masters"] = {"error": f"{type(e).__name__}: {str(e)[:120]}"}

    night = _is_night_quiet()
    if not chans:
        results = [{"key": e.get("key"), "title": e.get("title"), "skipped": "no_channel"} for e in events]
    elif not args.dry_run and cfg.get("night_quiet", True) and night and not args.force:
        # 야간 무음: 감지된 이벤트는 버리지 않고 다음 주기(오전)에 다시 판단하게 둔다(dedup 미기록)
        results = [{"key": e.get("key"), "title": e.get("title"), "skipped": "night_quiet"} for e in events]
        work["deferred"] = [{"key": e.get("key"), "title": e.get("title"), "ts": _now()} for e in events][-20:]
    else:
        results = dispatch(events, chans, work, cfg, dry_run=args.dry_run)

    if not args.dry_run:
        ack_master_alerts(results)
        work["channels"] = channels_public(chans)
        _atomic_json(STATE_PATH, work)

    out = {
        "ts": _now(),
        "dry_run": bool(args.dry_run),
        "night_quiet": night,
        "channels": channels_public(chans),
        "events": events,
        "dispatch": results,
        "detect": info,
    }
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        tag = " [DRY-RUN]" if args.dry_run else ""
        print(f"🔔 apprise_alert_pipe{tag}: 채널 {len(chans)}개 · 이벤트 {len(events)}건")
        for c in out["channels"]:
            print(f"  · 채널 {c['label']}  ({c['source']})")
        for r in results:
            state_txt = r.get("skipped") or ("전송" if r.get("sent") else ("전송예정" if args.dry_run else "실패"))
            print(f"  · {state_txt}: {r.get('title')}")
            if r.get("would_send"):
                print("      → " + ", ".join(r["would_send"]))
            for a in r.get("attempts") or []:
                if not a.get("ok"):
                    print(f"      ! {a['channel']}: {a.get('error')}")
        for k, v in info.items():
            if isinstance(v, dict) and (v.get("fetch_error") or v.get("error") or v.get("skipped")):
                print(f"  · {k}: {json.dumps(v, ensure_ascii=False)[:200]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
