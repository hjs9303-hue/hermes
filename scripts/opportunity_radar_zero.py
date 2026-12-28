#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""opportunity_radar_zero.py — 기회 탐색 레이더 (261223-OPPORTUNITY-RADAR1).

새 크롤러/앱을 만들지 않고 이미 N100 에서 도는 것을 묶는다:
  - 웹변동감시: changedetection (127.0.0.1:18116) API 로 감시 URL 등록
  - 알림: ntfy_core_push.push_notice 정본 경로 + tools/notify_dedupe.py (6h 중복차단·야간무음)
  - 저장: ~/.hermes/state/opportunity_radar_hits.jsonl (karakeep 은 계정 미생성이라 보류)

사용:
  opportunity_radar_zero.py --setup        감시 URL 등록(멱등)
  opportunity_radar_zero.py --check        변동 확인 → 중요도 필터 → dedupe → ntfy
  opportunity_radar_zero.py --status       감시 목록·상태
  opportunity_radar_zero.py --simulate     합성 3건 파이프라인 시험 (실발송 0)
  opportunity_radar_zero.py --search "질의"  SearXNG(:18142) 0토큰 웹검색 (단독 조회 · ENV=0 롤백)

261228-SEARXNG-WIRE: 키워드 적중 알림에 SearXNG 0토큰 관련 검색을 붙인다(알림 본문 + hits 기록).
  실패/타임아웃이면 빈 목록 → 알림은 기존 그대로(폴백). 1초 롤백: OPPORTUNITY_RADAR_SEARX_V1=0
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERMES = pathlib.Path(os.environ.get("HERMES_HOME", str(pathlib.Path.home() / ".hermes")))
STATE_PATH = pathlib.Path(os.environ.get("OPPORTUNITY_RADAR_STATE", str(HERMES / "state/opportunity_radar.json")))
HITS_PATH = pathlib.Path(os.environ.get("OPPORTUNITY_RADAR_HITS", str(HERMES / "state/opportunity_radar_hits.jsonl")))
TOOLS = str(HERMES / "scripts/tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

# 261228-SEARXNG-WIRE: SearXNG(:18142) 로컬 검색 헬퍼 배선 (1초 롤백: OPPORTUNITY_RADAR_SEARX_V1=0)
SEARX_CLI = HERMES / "services" / "searxng" / "search.py"
SEARX_V1 = os.getenv("OPPORTUNITY_RADAR_SEARX_V1", "1").strip().lower() not in {"0", "false", "off", "no"}
SEARX_LIMIT = int(os.getenv("OPPORTUNITY_RADAR_SEARX_LIMIT", "3"))
SEARX_TIMEOUT = float(os.getenv("OPPORTUNITY_RADAR_SEARX_TIMEOUT", "5"))
SEARX_MAX_PER_RUN = int(os.getenv("OPPORTUNITY_RADAR_SEARX_MAX", "3"))
_SEARX_MOD = None


def _searx_client():
    """~/.hermes/services/searxng/search.py 를 같은 프로세스에 지연 로드(서브프로세스 왕복 없음)."""
    global _SEARX_MOD
    if _SEARX_MOD is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("radar_searx_client", SEARX_CLI)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SEARX_MOD = mod
    return _SEARX_MOD


def _searx_search(query: str, limit: int | None = None, timeout: float | None = None) -> list[dict]:
    """SearXNG 0토큰 검색. 어떤 실패에도 [] 반환(호출자는 기존 알림 그대로). ENV=0 이면 즉시 []"""
    q = (query or "").strip()
    if not SEARX_V1 or not q or not SEARX_CLI.exists():
        return []
    lim = int(limit or SEARX_LIMIT)
    try:
        mod = _searx_client()
        fn = getattr(mod, "search_safe", None) or getattr(mod, "search")
        rows = fn(q, limit=lim, timeout=(SEARX_TIMEOUT if timeout is None else timeout))
    except Exception:
        return []
    out = []
    for row in rows or []:
        if isinstance(row, dict) and row.get("url"):
            out.append({"title": str(row.get("title") or "")[:120], "url": str(row.get("url")),
                        "engine": str(row.get("engine") or ""), "content": str(row.get("content") or "")[:160]})
    return out[:lim]


def _searx_query_for(v: dict, kws: list) -> str:
    """감시 항목 제목에서 '[기회레이더]' 접두를 떼고 키워드 2개를 붙인 검색어."""
    title = str(v.get("title") or "").replace("[기회레이더]", "").strip()
    return f"{title} {' '.join(str(k) for k in kws[:2])}".strip()[:120]

DEFAULT_TARGETS = [
    {"url": "https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do",
     "title": "[기회레이더] K-스타트업 지원사업 공고"},
    {"url": "https://github.com/trending",
     "title": "[기회레이더] GitHub 트렌딩"},
    {"url": "https://www.sbiz.or.kr",
     "title": "[기회레이더] 소상공인24"},
    {"url": "https://www.jobkorea.co.kr",
     "title": "[기회레이더] 잡코리아 채용"},
    {"url": "https://www.moel.go.kr/news/notice/noticeList.do",
     "title": "[기회레이더] 고용노동부 공지"},
    {"url": "https://www.gov.kr/portal/main",
     "title": "[기회레이더] 정부24"},
]
DEFAULT_KEYWORDS = ["지원", "공고", "모집", "채용", "입찰", "무료", "할인", "오픈소스", "혜택", "신청"]
DEFAULT_CONFIG = {
    "changedetection_url": "http://127.0.0.1:18116",
    "tag": "opportunity_radar",
    "check_interval_hours": 6,
    "keywords": DEFAULT_KEYWORDS,
    "targets": DEFAULT_TARGETS,
    "last_changed": {},
}


def load_config() -> dict:
    if STATE_PATH.exists():
        try:
            cfg = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    else:
        cfg = {}
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    merged.setdefault("last_changed", {})
    return merged


def save_config(cfg: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def _token(cfg: dict) -> str:
    t = os.environ.get("CHANGEDETECTION_API_KEY") or cfg.get("changedetection_api_key")
    if t:
        return t
    try:
        out = subprocess.run(
            ["docker", "exec", "changedetection", "python3", "-c",
             "import json;print(json.load(open('/datastore/changedetection.json'))['settings']['application']['api_access_token'])"],
            capture_output=True, text=True, timeout=20).stdout.strip()
        if out:
            return out
    except Exception:
        pass
    return ""


def api(cfg: dict, path: str, method: str = "GET", body=None, timeout: int = 25):
    url = cfg["changedetection_url"].rstrip("/") + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"x-api-key": _token(cfg), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(raw)
            except Exception:
                return r.status, raw
    except Exception as e:
        return "ERR", str(e)[:200]


def _watch_list(cfg: dict) -> dict:
    st, data = api(cfg, "/api/v1/watch")
    return data if st == 200 and isinstance(data, dict) else {}


def setup(cfg: dict) -> dict:
    watches = _watch_list(cfg)
    by_url = {v.get("url"): k for k, v in watches.items()}
    tag = cfg["tag"]
    created, kept, failed = [], [], []
    for t in cfg["targets"]:
        if t["url"] in by_url:
            kept.append(by_url[t["url"]])
            continue
        st, body = api(cfg, "/api/v1/watch", "POST", {
            "url": t["url"], "title": t["title"], "tag": tag,
            "time_between_check": {"hours": int(cfg["check_interval_hours"])},
            "notification_urls": [],
        })
        if st == 201 and isinstance(body, dict) and body.get("uuid"):
            uid = body["uuid"]
            # API 생성만으로는 time_between_check_use_default 가 True 로 남아
            # 우리가 정한 간격이 무시된다(전역 기본 3시간이 적용). 명시적으로 끈다.
            api(cfg, f"/api/v1/watch/{uid}", "PUT",
                {"time_between_check_use_default": False,
                 "time_between_check": {"hours": int(cfg["check_interval_hours"])}})
            created.append(uid)
        else:
            failed.append({"url": t["url"], "status": st, "body": str(body)[:200]})
    # 간격·태그가 어긋난 기존 감시는 바로잡는다
    fixed = []
    for k, v in _watch_list(cfg).items():
        if v.get("url") not in {t["url"] for t in cfg["targets"]}:
            continue
        # 목록 요약에는 간격 필드가 없어 단건 조회로 확인한다(불필요한 PUT 방지)
        st1, d = api(cfg, f"/api/v1/watch/{k}")
        if st1 != 200 or not isinstance(d, dict):
            continue
        hours = (d.get("time_between_check") or {}).get("hours")
        if hours != int(cfg["check_interval_hours"]) or d.get("time_between_check_use_default"):
            st, _ = api(cfg, f"/api/v1/watch/{k}", "PUT",
                        {"time_between_check_use_default": False,
                         "time_between_check": {"hours": int(cfg["check_interval_hours"])}})
            if st == 200:
                fixed.append(k)
    # 대상 목록에서 빠진 옛 감시는 정리한다(기회레이더 제목만)
    removed = []
    target_urls = {t["url"] for t in cfg["targets"]}
    for k, v in _watch_list(cfg).items():
        if "기회레이더" in (v.get("title") or "") and v.get("url") not in target_urls:
            st, _ = api(cfg, f"/api/v1/watch/{k}", "DELETE")
            if st in (200, 204):
                removed.append(k)
    save_config(cfg)
    return {"ok": not failed, "created": created, "kept": kept, "fixed": fixed,
            "removed": removed, "failed": failed}


def _keyword_hit(text: str, keywords: list) -> list:
    text = text or ""
    return [kw for kw in keywords if kw in text]


def _ntfy_send(cfg: dict, title: str, body: str, dry_run: bool) -> dict:
    if dry_run:
        return {"sent": False, "reason": "dry_run"}
    try:
        try:
            import ntfy_core_push
        except ImportError:
            _sd = str(pathlib.Path(__file__).resolve().parent)
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            import ntfy_core_push
        res = ntfy_core_push.push_notice("opportunity_radar", title, body, tags="telescope",
                                         gap_min=0, again_hours=0)
        return {"sent": bool(res.get("sent") or res.get("feed_only")), "status": res.get("status"),
                "reason": res.get("reason", "")}
    except Exception as e:
        return {"sent": False, "reason": f"ntfy_err:{str(e)[:80]}"}


def _record_hit(rec: dict) -> None:
    HITS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with HITS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def check(cfg: dict, dry_run: bool = False, now_ts: float | None = None) -> dict:
    import notify_dedupe
    now_ts = now_ts if now_ts is not None else time.time()
    watches = _watch_list(cfg)
    seen = cfg.get("last_changed", {})
    new_changes, skipped, alerts = [], [], []
    for uuid, v in watches.items():
        if v.get("tag") != cfg["tag"] and "기회레이더" not in (v.get("title") or ""):
            continue
        lc = v.get("last_changed") or 0
        if lc and lc > int(seen.get(uuid, 0)):
            new_changes.append((uuid, v))
    searx_budget = SEARX_MAX_PER_RUN if SEARX_V1 else 0
    searx_alive = True
    for uuid, v in new_changes:
        lc = int(v.get("last_changed") or 0)
        st, text = api(cfg, f"/api/v1/watch/{uuid}/history/latest")
        text = text if isinstance(text, str) else ""
        kws = _keyword_hit(text, cfg["keywords"])
        if not kws:
            skipped.append({"uuid": uuid, "url": v.get("url"), "reason": "no_keyword"})
            seen[uuid] = lc
            continue
        ev_id = f"opportunity_radar:{uuid}:{lc}"
        d = notify_dedupe.should_send(ev_id, critical=False, now_ts=now_ts)
        if not d.get("send"):
            skipped.append({"uuid": uuid, "url": v.get("url"), "reason": d.get("reason")})
            seen[uuid] = lc
            continue
        title = f"[기회레이더] {(v.get('title') or v.get('url') or '')[:60]} 변동"
        body = f"{v.get('url')}\n키워드: {', '.join(kws[:8])}\n시각: {datetime.now(KST).strftime('%Y-%m-%d %H:%M')}"
        # 261228-SEARXNG-WIRE: 0토큰 관련 검색 보강(실패하면 빈 목록 → 본문은 그대로)
        searx_hits = []
        if searx_budget > 0 and searx_alive:
            searx_hits = _searx_search(_searx_query_for(v, kws))
            searx_budget -= 1
            if not searx_hits:
                searx_alive = False  # 꺼짐/타임아웃이면 이번 회차 남은 검색은 건너뛴다(지연 방지)
        if searx_hits:
            body += "\n\n관련 검색(searxng 0토큰):\n" + "\n".join(
                f"- {h['title'][:70]} {h['url']}" for h in searx_hits[:3])
        res = _ntfy_send(cfg, title, body, dry_run)
        alerts.append({"uuid": uuid, "url": v.get("url"), "keywords": kws[:8], "ntfy": res,
                       "searx": searx_hits})
        if not dry_run:
            _record_hit({"ts": datetime.now(KST).isoformat(timespec="seconds"), "uuid": uuid,
                         "url": v.get("url"), "keywords": kws[:8], "ntfy": res, "searx": searx_hits})
        seen[uuid] = lc
    cfg["last_changed"] = seen
    if not dry_run:
        save_config(cfg)
    return {"ok": True, "new_changes": len(new_changes), "alerts": alerts, "skipped": skipped}


def status(cfg: dict) -> dict:
    watches = _watch_list(cfg)
    out = []
    for k, v in watches.items():
        if "기회레이더" in (v.get("title") or ""):
            st1, d = api(cfg, f"/api/v1/watch/{k}")
            d = d if isinstance(d, dict) else {}
            out.append({"uuid": k, "title": v.get("title"), "url": v.get("url"),
                        "last_changed": v.get("last_changed"), "paused": v.get("paused"),
                        "hours": (d.get("time_between_check") or {}).get("hours"),
                        "use_default": d.get("time_between_check_use_default")})
    return {"ok": True, "count": len(out), "watches": out, "hits_file": str(HITS_PATH),
            "hits_exist": HITS_PATH.exists()}


def simulate(cfg: dict) -> dict:
    """합성 3건: ①키워드 적중 ②키워드 없음 ③같은 이벤트 6h 중복차단."""
    import notify_dedupe
    base = time.time()
    res = {}
    res["1_keyword_hit"] = {"keywords": _keyword_hit("2026년 창업 지원사업 모집 공고", cfg["keywords"])}
    res["2_no_keyword"] = {"keywords": _keyword_hit("날씨 맑음 오늘의 운세", cfg["keywords"])}
    ev = f"opportunity_radar:simulate:{int(base)}"
    a = notify_dedupe.should_send(ev, critical=True, now_ts=base)
    b = notify_dedupe.should_send(ev, critical=True, now_ts=base + 5)
    res["3_dedupe"] = {"first": a, "second": b}
    res["ok"] = bool(res["1_keyword_hit"]["keywords"]) and not res["2_no_keyword"]["keywords"] \
        and a.get("send") is True and b.get("send") is False
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="기회 탐색 레이더 (changedetection·ntfy·notify_dedupe 재활용)")
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--search", default="", help="SearXNG 0토큰 웹검색 단독 실행(예: --search '부산 창업 지원 2027')")
    ap.add_argument("--limit", type=int, default=5, help="--search 결과 수")
    a = ap.parse_args(argv)
    if a.search:
        rows = _searx_search(a.search, limit=a.limit)
        out = {"ok": bool(rows), "query": a.search, "searx_v1": SEARX_V1, "count": len(rows), "results": rows}
        print(json.dumps(out, ensure_ascii=False, indent=1) if a.json else
              ("\n".join(f"{i}. {r['title']}\n   {r['url']} [{r['engine']}]\n   {r['content'][:140]}" for i, r in enumerate(rows, 1))
               or "searxng 결과 없음(꺼짐·타임아웃·검색결과 0)"))
        return 0 if rows else 1
    cfg = load_config()
    if a.simulate:
        out = simulate(cfg); print(json.dumps(out, ensure_ascii=False)); return 0 if out["ok"] else 1
    if a.setup:
        out = setup(cfg); print(json.dumps(out, ensure_ascii=False)); return 0 if out["ok"] else 1
    if a.status:
        print(json.dumps(status(cfg), ensure_ascii=False)); return 0
    if a.check:
        out = check(cfg, dry_run=a.dry_run); print(json.dumps(out, ensure_ascii=False)); return 0 if out["ok"] else 1
    ap.print_help(); return 2


if __name__ == "__main__":
    sys.exit(main())
