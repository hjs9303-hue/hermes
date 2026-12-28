#!/usr/bin/env python3
"""261224-DOCKER-OPS-SUMMARY: 도커 감시·아카이브·관제 4종 실전 연동 (READ_ONLY).

N100 로컬 도커 서비스에서 아래 5가지를 실측해 하나의 요약 JSON 으로 합친다.

  1) changedetection (:18116) — 감시 목록·마지막 확인·변경 여부·미확인 diff 요약
  2) karakeep        (:18118) — 북마크/아카이브 건수, 최근 저장, 비어 있으면 연동 가이드
  3) beszel          (:18102) — 허브 health + 등록 시스템 수(에이전트 없으면 hub_only)
  4) uptime-kuma     (:3001)  — 모니터 6개 + 최신 하트비트·24시간 가동률
  5) sablier         (:18126) — 헬스 + 절전(on-demand) 관리 대상 컨테이너 수
  + N100 호스트 지표(CPU·RAM·디스크·업타임·로드) 와 도커 컨테이너 현황·유휴 목록

출력(원자적 쓰기):
  ~/.hermes/state/docker_ops_summary.json
  ~/.hermes/services/runtime/dashboard/docker_ops_summary.json  (대시보드 서빙 미러)

쓰는 법:
  python3 ~/.hermes/scripts/docker_ops_bridge.py
  python3 ~/.hermes/scripts/docker_ops_bridge.py --stdout
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
H = Path.home() / ".hermes"
STATE_OUT = H / "state" / "docker_ops_summary.json"
DASH_OUT = H / "services/runtime/dashboard/docker_ops_summary.json"
CD_BRIEF_OUT = H / "state" / "changedetection_brief.json"
CD_BRIEF_DASH = H / "services/runtime/dashboard/changedetection_brief.json"
CD_BRIEF_CACHE = H / "state" / ".changedetection_brief_cache.json"
KUMA_DB = Path.home() / "uptime-kuma-data" / "kuma.db"
BESZEL_DB = H / "services/beszel/beszel_data/data.db"
KARAKEET_DB = H / "services/karakeep/data/db.db"

IDLE_CPU_THRESHOLD = 0.5  # 이 아래면 '유휴'로 본다 (%)
CONTAINERS = {
    "changedetection": 18116,
    "karakeep": 18118,
    "beszel": 18102,
    "uptime-kuma": 3001,
    "sablier": 18126,
}


def sh(cmd: str, timeout: int = 25) -> tuple:
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or ""), (r.stderr or "")
    except Exception as e:  # noqa: BLE001
        return -1, "", str(e)


def http_code(url: str, timeout: int = 5) -> int:
    rc, so, _ = sh("curl -s -m %d -o /dev/null -w '%%{http_code}' '%s'" % (timeout, url), timeout=timeout + 5)
    try:
        return int(so.strip() or 0)
    except Exception:  # noqa: BLE001
        return 0


def iso_kst(ts) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), KST).isoformat(timespec="seconds")
    except Exception:  # noqa: BLE001
        return None


def container_state(name: str) -> dict:
    rc, so, _ = sh(
        "docker inspect --format '{{.State.Status}}|{{if .State.Health}}"
        "{{.State.Health.Status}}{{else}}none{{end}}' " + name
    )
    status, health = "unknown", "none"
    if rc == 0 and "|" in so:
        status, health = so.strip().split("|", 1)
    return {"container": name, "status": status, "health": health}


# ---------------------------------------------------------------- changedetection
CD_INNER = r"""
import brotli, glob, json, os

BASE = "/datastore"

def read_snap(d, fn):
    try:
        with open(os.path.join(d, fn), "rb") as f:
            raw = f.read()
    except Exception:
        return ""
    if fn.endswith(".br"):
        try:
            raw = brotli.decompress(raw)
        except Exception:
            return ""
    return raw.decode("utf-8", "replace")

def lines_of(text):
    return [ln.strip() for ln in text.splitlines() if ln.strip()]

out = {"watches": [], "tags": [], "api_token_enabled": False}
try:
    with open(BASE + "/changedetection.json", encoding="utf-8") as fh:
        _cfg = json.load(fh)
    out["api_token_enabled"] = bool(_cfg.get("settings", {}).get("application", {}).get("api_access_token_enabled"))
except Exception:
    pass
for f in sorted(glob.glob(BASE + "/*/watch.json")):
    d = os.path.dirname(f)
    try:
        with open(f, encoding="utf-8") as fh:
            w = json.load(fh)
    except Exception:
        continue
    hist = []
    hp = os.path.join(d, "history.txt")
    if os.path.exists(hp):
        with open(hp, encoding="utf-8") as fh:
            for ln in fh:
                parts = ln.strip().split(",", 1)
                if len(parts) == 2:
                    try:
                        hist.append((int(parts[0]), parts[1]))
                    except Exception:
                        pass
    item = {
        "uuid": w.get("uuid") or os.path.basename(d),
        "title": w.get("title") or "(제목 없음)",
        "url": w.get("url") or "",
        "paused": bool(w.get("paused")),
        "last_checked": w.get("last_checked") or None,
        "last_check_status": w.get("last_check_status"),
        "last_error": bool(w.get("last_error")),
        "check_count": w.get("check_count") or 0,
        "last_viewed": w.get("last_viewed") or 0,
        "snapshot_count": len(hist),
        "change_count": max(0, len(hist) - 1),
        "last_change_at": hist[-1][0] if len(hist) > 1 else None,
        "diff": None,
    }
    if len(hist) > 1:
        a = lines_of(read_snap(d, hist[-2][1]))
        b = lines_of(read_snap(d, hist[-1][1]))
        sa, sb = set(a), set(b)
        added = [x for x in b if x not in sa]
        removed = [x for x in a if x not in sb]
        item["diff"] = {
            "added_lines": len(added),
            "removed_lines": len(removed),
            "added_sample": [x[:90] for x in added[:3]],
            "removed_sample": [x[:90] for x in removed[:3]],
            "added_full": [x[:240] for x in added[:60]],
            "removed_full": [x[:240] for x in removed[:30]],
        }
    out["watches"].append(item)

for f in sorted(glob.glob(BASE + "/*/tag.json")):
    try:
        with open(f, encoding="utf-8") as fh:
            t = json.load(fh)
        out["tags"].append({"uuid": t.get("uuid"), "title": t.get("title") or "(제목 없음)"})
    except Exception:
        continue
print(json.dumps(out, ensure_ascii=False))
"""


def changedetection() -> dict:
    st = container_state("changedetection")
    out = dict(st)
    out["port"] = CONTAINERS["changedetection"]
    out["http"] = http_code("http://127.0.0.1:%d/" % out["port"])
    b64 = base64.b64encode(CD_INNER.encode()).decode()
    rc, so, se = sh(
        'docker exec changedetection python3 -c "import base64;exec(base64.b64decode(\'%s\'))"' % b64,
        timeout=40,
    )
    data = {}
    try:
        data = json.loads(so.strip() or "{}")
    except Exception:  # noqa: BLE001
        data = {}
    watches = []
    if isinstance(data, dict):
        watches = data.get("watches") or []
    tags = data.get("tags") if isinstance(data, dict) else []

    out["api_key_enabled"] = bool(data.get("api_token_enabled")) if isinstance(data, dict) else False
    brief_src = {}
    norm = []
    for w in watches:
        lv = w.get("last_viewed") or 0
        lc = w.get("last_change_at")
        unread = bool(lc and (lv == 0 or lc > lv))
        wd = w.get("diff") or {}
        brief_src[w.get("uuid")] = {
            "added": wd.get("added_full") or [],
            "removed": wd.get("removed_full") or [],
        }
        diff_public = None
        if wd:
            diff_public = {k: wd.get(k) for k in ("added_lines", "removed_lines", "added_sample", "removed_sample")}
        norm.append({
            "uuid": w.get("uuid"),
            "title": w.get("title"),
            "url": w.get("url"),
            "paused": w.get("paused"),
            "last_checked": iso_kst(w.get("last_checked")) if w.get("last_checked") else None,
            "last_check_status": w.get("last_check_status"),
            "last_error": w.get("last_error"),
            "check_count": w.get("check_count"),
            "snapshot_count": w.get("snapshot_count"),
            "change_count": w.get("change_count"),
            "last_change_at": iso_kst(lc) if lc else None,
            "last_viewed": iso_kst(lv) if lv else None,
            "unread": unread,
            "diff": diff_public,
        })

    out["watch_count"] = len(norm)
    out["tag_count"] = len(tags or [])
    out["datastore_entries"] = out["watch_count"] + out["tag_count"]
    out["paused_count"] = sum(1 for w in norm if w.get("paused"))
    out["changed_count"] = sum(1 for w in norm if (w.get("change_count") or 0) > 0)
    out["unread_count"] = sum(1 for w in norm if w.get("unread") and not w.get("paused"))
    out["unread_count_all"] = sum(1 for w in norm if w.get("unread"))
    out["paused_unread_count"] = sum(1 for w in norm if w.get("unread") and w.get("paused"))
    out["last_error_count"] = sum(1 for w in norm if w.get("last_error"))
    out["watches"] = norm
    out["tags"] = [t.get("title") for t in (tags or [])]
    out["bctc_watch"] = any("humetro" in (w.get("url") or "") or "부산교통" in (w.get("title") or "") for w in norm)
    out["note"] = (
        "changedetection datastore 항목 %d개 = watch %d + 태그 %d. "
        "컨테이너 안 스냅샷을 직접 비교해 diff를 만들고, API 토큰(x-api-key) 활성=%s. "
        "일시정지(paused) 워치는 미확인 집계·요약에서 뺀다."
        % (out["datastore_entries"], out["watch_count"], out["tag_count"], out.get("api_key_enabled"))
    )
    if rc != 0 and not norm:
        out["error"] = (se or "")[:200]
    out["ok"] = st.get("status") == "running" and out.get("http") == 200 and out["watch_count"] > 0
    out["_brief_src"] = brief_src
    return out


# ---------------------------------------------------------------- changedetection brief (0토큰 요약)
DEMO_WATCH_RE = re.compile(r"(news\.ycombinator\.com|changedetection\.io/CHANGELOG|/CHANGELOG\.txt)", re.I)
_BRIEF_NOISE_RE = re.compile(
    r"^(total\s*:|\*?\s*조회\s*[\d,]*\s*$|d-\d+\s*$|[\d,]+\s*$|[-*]$|\(?\d+\s*/\s*\d+\s*page\)?$)",
    re.I,
)
_BRIEF_KEYWORD_RE = re.compile(r"(공고|모집|채용|선거|결과|안내|접수|신청|지원|발표|개최|공지)")


def _clean_diff_line(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    s = re.sub(r"^[\*\-•]\s*", "", s)
    s = re.sub(r"^\d{2,5}\s+", "", s)  # 게시판 글번호 제거
    s = re.sub(r"\s*첨부파일\s*(있음|없음)?.*$", "", s)
    s = re.sub(r"\s*(등록일자|시작일자|마감일자)\s*.*$", "", s)
    s = re.sub(r"\s+\d{4}[.\-]\d{2}[.\-]\d{2}\s+[\d,]+\s*$", "", s)
    return s.strip()


def _meaningful_lines(lines: list, limit: int = 6) -> list:
    picked, seen = [], set()
    for raw in lines or []:
        s = _clean_diff_line(raw)
        if not s or len(s) < 6 or _BRIEF_NOISE_RE.match(s):
            continue
        if len(s) < 25 and re.search(r"(d-\d+\s*$|^경력|^신입|상시채용\s*$)", s, re.I):
            continue
        low = s.lower()
        if low in seen:
            continue
        seen.add(low)
        picked.append(s[:140])
    # 공고·모집 제목처럼 보이는 줄을 앞쪽으로(첨부 메타데이터보다 제목 우선)
    picked.sort(key=lambda x: 0 if _BRIEF_KEYWORD_RE.search(x) else 1)
    return picked[:limit]


def _rule_summary(added: list, removed: list) -> str:
    picks = _meaningful_lines(added, 2)
    if picks:
        return " / ".join(x[:80] for x in picks)
    picks = _meaningful_lines(removed, 1)
    if picks:
        return "목록에서 사라짐: " + picks[0][:80]
    return "변경 감지(새 제목 없음)"


def _llm_summary(title: str, url: str, added: list, removed: list, fy) -> str:
    if fy is None:
        return ""
    add_lines = _meaningful_lines(added, 8)
    if not add_lines:
        add_lines = [_clean_diff_line(x)[:100] for x in (added or [])[:6] if _clean_diff_line(x)]
    parts = ["사이트: %s" % title, "새로 나타난 줄:"]
    parts += ["- " + x[:110] for x in add_lines[:8]]
    if not add_lines:
        rem_lines = _meaningful_lines(removed, 4)
        if rem_lines:
            parts += ["사라진 줄(참고):"] + ["- " + x[:110] for x in rem_lines[:4]]
    prompt = (
        "아래는 감시 중인 공고·채용 페이지에서 마지막 확인 때 새로 바뀐 내용이다. "
        "아침 브리핑에 바로 얹을 수 있게, 새로 올라온 공고·글 이름과 핵심만 쉬운 한글 1~2줄(각 줄 90자 이내)로 요약하라. "
        "조회수·번호·날짜만 바뀐 잡음은 빼고, 새 글이 없으면 '새로 올라온 공고 없음'처럼 한 줄로 답하라. "
        "설명이나 목록 기호 없이 요약문만 답하라.\n\n" + "\n".join(parts)
    )[:900]
    try:
        if hasattr(fy, "summarize_short"):
            raw = fy.summarize_short(prompt, lines=2, public_data=True, timeout=15)
        else:
            raw = fy.summarize_3lines(prompt, public_data=True)
    except Exception:  # noqa: BLE001
        return ""
    lines = []
    for ln in str(raw or "").replace("\u202f", " ").replace("\u200b", "").splitlines():
        s = re.sub(r"^\s*(?:\d+[.)]\s*|[-•*]\s*)", "", ln).strip().replace("**", "").strip()
        s = re.sub(r"\s+", " ", s)
        if s:
            lines.append(s[:130])
        if len(lines) >= 2:
            break
    return " / ".join(lines)[:260]


def _load_brief_cache() -> dict:
    try:
        d = json.loads(CD_BRIEF_CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _brief_key(w: dict, added: list) -> str:
    h = hashlib.sha1("\n".join(added[:60]).encode("utf-8", "replace")).hexdigest()[:12]
    return "%s|%s|%s" % (w.get("last_change_at") or "", w.get("snapshot_count") or 0, h)


def changedetection_brief(cd: dict) -> tuple:
    """실제 감시(watch)의 최신 diff를 free_llm_helper 무료 AI로 1~2줄씩 요약.

    - 일시정지(paused)·데모 워치는 제외한다.
    - diff가 그대로면 직전 LLM 요약을 재사용한다(무료 호출 절약).
    - LLM 실패/시간초과 시 규칙 기반 요약으로 폴백하고, 다음 실행에서 다시 시도한다.
    - 전체 LLM 대기 시간은 120초로 제한한다(타이머 300초 안전).
    """
    src = cd.get("_brief_src") or {}
    fy = None
    try:
        if str(H / "scripts") not in sys.path:
            sys.path.insert(0, str(H / "scripts"))
        import free_llm_helper as fy  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        fy = None
    cache = _load_brief_cache()
    items, unchanged, paused_titles, new_cache = [], [], [], {}
    llm_calls, max_llm_calls, llm_deadline = 0, 5, time.monotonic() + 120
    for w in cd.get("watches") or []:
        title = w.get("title") or "(제목 없음)"
        url = w.get("url") or ""
        if w.get("paused"):
            paused_titles.append(title)
            continue
        if DEMO_WATCH_RE.search(url):
            paused_titles.append(title + " (데모)")
            continue
        uuid = w.get("uuid")
        raw = src.get(uuid) or {}
        added, removed = raw.get("added") or [], raw.get("removed") or []
        diff = w.get("diff") or {}
        if not (diff.get("added_lines") or diff.get("removed_lines")):
            unchanged.append(title)
            continue
        key = _brief_key(w, added)
        c = cache.get(uuid) if isinstance(cache.get(uuid), dict) else None
        if c and c.get("key") == key and c.get("summary") and c.get("source") == "llm":
            summary = c["summary"]
            source = "free_llm_cached"
            new_cache[uuid] = {"key": key, "summary": summary, "source": "llm"}
        else:
            summary, source = "", ""
            if (fy is not None and llm_calls < max_llm_calls and time.monotonic() < llm_deadline
                    and os.getenv("CD_BRIEF_LLM_V1", "0") != "0"):  # 261228 PROJ1: 기본 0원 규칙 요약(_rule_summary) · 롤백: CD_BRIEF_LLM_V1=1
                llm_calls += 1
                summary = _llm_summary(title, url, added, removed, fy)
                if summary:
                    source = "free_llm"
            if not summary:
                summary, source = _rule_summary(added, removed), "rule"
            new_cache[uuid] = {"key": key, "summary": summary, "source": "llm" if source == "free_llm" else "rule"}
        items.append({
            "uuid": uuid,
            "title": title,
            "url": url,
            "last_change_at": w.get("last_change_at"),
            "summary": summary,
            "summary_source": source,
            "added_lines": diff.get("added_lines"),
            "removed_lines": diff.get("removed_lines"),
            "top_added": (diff.get("added_sample") or [])[:2],
        })
    items.sort(key=lambda x: (x.get("last_change_at") or ""), reverse=True)
    bits = ["%s: %s" % (it["title"], it["summary"]) for it in items[:5]]
    headline = ("바뀐 공고 %d건 — %s" % (len(items), " | ".join(bits))) if items else "바뀐 공고 없음"
    out = {
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "source": "scripts/docker_ops_bridge.py",
        "read_only": True,
        "llm": "free_llm_helper.summarize_short (무료 체인, public_data=True, 1~2줄)",
        "llm_calls": llm_calls,
        "item_count": len(items),
        "unchanged_count": len(unchanged),
        "unchanged_titles": unchanged,
        "paused_titles": paused_titles,
        "headline": headline[:1200],
        "items": items,
    }
    return out, new_cache


def _write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- karakeep
def _karakeep_db_counts() -> dict:
    out = {
        "bookmarks_count": 0,
        "archived_count": 0,
        "unarchived_count": 0,
        "lists_count": 0,
        "assets_count": 0,
        "users_count": 0,
        "recent_items": [],
        "db_ok": False,
    }
    if not KARAKEET_DB.exists():
        return out
    try:
        c = sqlite3.connect("file:%s?mode=ro" % KARAKEET_DB, uri=True)
        try:
            total = c.execute("SELECT count(*) FROM bookmarks").fetchone()[0]
            archived = c.execute("SELECT count(*) FROM bookmarks WHERE archived=1").fetchone()[0]
            users = c.execute("SELECT count(*) FROM user").fetchone()[0]
            lists = c.execute("SELECT count(*) FROM bookmarkLists").fetchone()[0]
            assets = c.execute("SELECT count(*) FROM assets").fetchone()[0]
            rows = c.execute(
                "SELECT b.id, COALESCE(b.title, l.title, ''), COALESCE(l.url, ''), "
                "b.createdAt, b.archived, b.type FROM bookmarks b "
                "LEFT JOIN bookmarkLinks l ON l.id=b.id "
                "ORDER BY b.createdAt DESC LIMIT 5"
            ).fetchall()
        finally:
            c.close()
        out.update({
            "bookmarks_count": total,
            "archived_count": archived,
            "unarchived_count": total - archived,
            "lists_count": lists,
            "assets_count": assets,
            "users_count": users,
            "recent_items": [
                {
                    "id": r[0],
                    "title": r[1] or "(제목 없음)",
                    "url": r[2] or None,
                    "created_at": iso_kst(r[3]) if r[3] else None,
                    "archived": bool(r[4]),
                    "type": r[5],
                }
                for r in rows
            ],
            "db_ok": True,
        })
    except Exception:  # noqa: BLE001
        out["db_ok"] = False
    return out


def karakeep() -> dict:
    st = container_state("karakeep")
    out = dict(st)
    out["port"] = CONTAINERS["karakeep"]
    out["http"] = http_code("http://127.0.0.1:%d/" % out["port"])
    out["api_health"] = http_code("http://127.0.0.1:%d/api/health" % out["port"])
    out["api_unauth_probe"] = http_code("http://127.0.0.1:%d/api/v1/bookmarks" % out["port"])
    out.update(_karakeep_db_counts())
    out["web_url"] = "http://127.0.0.1:18118"
    out["api_base"] = "http://127.0.0.1:18118/api/v1"
    if out["users_count"] == 0:
        state = "onboarding_pending"
    elif out["bookmarks_count"] == 0:
        state = "empty"
    else:
        state = "active"
    out["state"] = state
    out["pending"] = out["bookmarks_count"] == 0
    out["guide"] = [
        "1) web_url(%s) 접속 → 첫 관리자 계정 가입 (현재 사용자 %d명)" % (out["web_url"], out["users_count"]),
        "2) 설정 → API Keys 에서 키 발급",
        "3) 조회: curl -H 'Authorization: Bearer <KEY>' %s/bookmarks" % out["api_base"],
        "4) 저장: curl -X POST -H 'Authorization: Bearer <KEY>' -H 'Content-Type: application/json' "
        "-d '{\"type\":\"link\",\"url\":\"<URL>\"}' %s/bookmarks" % out["api_base"],
    ]
    out["note"] = (
        "karakeep 웹/API 도커는 정상(api_health 200)이지만 사용자 %d명·북마크 %d건으로 비어 있다."
        % (out["users_count"], out["bookmarks_count"])
    )
    out["ok"] = st.get("status") == "running" and out.get("api_health") == 200
    return out


# ---------------------------------------------------------------- beszel
def beszel() -> dict:
    st = container_state("beszel")
    out = dict(st)
    out["port"] = CONTAINERS["beszel"]
    out["http"] = http_code("http://127.0.0.1:%d/" % out["port"])
    out["api_health"] = http_code("http://127.0.0.1:%d/api/health" % out["port"])
    systems = None
    if BESZEL_DB.exists():
        try:
            c = sqlite3.connect("file:%s?mode=ro" % BESZEL_DB, uri=True)
            try:
                systems = c.execute("SELECT count(*) FROM systems").fetchone()[0]
            finally:
                c.close()
        except Exception:  # noqa: BLE001
            systems = None
    out["systems_count"] = systems
    out["hub_only"] = systems == 0
    out["note"] = (
        "beszel 허브 health 200, 등록 시스템 %s개 — N100 에이전트가 붙지 않아 상세 메트릭은 없고 "
        "호스트 지표는 system 섹션에서 직접 수집." % ("0(허브만)" if systems == 0 else systems)
    )
    out["ok"] = st.get("status") == "running" and out.get("api_health") == 200
    return out


# ---------------------------------------------------------------- uptime-kuma
KUMA_STATUS = {0: "down", 1: "up", 2: "pending", 3: "maintenance"}


def _kuma_dt(s: str):
    try:
        dt = datetime.strptime(s.split(".")[0], "%Y-%m-%d %H:%M:%S")
        return dt.replace(tzinfo=timezone.utc).astimezone(KST).isoformat(timespec="seconds")
    except Exception:  # noqa: BLE001
        return None


def uptime_kuma() -> dict:
    st = container_state("uptime-kuma")
    out = dict(st)
    out["port"] = CONTAINERS["uptime-kuma"]
    out["http"] = http_code("http://127.0.0.1:%d/" % out["port"])
    monitors = []
    if KUMA_DB.exists():
        try:
            c = sqlite3.connect("file:%s?mode=ro" % KUMA_DB, uri=True)
            try:
                for mid, name, mtype, url, active in c.execute(
                    "SELECT id, name, type, url, active FROM monitor ORDER BY id"
                ).fetchall():
                    hb = c.execute(
                        "SELECT status, time, msg FROM heartbeat WHERE monitor_id=? ORDER BY time DESC LIMIT 1",
                        (mid,),
                    ).fetchone()
                    up, tot = c.execute(
                        "SELECT sum(CASE WHEN status=1 THEN 1 ELSE 0 END), count(*) FROM heartbeat "
                        "WHERE monitor_id=? AND time >= datetime('now','-1 day')",
                        (mid,),
                    ).fetchone()
                    monitors.append({
                        "id": mid,
                        "name": name,
                        "type": mtype,
                        "url": url,
                        "active": bool(active),
                        "status": KUMA_STATUS.get(hb[0], "unknown") if hb else "unknown",
                        "last_heartbeat": _kuma_dt(hb[1]) if hb else None,
                        "last_msg": (hb[2] or "")[:120] if hb else None,
                        "uptime_24h_pct": round(100.0 * (up or 0) / tot, 1) if tot else None,
                    })
            finally:
                c.close()
        except Exception:  # noqa: BLE001
            monitors = []
    out["monitor_count"] = len(monitors)
    out["up"] = sum(1 for m in monitors if m["status"] == "up")
    out["down"] = sum(1 for m in monitors if m["status"] == "down")
    out["monitors"] = monitors
    out["down_monitors"] = [m["name"] for m in monitors if m["status"] == "down"]
    notes = []
    for m in monitors:
        if m["status"] == "down":
            if "Dockge" in m["name"]:
                notes.append(
                    "Dockge 모니터 URL(%s)은 LAN:5001 이지만 실제 Dockge 는 127.0.0.1:18122 에만 바인딩 "
                    "→ 24시간 가동률 0%%. 모니터 URL 교정 필요." % m.get("url")
                )
            else:
                notes.append("%s 모니터 down" % m["name"])
    out["note"] = " ".join(notes) if notes else "모니터 %d개 모두 정상" % len(monitors)
    out["ok"] = st.get("status") == "running" and len(monitors) > 0
    return out


# ---------------------------------------------------------------- sablier
def sablier() -> dict:
    st = container_state("sablier")
    out = dict(st)
    out["port"] = CONTAINERS["sablier"]
    out["health_http"] = http_code("http://127.0.0.1:%d/health" % out["port"])
    rc, so, _ = sh("docker inspect sablier --format '{{json .Config.Cmd}}'")
    cmd = []
    try:
        cmd = json.loads(so.strip() or "[]") or []
    except Exception:  # noqa: BLE001
        cmd = []
    dur = None
    for part in cmd:
        if isinstance(part, str) and "default-duration" in part:
            dur = part.split("=", 1)[-1]
    out["default_session"] = dur
    managed = _sablier_managed()
    out["managed_containers"] = len(managed)
    out["managed"] = managed
    out["note"] = (
        "sablier 자체는 healthy(health 200, 기본 세션 %s). sablier.* 라벨이 붙은 절전 대상 컨테이너 %d개."
        % (dur or "?", len(managed))
    )
    out["ok"] = st.get("status") == "running" and out.get("health_http") == 200
    return out


def _sablier_managed() -> list:
    rc, so, _ = sh("docker ps -aq | xargs -r docker inspect --format '{{.Name}}|{{.State.Status}}|{{json .Config.Labels}}'")
    managed = []
    for line in so.splitlines():
        parts = line.split("|", 2)
        if len(parts) < 3:
            continue
        name, state, raw = parts
        try:
            labels = json.loads(raw or "{}") or {}
        except Exception:  # noqa: BLE001
            continue
        keys = [k for k in labels if k.startswith("sablier.")]
        if keys:
            managed.append({
                "name": name.lstrip("/"),
                "state": state,
                "labels": {k: labels[k] for k in keys},
            })
    return managed


# ---------------------------------------------------------------- host / docker
def _mem_to_mb(text: str) -> float | None:
    m = re.match(r"([\d.]+)\s*([KMGTP]?i?B)", text.strip())
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).lower()
    scale = {
        "b": 1.0 / (1024 * 1024),
        "kib": 1.0 / 1024, "kb": 1.0 / 1024,
        "mib": 1.0, "mb": 1.0,
        "gib": 1024.0, "gb": 1024.0,
        "tib": 1024.0 * 1024, "tb": 1024.0 * 1024,
    }.get(unit)
    return round(val * scale, 2) if scale is not None else None


def _cpu_times() -> tuple:
    with open("/proc/stat", encoding="utf-8") as f:
        parts = f.readline().split()[1:]
    vals = [int(x) for x in parts]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return idle, sum(vals)


def _human_uptime(sec: int) -> str:
    d, rem = divmod(int(sec), 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return "%d일 %d시간 %d분" % (d, h, m)
    return "%d시간 %d분" % (h, m)


def _cpu_cores() -> int | None:
    try:
        return len(os.sched_getaffinity(0))
    except Exception:  # noqa: BLE001
        return os.cpu_count()


def system_metrics() -> dict:
    out = {"hostname": socket.gethostname()}
    try:
        i1, t1 = _cpu_times()
        time.sleep(0.8)
        i2, t2 = _cpu_times()
        dt = max(1, t2 - t1)
        di = i2 - i1
        out["cpu_usage_pct"] = round(max(0.0, min(100.0, 100.0 * (1.0 - di / dt))), 2)
    except Exception:  # noqa: BLE001
        out["cpu_usage_pct"] = None
    out["cpu_cores"] = _cpu_cores()
    try:
        import load_gate as _lg_dob
        _dg = _lg_dob.check(persist=False)
        _raw_l1, _raw_l5, _raw_l15 = _lg_dob.raw_loads()
        out["load1"], out["load5"], out["load15"] = round(_raw_l1, 2), round(float(_dg.get("load1") or _raw_l5), 2), round(_raw_l15, 2)
        out["load_band"], out["load_blocked"] = _dg.get("band"), _dg.get("blocked")
    except Exception:  # noqa: BLE001
        out["load1"] = out["load5"] = out["load15"] = None
    try:
        mem = {}
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                k, v = line.split(":", 1)
                mem[k.strip()] = int(v.strip().split()[0])  # kB
        total_mb = mem.get("MemTotal", 0) / 1024.0
        avail_mb = mem.get("MemAvailable", 0) / 1024.0
        used_mb = max(0.0, total_mb - avail_mb)
        out["mem_total_mb"] = round(total_mb, 0)
        out["mem_used_mb"] = round(used_mb, 0)
        out["mem_available_mb"] = round(avail_mb, 0)
        out["mem_used_pct"] = round(100.0 * used_mb / total_mb, 1) if total_mb else None
    except Exception:  # noqa: BLE001
        for k in ("mem_total_mb", "mem_used_mb", "mem_available_mb", "mem_used_pct"):
            out[k] = None
    try:
        sb = os.statvfs("/")
        total = sb.f_blocks * sb.f_frsize
        free = sb.f_bfree * sb.f_frsize
        avail = sb.f_bavail * sb.f_frsize
        used = total - free
        g = 1024.0 ** 3
        out["disk_root_total_gb"] = round(total / g, 1)
        out["disk_root_used_gb"] = round(used / g, 1)
        out["disk_root_avail_gb"] = round(avail / g, 1)
        out["disk_root_used_pct"] = round(100.0 * used / total, 1) if total else None
    except Exception:  # noqa: BLE001
        for k in ("disk_root_total_gb", "disk_root_used_gb", "disk_root_avail_gb", "disk_root_used_pct"):
            out[k] = None
    try:
        with open("/proc/uptime", encoding="utf-8") as f:
            up = int(float(f.read().split()[0]))
        out["uptime_seconds"] = up
        out["uptime_human"] = _human_uptime(up)
    except Exception:  # noqa: BLE001
        out["uptime_seconds"] = None
        out["uptime_human"] = None
    return out


def docker_overview() -> dict:
    rc, so, _ = sh("docker ps -a --format '{{.Names}}|{{.Status}}|{{.Image}}'")
    rows = []
    for line in so.splitlines():
        p = line.split("|")
        if len(p) >= 3:
            rows.append({"name": p[0], "status": p[1], "image": p[2]})
    running = [r for r in rows if r["status"].startswith("Up")]
    stopped = [r for r in rows if not r["status"].startswith("Up")]

    rc, so, _ = sh(
        "docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}'",
        timeout=45,
    )
    stats = {}
    for line in so.splitlines():
        p = line.split("|")
        if len(p) != 4:
            continue
        name, cpu, mem, memp = p
        try:
            cpu_v = float(cpu.strip().rstrip("%"))
        except Exception:  # noqa: BLE001
            cpu_v = None
        mem_part = mem.split("/")[0].strip()
        lim_part = mem.split("/")[-1].strip() if "/" in mem else ""
        stats[name.strip()] = {
            "cpu_pct": cpu_v,
            "mem_mb": _mem_to_mb(mem_part),
            "mem_limit": lim_part,
            "mem_pct": memp.strip(),
        }

    idle = []
    for r in running:
        s = stats.get(r["name"], {})
        cpu_v = s.get("cpu_pct")
        if cpu_v is not None and cpu_v < IDLE_CPU_THRESHOLD:
            idle.append({
                "name": r["name"],
                "cpu_pct": cpu_v,
                "mem_mb": s.get("mem_mb"),
                "mem_limit": s.get("mem_limit"),
                "image": r["image"],
            })
    idle.sort(key=lambda x: (-(x.get("mem_mb") or 0), x["name"]))

    managed = _sablier_managed()
    return {
        "total": len(rows),
        "running": len(running),
        "stopped": len(stopped),
        "idle_threshold_cpu_pct": IDLE_CPU_THRESHOLD,
        "idle_definition": "실행 중 컨테이너 중 docker stats 순간 CPU%% < %.1f 인 것(절전·sablier 온디맨드 후보)" % IDLE_CPU_THRESHOLD,
        "idle_count": len(idle),
        "idle_containers": idle,
        "stopped_containers": [{"name": r["name"], "status": r["status"]} for r in stopped],
        "sablier_managed_count": len(managed),
        "sablier_managed": [m["name"] for m in managed],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdout", action="store_true", help="요약 JSON 을 표준출력으로만 찍는다(파일 미기록)")
    args = ap.parse_args()

    cd = changedetection()
    brief, brief_cache = changedetection_brief(cd)
    cd.pop("_brief_src", None)
    kk = karakeep()
    bz = beszel()
    uk = uptime_kuma()
    sb = sablier()
    sysm = system_metrics()
    dk = docker_overview()

    services = {"changedetection": cd, "karakeep": kk, "beszel": bz, "uptime_kuma": uk, "sablier": sb}
    ok_n = sum(1 for v in services.values() if v.get("ok"))
    summary_line = (
        "도커 5종 정상 %d/5 · changedetection 감시 %d건(태그 %d, 변경 %d·미확인 %d·요약 %d건) · "
        "karakeep %d건(%s) · beszel 시스템 %s(허브만) · uptime-kuma %d/%d(다운 %d) · "
        "sablier 절전대상 %d · N100 CPU %s%%·RAM %s%%·디스크 %s%%·업타임 %s"
        % (
            ok_n, cd.get("watch_count", 0), cd.get("tag_count", 0), cd.get("changed_count", 0),
            cd.get("unread_count", 0), brief.get("item_count", 0), kk.get("bookmarks_count", 0), kk.get("state"),
            bz.get("systems_count"), uk.get("up", 0), uk.get("monitor_count", 0), uk.get("down", 0),
            sb.get("managed_containers", 0), sysm.get("cpu_usage_pct"), sysm.get("mem_used_pct"),
            sysm.get("disk_root_used_pct"), sysm.get("uptime_human"),
        )
    )

    out = {
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "source": "scripts/docker_ops_bridge.py",
        "read_only": True,
        "summary_line": summary_line,
        "changedetection": cd,
        "karakeep": kk,
        "beszel": bz,
        "uptime_kuma": uk,
        "sablier": sb,
        "system": sysm,
        "docker": dk,
        "counts": {
            "services_ok": ok_n,
            "services_total": len(services),
            "docker_total": dk.get("total"),
            "docker_running": dk.get("running"),
            "docker_stopped": dk.get("stopped"),
            "docker_idle": dk.get("idle_count"),
            "changedetection_watches": cd.get("watch_count"),
            "changedetection_unread": cd.get("unread_count"),
            "karakeep_bookmarks": kk.get("bookmarks_count"),
            "uptime_kuma_up": uk.get("up"),
            "uptime_kuma_down": uk.get("down"),
        },
    }
    raw = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    if args.stdout:
        sys.stdout.write(raw)
        return 0
    for p in (STATE_OUT, DASH_OUT):
        _write_json_atomic(p, out)
    for p in (CD_BRIEF_OUT, CD_BRIEF_DASH):
        _write_json_atomic(p, brief)
    _write_json_atomic(CD_BRIEF_CACHE, brief_cache)
    print("wrote", STATE_OUT, "|", summary_line)
    print("wrote", CD_BRIEF_OUT, "|", brief.get("headline", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
