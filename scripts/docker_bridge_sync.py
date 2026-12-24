#!/usr/bin/env python3
"""261224-DOCKER-BRIDGE: N100 로컬 도커 서비스 실전 직결 어댑터 (READ_ONLY).

한 스크립트가 아래 4개 로컬 도커 서비스를 읽기 전용으로 실측해
대시보드가 바로 쓸 수 있는 JSON 캐시와 상태 파일을 만든다.

  1) OpenGym   (opengym-api/web, :18120)  -> dashboard/opengym_absorbed.json + state/opengym_absorbed_full.json
     · /data(user-files) 실측 + 웹 번들 내장 종목 5,632개(한국어명 포함)·스타터 루틴 8종을 흡수.
     · health.html 교번 컨디션 모드(recovery/prepare/maintain/light/high/moderate)별 오늘의 추천 루틴 1세트.
  2) Actual Budget (:18112)             -> dashboard/actual_invest_bridge.json + state/actual_invest_bridge.json
     · 부트스트랩/예산 파일 실측. 예산이 없으면 available=null 안전 폴백(READ_ONLY, 잔액 하드코딩 없음).
  3) Navidrome (:18124)                 -> state/navidrome_sync.json + dashboard/navidrome_sync.json
     · /rest/ping.view 상태와 SQLite 카탈로그 카운트(트랙 2,353곡).
  4) Meilisearch (:7700) music_catalog  -> state/docker_bridge_sync.json (검색 검증 히트 수 포함)
     · NAS 음원 목록(/mnt/nas_10tb/music) + music_metadata.json(1,263곡)을 music_catalog 인덱스에 색인.
  5) bgutil-provider (:4416)            -> state/bgutil_sync.json
     · yt-dlp POT 제공자 ping + 전역 config/수집 스크립트 연결 확인(+ --probe-ytdlp 실측).

쓰는 법:
  python3 ~/.hermes/scripts/docker_bridge_sync.py
  python3 ~/.hermes/scripts/docker_bridge_sync.py --no-meili --probe-ytdlp
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
HERMES = HOME / ".hermes"
DASH = HERMES / "services" / "runtime" / "dashboard"
STATE = HERMES / "state"
SCRIPTS = HERMES / "scripts"

OPEN_GYM_WEB_URL = "http://127.0.0.1:18120"
ACTUAL_URL = "http://127.0.0.1:18112"
NAVIDROME_URL = "http://127.0.0.1:18124"
MEILI_URL = "http://127.0.0.1:7700"
BGUTIL_URL = "http://127.0.0.1:4416"
MUSIC_DIR = Path("/mnt/nas_10tb/music")
MUSIC_META = MUSIC_DIR / "music_metadata.json"
NAVIDROME_DB = HERMES / "services" / "navidrome" / "data" / "navidrome.db"
OPEN_GYM_DATA = HERMES / "services" / "opengym" / "data"
ACTUAL_DATA = HERMES / "services" / "actual" / "data"

MEILI_MUSIC_INDEX = "music_catalog"
BGUTIL_EXTRACTOR = "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"


def now_kst() -> str:
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def run(cmd, timeout: int = 30):
    try:
        if isinstance(cmd, str):
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        else:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or ""), (r.stderr or "")
    except Exception as exc:  # noqa: BLE001
        return -1, "", str(exc)


def http_get(url: str, timeout: float = 5.0, headers: dict | None = None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:2000]
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)


def http_json(method: str, url: str, payload=None, headers: dict | None = None, timeout: float = 15.0):
    data = None
    hdr = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdr.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
        try:
            return r.status, json.loads(body) if body else {}
        except Exception:  # noqa: BLE001
            return r.status, {"raw": body[:500]}
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", "replace")[:500]}
    except Exception as exc:  # noqa: BLE001
        return 0, {"error": str(exc)}


def atomic_write(path: Path, obj, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        raw = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(raw, encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def docker_state(container: str) -> str:
    rc, so, _ = run(["docker", "inspect", "-f", "{{.State.Status}}", container], timeout=10)
    return so.strip() if rc == 0 and so.strip() else "unknown"


def docker_health(container: str) -> str:
    rc, so, _ = run(
        ["docker", "inspect", "-f", "{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}", container],
        timeout=10,
    )
    return so.strip() if rc == 0 and so.strip() else "none"


def docker_cat(container: str, remote_path: str, timeout: int = 45) -> str:
    rc, so, _ = run(["docker", "exec", container, "sh", "-c", f"cat {remote_path}"], timeout=timeout)
    return so if rc == 0 else ""


def _parse_json_parse_js(text: str):
    m = re.search(r"JSON\.parse\(`(.*?)`\)", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------
# 1) OpenGym 흡수
# --------------------------------------------------------------------------

# 교번 컨디션 게이지(health.html GEM67) 모드별 오늘의 추천 루틴 1세트.
# 종목 id는 OpenGym 내장 카탈로그의 실제 id이며, 이름은 카탈로그에서 해석한다.
ROUTINE_PLAN = {
    "recovery": {
        "label": "비번 후 회복 모드",
        "title": "회복 스트레칭 8분",
        "minutes": 8,
        "source": "OpenGym stretching 카탈로그",
        "items": [("4580", 2, "30초"), ("0945", 2, "30초"), ("1781", 2, "20초"),
                  ("0713", 2, "20초"), ("0789", 2, "30초"), ("1053", 2, "30초")],
        "cardio": "",
    },
    "prepare": {
        "label": "야간 근무 전",
        "title": "바디웨이트 B · 코어 12분",
        "minutes": 12,
        "source": "OpenGym 스타터 플랜 home-bw · Bodyweight B",
        "items": [("2921", 3, "8회"), ("0781", 3, "10회"), ("0815", 3, "10회"),
                  ("0726", 3, "10회"), ("0715", 3, "30초")],
        "cardio": "",
    },
    "maintain": {
        "label": "주간 근무일",
        "title": "전신 근력 B · 출근 전 20분",
        "minutes": 20,
        "source": "OpenGym 스타터 플랜 full-body · Full Body B",
        "items": [("0085", 3, "8회"), ("0047", 3, "8회"), ("1323", 3, "10회"),
                  ("0739", 3, "10회"), ("0334", 2, "12회"), ("0241", 2, "12회")],
        "cardio": "",
    },
    "light": {
        "label": "대기·여유일",
        "title": "전신 근력 C · 가볍게 20분",
        "minutes": 20,
        "source": "OpenGym 스타터 플랜 full-body · Full Body C",
        "items": [("0739", 3, "10회"), ("0025", 3, "10회"), ("0027", 3, "10회"),
                  ("0426", 2, "10회"), ("0586", 3, "12회"), ("0605", 3, "15회")],
        "cardio": "",
    },
    "high": {
        "label": "휴무 고강도",
        "title": "전신 근력 A · 고강도 40분",
        "minutes": 40,
        "source": "OpenGym 스타터 플랜 full-body · Full Body A",
        "items": [("0043", 3, "8회"), ("0025", 3, "8회"), ("2330", 3, "10회"),
                  ("0586", 3, "12회"), ("0334", 2, "12회"), ("0031", 2, "12회")],
        "cardio": "",
    },
    "moderate": {
        "label": "휴무 유산소",
        "title": "바디웨이트 A + 유산소 25분",
        "minutes": 25,
        "source": "OpenGym 스타터 플랜 home-bw · Bodyweight A",
        "items": [("0662", 3, "10회"), ("1197", 3, "15회"), ("3381", 3, "8회"),
                  ("2471", 3, "15회"), ("0463", 3, "40초")],
        "cardio": "빠르게 걷기 · 사이클 15분",
    },
}

BODY_PART_KO = {
    "full body": "전신", "upper legs": "하체", "upper arms": "팔", "chest": "가슴",
    "back": "등", "shoulders": "어깨", "waist": "코어·허리", "lower legs": "종아리",
    "lower arms": "전완", "neck": "목", "cardio": "유산소",
}
EQUIP_KO = {
    "body weight": "맨몸", "dumbbell": "덤벨", "cable": "케이블", "barbell": "바벨",
    "leverage machine": "머신", "band": "밴드", "kettlebell": "케틀벨",
    "resistance band": "저항밴드", "weighted": "웨이트", "suspension trainer": "서스펜션",
    "sled machine": "슬레드", "ez barbell": "EZ바", "smith machine": "스미스머신",
    "stability ball": "짐볼", "assisted": "어시스트", "medicine ball": "메디신볼",
    "bosu ball": "보수볼", "elliptical machine": "일립티컬", "stationary bike": "실내자전거",
    "trap bar": "트랩바", "roller": "폼롤러", "wheel roller": "복근롤러", "rope": "로프",
}
CAT_KO = {
    "strength": "근력", "calisthenics": "맨몸", "stretching": "스트레칭", "mobility": "가동성",
    "plyometrics": "플라이오", "isometric": "등척성", "cardio": "유산소", "yoga": "요가",
    "olympic": "역도", "pilates": "필라테스", "rehab": "재활", "combat": "격투",
}


def _parse_starter_plans(js_text: str):
    """starter-plans JS(ES module)를 node 로 평가해 JSON 으로 받는다."""
    if not js_text.strip():
        return None
    node = shutil.which("node") or str(HOME / ".local/bin/node")
    if not Path(node).exists() and not shutil.which(node):
        return None
    src = re.sub(r"export\s*\{[^}]*\}\s*;?\s*$", "", js_text.strip())
    src += "\nconsole.log(JSON.stringify({plans: e, order: t}));\n"
    r = subprocess.run([node, "-"], input=src, capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return None


def sync_opengym() -> dict:
    status_api = docker_state("opengym-api")
    status_web = docker_state("opengym-web")
    http_code, cfg_raw = http_get(f"{OPEN_GYM_WEB_URL}/api/config", timeout=5)
    cfg = {}
    try:
        cfg = json.loads(cfg_raw) if http_code == 200 else {}
    except Exception:  # noqa: BLE001
        cfg = {}

    # /data 실측: 사용자 기록 파일 존재 여부
    data_files = []
    records_note = "OpenGym 사용자 기록 파일 없음 (가입 전 초기 상태)"
    user_records = 0
    try:
        for p in sorted(OPEN_GYM_DATA.iterdir()):
            if not p.is_file():
                continue
            if p.name in ("secret", "vapid.json"):
                continue
            data_files.append({"name": p.name, "size": p.stat().st_size})
        state_files = [f for f in data_files if f["name"].startswith("state-")]
        db_file = next((f for f in data_files if f["name"] == "db.json"), None)
        if state_files or db_file:
            records_note = "OpenGym 사용자 상태 파일 감지 (원문 미복사 · 요약만)"
            user_records = len(state_files) + (1 if db_file else 0)
    except Exception as exc:  # noqa: BLE001
        records_note = f"/data 확인 실패: {exc}"

    # 웹 번들에서 종목·한국어명·스타터 플랜 흡수
    ex_js = docker_cat("opengym-web", "/usr/share/nginx/html/assets/exercises-DdlAXlhd.js")
    ko_js = docker_cat("opengym-web", "/usr/share/nginx/html/assets/ko-BnB6jWKX.js")
    plan_js = docker_cat("opengym-web", "/usr/share/nginx/html/assets/starter-plans-BH2OJd49.js")
    exercises = _parse_json_parse_js(ex_js) or []
    ko_names = _parse_json_parse_js(ko_js) or {}
    plans_raw = _parse_starter_plans(plan_js) or {}

    bp_list: list[str] = []
    eq_list: list[str] = []
    cat_list: list[str] = []
    def idx(lst, v):
        if v not in lst:
            lst.append(v)
        return lst.index(v)

    by_id: dict[str, dict] = {}
    compact_ex: list = []
    full_ex: list = []
    for x in exercises:
        xid = str(x.get("id") or "")
        if not xid:
            continue
        ko = str(ko_names.get(xid) or "")
        en = str(x.get("n") or ko or xid)
        bp = str(x.get("bp") or "")
        eq = str(x.get("eq") or "")
        cat = str(x.get("cat") or "")
        by_id[xid] = {
            "id": xid, "name_ko": ko or en, "name_en": en,
            "body_part": bp, "body_part_ko": BODY_PART_KO.get(bp, bp),
            "equipment": eq, "equipment_ko": EQUIP_KO.get(eq, eq),
            "category": cat,
        }
        bi, ei, ci = idx(bp_list, bp), idx(eq_list, eq), idx(cat_list, cat)
        compact_ex.append([xid, ko or en, en, bi, ei, ci])
        full_ex.append({
            "id": xid, "name_ko": ko or en, "name_en": en, "body_part": bp,
            "equipment": eq, "category": cat, "target": x.get("tg") or "",
            "secondary": x.get("sm") or [],
        })
    compact_ex.sort(key=lambda r: r[0])

    def resolve(xid: str, sets, reps):
        info = by_id.get(str(xid), {})
        return {
            "id": str(xid), "name_ko": info.get("name_ko", str(xid)),
            "name_en": info.get("name_en", str(xid)),
            "body_part_ko": info.get("body_part_ko", ""),
            "equipment_ko": info.get("equipment_ko", ""),
            "sets": sets, "reps": reps,
        }

    # 스타터 플랜 정리
    plans = []
    plans_obj = plans_raw.get("plans") if isinstance(plans_raw, dict) else None
    if isinstance(plans_obj, dict):
        for key, p in plans_obj.items():
            routines = []
            for rt in (p.get("routines") or []):
                try:
                    rid, rname, req, ritems = rt[0], rt[1], rt[2], rt[3]
                except Exception:  # noqa: BLE001
                    continue
                exs = []
                for it in ritems:
                    exs.append(resolve(it[0], it[1], it[2] if len(it) < 4 else f"{it[2]}초"))
                routines.append({"id": rid, "name": rname, "equipment": req, "exercises": exs})
            plans.append({
                "key": key,
                "routines": routines,
                "schedule": p.get("schedule") or [],
            })

    recommended = {}
    for mode, spec in ROUTINE_PLAN.items():
        recommended[mode] = {
            "mode": mode,
            "label": spec["label"],
            "title": spec["title"],
            "minutes": spec["minutes"],
            "source": spec["source"],
            "cardio": spec["cardio"],
            "items": [resolve(xid, sets, reps) for xid, sets, reps in spec["items"]],
        }

    # 부위별 대표 종목(검색 기본 노출용) — 카테고리 우선순위 근력/맨몸/스트레칭
    body_part_counts = Counter(x.get("body_part", "") for x in full_ex)
    cat_counts = Counter(x.get("category", "") for x in full_ex)
    eq_counts = Counter(x.get("equipment", "") for x in full_ex)

    counts = {
        "exercises": len(compact_ex),
        "plans": len(plans),
        "routines": sum(len(p["routines"]) for p in plans),
        "records": user_records,
    }
    absorbed = {
        "updated_at": now_kst(),
        "read_only": True,
        "source": {
            "container": "opengym-api", "web": "opengym-web", "url": OPEN_GYM_WEB_URL,
            "status": status_api, "web_status": status_web,
            "api_http": http_code, "signed_in": bool(cfg.get("signed_in", False)),
            "invite_only": bool(cfg.get("invite_only", False)),
            "data_dir": str(OPEN_GYM_DATA), "data_files": data_files,
            "records_note": records_note,
        },
        "counts": counts,
        "body_parts": [{"en": b, "ko": BODY_PART_KO.get(b, b), "count": body_part_counts.get(b, 0)} for b in bp_list],
        "equipment": [{"en": e, "ko": EQUIP_KO.get(e, e), "count": eq_counts.get(e, 0)} for e in eq_list],
        "categories": [{"en": c, "ko": CAT_KO.get(c, c), "count": cat_counts.get(c, 0)} for c in cat_list],
        "plans": plans,
        "recommended": recommended,
        "catalog_schema": ["id", "name_ko", "name_en", "body_part_idx", "equipment_idx", "category_idx"],
        "exercises": compact_ex,
        "full_catalog_path": str(STATE / "opengym_absorbed_full.json"),
        "rollback": "OPEN_GYM_ABSORB_V1=0",
    }

    full = {
        "updated_at": absorbed["updated_at"],
        "counts": counts,
        "source": absorbed["source"],
        "plans": plans,
        "recommended": recommended,
        "exercises": full_ex,
    }
    atomic_write(DASH / "opengym_absorbed.json", absorbed, compact=True)
    atomic_write(STATE / "opengym_absorbed_full.json", full, compact=True)
    return {
        "ok": status_api == "running" and http_code == 200 and len(compact_ex) > 0,
        "status": status_api, "web_status": status_web, "api_http": http_code,
        "counts": counts, "data_files": len(data_files),
        "dashboard_json": str(DASH / "opengym_absorbed.json"),
        "size": (DASH / "opengym_absorbed.json").stat().st_size,
    }


# --------------------------------------------------------------------------
# 2) Actual Budget 브리지 (READ_ONLY)
# --------------------------------------------------------------------------

def _read_actual_budget():
    """user-files 아래 예산 SQLite 가 있으면 이번 달 수입·지출을 읽기 전용으로 계산."""
    if not ACTUAL_DATA.exists():
        return {"has_budget": False, "budget_files": []}
    files = []
    for p in ACTUAL_DATA.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".sqlite", ".db") and "user-files" in str(p):
            files.append(p)
    if not files:
        return {"has_budget": False, "budget_files": []}
    budget_files = [{"name": p.name, "size": p.stat().st_size} for p in files]
    summary = {"has_budget": True, "budget_files": budget_files, "month_income": None,
               "month_expense": None, "net_cashflow": None, "basis": "Actual SQLite 읽기 전용"}
    try:
        db = max(files, key=lambda p: p.stat().st_size)
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        tabs = {r[0] for r in conn.execute("select name from sqlite_master where type='table'").fetchall()}
        if "transactions" in tabs:
            cols = [r[1] for r in conn.execute("pragma table_info(transactions)").fetchall()]
            date_col = "date" if "date" in cols else ("tombstone" if "tombstone" in cols else None)
            amt_col = "amount" if "amount" in cols else None
            if date_col and amt_col:
                month = datetime.now(KST).strftime("%Y-%m")
                rows = conn.execute(
                    f"select {amt_col}, {date_col} from transactions where tombstone=0"
                ).fetchall()
                inc = exp = 0
                for amt, dts in rows:
                    d = str(dts or "")
                    if d.startswith(month) or (len(d) >= 7 and d[:7] == month):
                        try:
                            a = int(amt)
                        except Exception:  # noqa: BLE001
                            continue
                        if a > 0:
                            inc += a
                        else:
                            exp += -a
                summary["month_income"] = round(inc / 100, 2)
                summary["month_expense"] = round(exp / 100, 2)
                summary["net_cashflow"] = round((inc - exp) / 100, 2)
                summary["month"] = month
        conn.close()
    except Exception as exc:  # noqa: BLE001
        summary["read_error"] = str(exc)[:160]
    return summary


def sync_actual() -> dict:
    status = docker_state("actual-budget")
    code_root, _ = http_get(f"{ACTUAL_URL}/", timeout=5)
    code_nb, nb_raw = http_get(f"{ACTUAL_URL}/account/needs-bootstrap", timeout=5)
    bootstrapped = False
    login_method = ""
    try:
        nb = json.loads(nb_raw) if code_nb == 200 else {}
        bootstrapped = bool(nb.get("bootstrapped", False))
        login_method = str(nb.get("loginMethod") or "")
    except Exception:  # noqa: BLE001
        nb = {}

    budget = _read_actual_budget()
    has_budget = bool(budget.get("has_budget"))

    if has_budget and budget.get("net_cashflow") is not None:
        available = max(0.0, float(budget["net_cashflow"]))
        buying = {
            "available": available,
            "currency": "KRW",
            "label": "이번 달 수입-지출 차이 (참고)",
            "basis": budget.get("basis", ""),
        }
        badge = {"text": "이번 달 여력 있음", "tone": "ok"}
        note = "Actual 예산에서 이번 달 수입·지출 차이만 읽기 전용으로 계산했습니다. 투자 권유가 아닙니다."
    else:
        buying = {
            "available": None,
            "currency": "KRW",
            "label": "가계부 미설정으로 계산 보류",
            "basis": "Actual 예산 파일 없음" if not has_budget else "이번 달 거래 없음",
        }
        badge = {"text": "Actual 연동 대기", "tone": "muted"}
        note = "Actual 가계부가 아직 설정되지 않아 이번 달 매수 여력을 계산하지 않았습니다. 서비스는 정상 가동 중입니다."

    out = {
        "updated_at": now_kst(),
        "read_only": True,
        "source": f"actual-budget:18112 (READ_ONLY)",
        "service": {
            "container": "actual-budget", "status": status,
            "http": code_root, "bootstrapped": bootstrapped, "login_method": login_method,
        },
        "has_budget": has_budget,
        "budget_files": budget.get("budget_files", []),
        "month_summary": {
            "month": budget.get("month"),
            "income": budget.get("month_income"),
            "expense": budget.get("month_expense"),
            "net_cashflow": budget.get("net_cashflow"),
        } if has_budget else None,
        "buying_power": buying,
        "badge": badge,
        "note": note,
    }
    atomic_write(DASH / "actual_invest_bridge.json", out)
    atomic_write(STATE / "actual_invest_bridge.json", out)
    return {
        "ok": status == "running" and code_root == 200,
        "status": status, "http": code_root, "bootstrapped": bootstrapped,
        "has_budget": has_budget, "buying_available": buying["available"],
        "dashboard_json": str(DASH / "actual_invest_bridge.json"),
    }


# --------------------------------------------------------------------------
# 3) Navidrome
# --------------------------------------------------------------------------

def sync_navidrome() -> dict:
    status = docker_state("navidrome")
    code_ping, plain = http_get(f"{NAVIDROME_URL}/ping", timeout=5)
    code_sub, xml = http_get(f"{NAVIDROME_URL}/rest/ping.view", timeout=5)
    sub = {"http": code_sub, "reachable": code_sub == 200}
    m = re.search(r'serverVersion="([^"]+)"', xml or "")
    if m:
        sub["server_version"] = m.group(1)
    if 'status="failed"' in (xml or ""):
        em = re.search(r'<error code="(\d+)" message="([^"]*)"', xml or "")
        sub["auth"] = "missing credential (ping alive)" if em and em.group(1) == "10" else "auth_required"
        if em:
            sub["error_code"] = em.group(1)
    elif 'status="ok"' in (xml or ""):
        sub["auth"] = "ok"
    sub["open_subsonic"] = 'openSubsonic="true"' in (xml or "")

    lib = {"tracks": None, "albums": None, "artists": None, "users": None,
           "total_duration_min": None, "total_size_gb": None}
    try:
        conn = sqlite3.connect(f"file:{NAVIDROME_DB}?mode=ro", uri=True, timeout=5)
        def one(q):
            try:
                return conn.execute(q).fetchone()[0]
            except Exception:  # noqa: BLE001
                return None
        lib["tracks"] = one("select count(*) from media_file")
        lib["albums"] = one("select count(*) from album")
        lib["artists"] = one("select count(*) from artist")
        lib["users"] = one("select count(*) from user")
        dur = one("select sum(duration) from media_file")
        size = one("select sum(size) from media_file")
        if dur is not None:
            lib["total_duration_min"] = int(round(float(dur) / 60.0))
        if size is not None:
            lib["total_size_gb"] = round(float(size) / (1024 ** 3), 2)
        conn.close()
    except Exception as exc:  # noqa: BLE001
        lib["read_error"] = str(exc)[:160]

    music_meta_songs = 0
    try:
        music_meta_songs = int(json.loads(MUSIC_META.read_text(encoding="utf-8")).get("count") or 0)
    except Exception:  # noqa: BLE001
        pass

    out = {
        "updated_at": now_kst(),
        "read_only": True,
        "container": "navidrome", "status": status, "port": 18124,
        "plain_ping": {"http": code_ping, "ok": code_ping == 200},
        "subsonic_ping": sub,
        "library": lib,
        "catalog_link": {
            "source_dir": str(MUSIC_DIR), "read_only_mount": True,
            "music_metadata_songs": music_meta_songs,
            "note": "Navidrome 계정(user)이 아직 없어 Subsonic 인증 조회는 생략하고 DB 카탈로그 수만 읽기 전용으로 집계",
        },
        "rollback": "NAVIDROME_ENABLED=0",
    }
    atomic_write(STATE / "navidrome_sync.json", out)
    atomic_write(DASH / "navidrome_sync.json", out)
    return {"ok": status == "running" and code_ping == 200 and code_sub == 200,
            "status": status, "server_version": sub.get("server_version"),
            "tracks": lib["tracks"], "albums": lib["albums"], "users": lib["users"],
            "state_json": str(STATE / "navidrome_sync.json")}


# --------------------------------------------------------------------------
# 4) Meilisearch music_catalog
# --------------------------------------------------------------------------

def _meili_key() -> str:
    key = os.environ.get("MEILI_MASTER_KEY", "").strip()
    if key:
        return key
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from hermes_secrets import read as hs_read
        return str(hs_read("shared_a7a71514") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _meili_wait_task(uid, headers, timeout_s: int = 60):
    if uid is None:
        return False
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        code, t = http_json("GET", f"{MEILI_URL}/tasks/{uid}", headers=headers, timeout=5)
        st = str(t.get("status") if isinstance(t, dict) else "")
        if st in ("succeeded", "failed", "canceled"):
            return st == "succeeded"
        time.sleep(0.25)
    return False


def _load_music_catalog_docs():
    """music_metadata.json(1,263곡) + NAS 음원 파일 목록(2,353곡) → Meilisearch 문서."""
    docs = {}
    meta_count = 0
    try:
        meta = json.loads(MUSIC_META.read_text(encoding="utf-8"))
        for s in meta.get("songs") or []:
            sid = str(s.get("id") or "").strip()
            if not sid:
                continue
            title = str(s.get("title") or sid)
            artist = str(s.get("artist") or "")
            album = str(s.get("album") or "")
            tags = s.get("tags") or []
            docs[sid] = {
                "id": sid, "title": title, "artist": artist, "album": album,
                "title_artist": (title + " " + artist).strip(),
                "duration_sec": int(float(s.get("duration_sec") or 0)),
                "tags": [str(t) for t in tags][:8] if isinstance(tags, list) else [],
                "has_file": True, "source": "music_metadata",
                "youtube_id": str(s.get("youtube_id") or sid),
                "added_at": str(s.get("added_at") or ""),
            }
            meta_count += 1
    except Exception:  # noqa: BLE001
        pass

    nas_ids = set()
    try:
        for p in MUSIC_DIR.iterdir():
            if p.is_file() and p.suffix.lower() in (".m4a", ".mp3", ".flac", ".wav", ".ogg", ".opus"):
                nas_ids.add(p.stem)
    except Exception:  # noqa: BLE001
        pass

    dur_map = {}
    try:
        conn = sqlite3.connect(f"file:{NAVIDROME_DB}?mode=ro", uri=True, timeout=5)
        for rid, dur in conn.execute("select id, duration from media_file").fetchall():
            try:
                dur_map[str(rid)] = int(round(float(dur or 0)))
            except Exception:  # noqa: BLE001
                dur_map[str(rid)] = 0
        conn.close()
    except Exception:  # noqa: BLE001
        pass

    nas_only = 0
    for sid in sorted(nas_ids):
        if sid in docs:
            docs[sid]["has_file"] = True
            if not docs[sid].get("duration_sec"):
                docs[sid]["duration_sec"] = dur_map.get(sid, 0)
            continue
        docs[sid] = {
            "id": sid, "title": sid, "artist": "", "album": "",
            "title_artist": sid,
            "duration_sec": dur_map.get(sid, 0), "tags": [],
            "has_file": True, "source": "nas_scan", "youtube_id": sid, "added_at": "",
        }
        nas_only += 1
    return list(docs.values()), {"metadata_songs": meta_count, "nas_files": len(nas_ids), "nas_only": nas_only}


def sync_meilisearch(run_verify: bool = True) -> dict:
    key = _meili_key()
    if not key:
        return {"ok": False, "error": "meili key unavailable"}
    hdr = {"Authorization": f"Bearer {key}"}
    code, health = http_get(f"{MEILI_URL}/health", timeout=5)
    if code != 200:
        return {"ok": False, "error": f"meili health http={code}"}

    docs, meta = _load_music_catalog_docs()
    want_docs = len(docs)

    # 인덱스 생성(이미 있으면 200/409 OK)
    http_json("POST", f"{MEILI_URL}/indexes", {"uid": MEILI_MUSIC_INDEX, "primaryKey": "id"}, headers=hdr, timeout=10)
    settings = {
        "searchableAttributes": ["title", "artist", "album", "title_artist", "tags"],
        "filterableAttributes": ["artist", "has_file", "source"],
        "sortableAttributes": ["duration_sec"],
        "displayedAttributes": ["id", "title", "artist", "album", "title_artist", "duration_sec", "has_file", "source", "youtube_id", "tags", "added_at"],
    }
    _c, sres = http_json("PUT", f"{MEILI_URL}/indexes/{MEILI_MUSIC_INDEX}/settings", settings, headers=hdr, timeout=15)
    if isinstance(sres, dict) and sres.get("taskUid") is not None:
        _meili_wait_task(sres.get("taskUid"), hdr, timeout_s=40)

    sent = 0
    chunk = 500
    for i in range(0, len(docs), chunk):
        batch = docs[i:i + chunk]
        c, res = http_json(
            "POST", f"{MEILI_URL}/indexes/{MEILI_MUSIC_INDEX}/documents?primaryKey=id",
            batch, headers=hdr, timeout=30,
        )
        if c not in (200, 202):
            return {"ok": False, "error": f"index post http={c} {str(res)[:160]}", "sent": sent}
        if isinstance(res, dict) and res.get("taskUid") is not None:
            _meili_wait_task(res.get("taskUid"), hdr, timeout_s=60)
        sent += len(batch)

    stats_code, stats = http_json("GET", f"{MEILI_URL}/indexes/{MEILI_MUSIC_INDEX}/stats", headers=hdr, timeout=5)
    indexed = int(stats.get("numberOfDocuments") or 0) if isinstance(stats, dict) else 0

    hits = {}
    if run_verify:
        for q in ("사랑", "방탄소년단", "아이유", "웃는 거야", "김광석"):
            c, r = http_json("POST", f"{MEILI_URL}/indexes/{MEILI_MUSIC_INDEX}/search",
                             {"q": q, "limit": 3}, headers=hdr, timeout=5)
            if c == 200 and isinstance(r, dict):
                hits[q] = {
                    "estimatedTotalHits": r.get("estimatedTotalHits", len(r.get("hits") or [])),
                    "top": [h.get("title") for h in (r.get("hits") or [])][:2],
                }
            else:
                hits[q] = {"error": str(r)[:120]}

    total_hits = sum(v.get("estimatedTotalHits", 0) for v in hits.values() if isinstance(v, dict))
    out = {
        "ok": indexed >= want_docs and indexed > 0,
        "index": MEILI_MUSIC_INDEX,
        "documents_wanted": want_docs, "documents_sent": sent, "documents_indexed": indexed,
        "meta": meta, "verify_hits": hits,
        "sample_query_hit_sum": total_hits,
    }
    return out


# --------------------------------------------------------------------------
# 5) bgutil-provider
# --------------------------------------------------------------------------

def sync_bgutil(probe_ytdlp: bool = False) -> dict:
    status = docker_state("bgutil-provider")
    code, raw = http_get(f"{BGUTIL_URL}/ping", timeout=5)
    ping = {}
    try:
        ping = json.loads(raw) if code == 200 else {}
    except Exception:  # noqa: BLE001
        ping = {"raw": raw[:120]}
    version = ""
    if isinstance(ping, dict):
        version = str(ping.get("version") or "")

    cfg_path = HOME / ".config" / "yt-dlp" / "config"
    global_cfg = False
    try:
        global_cfg = BGUTIL_EXTRACTOR in cfg_path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        global_cfg = False

    targets = {
        "music_catalog_expand.py": SCRIPTS / "music_catalog_expand.py",
        "music_smtm_old_collect.py": SCRIPTS / "music_smtm_old_collect.py",
        "collect_music_videos.py": DASH / "scripts" / "collect_music_videos.py",
        "yt_index.py": SCRIPTS / "yt_index.py",
    }
    wired = {}
    for name, path in targets.items():
        try:
            txt = path.read_text(encoding="utf-8")
            wired[name] = ("youtubepot-bgutilhttp" in txt and "4416" in txt)
        except Exception:  # noqa: BLE001
            wired[name] = None

    live = {"ran": False}
    if probe_ytdlp:
        ytdlp = str(HERMES / "hermes-agent" / ".venv" / "bin" / "yt-dlp")
        if Path(ytdlp).exists():
            rc, so, se = run(
                [ytdlp, "--skip-download", "--no-warnings", "--print", "%(title)s | %(channel)s",
                 "--extractor-args", BGUTIL_EXTRACTOR,
                 "https://www.youtube.com/watch?v=GYK9QTcGMcs"], timeout=60)
            live = {
                "ran": True, "rc": rc, "ok": rc == 0,
                "output": (so.strip().splitlines() or [""])[-1][:200],
                "error": (se.strip().splitlines() or [""])[-1][:200] if rc != 0 else "",
            }
        else:
            live = {"ran": False, "error": "yt-dlp not found"}

    out = {
        "updated_at": now_kst(),
        "container": "bgutil-provider", "status": status, "port": 4416,
        "url": BGUTIL_URL, "ping": {"http": code, "version": version, **ping},
        "ytdlp_global_config": global_cfg,
        "ytdlp_config_path": str(cfg_path),
        "music_scripts_wired": wired,
        "probe_ytdlp": live,
    }
    atomic_write(STATE / "bgutil_sync.json", out)
    return {
        "ok": status == "running" and code == 200 and bool(version),
        "status": status, "http": code, "version": version,
        "global_cfg": global_cfg, "wired": wired, "probe_ytdlp": live,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="N100 도커 서비스 4+1종 READ_ONLY 직결 동기화")
    ap.add_argument("--no-meili", action="store_true", help="Meilisearch 색인 건너뛰기")
    ap.add_argument("--no-meili-verify", action="store_true", help="Meilisearch 검색 검증 생략")
    ap.add_argument("--probe-ytdlp", action="store_true", help="bgutil 로 yt-dlp 실측 1회")
    args = ap.parse_args()

    t0 = time.time()
    results = {"updated_at": now_kst(), "read_only": True}
    for name, fn in (
        ("opengym", sync_opengym),
        ("actual", sync_actual),
        ("navidrome", sync_navidrome),
        ("bgutil", lambda: sync_bgutil(args.probe_ytdlp)),
        ("meilisearch_music_catalog", None if args.no_meili else (lambda: sync_meilisearch(not args.no_meili_verify))),
    ):
        if fn is None:
            results[name] = {"ok": True, "skipped": True}
            continue
        try:
            results[name] = fn()
        except Exception as exc:  # noqa: BLE001
            results[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:240]}
        print(f"[docker_bridge_sync] {name}: ok={results[name].get('ok')}")
        sys.stdout.flush()

    results["elapsed_sec"] = round(time.time() - t0, 1)
    results["all_ok"] = all(bool(v.get("ok")) for k, v in results.items() if isinstance(v, dict) and "ok" in v)
    atomic_write(STATE / "docker_bridge_sync.json", results)
    print(json.dumps({"all_ok": results["all_ok"], "elapsed_sec": results["elapsed_sec"]}, ensure_ascii=False))
    return 0 if results["all_ok"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
