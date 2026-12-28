#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""busan_realestate_watch.py — 부산 부동산 실거래가·관심단지 변동 추적기 (261223-BUSAN-REALESTATE1).

기존 자산 재활용:
  - 설정: ~/.hermes/state/realestate_watch.json
  - 저장소: ~/.hermes/data/research.db (realestate_trades 테이블)
  - 웹변동감시: changedetection (127.0.0.1:18116)
  - 알림: ntfy_core_push.push_notice 정본 경로 + tools/notify_dedupe.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERMES_HOME = pathlib.Path(os.environ.get("HERMES_HOME", str(pathlib.Path.home() / ".hermes")))
CONFIG_PATH = pathlib.Path(os.environ.get("REALESTATE_WATCH_CONFIG", str(HERMES_HOME / "state/realestate_watch.json")))
DB_PATH = pathlib.Path(os.environ.get("RESEARCH_DB_PATH", str(HERMES_HOME / "data/research.db")))

_TOOLS_DIR = str(pathlib.Path(__file__).resolve().parent / "tools")
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS realestate_trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lawd_cd TEXT NOT NULL,
  district_name TEXT NOT NULL DEFAULT '',
  dong TEXT NOT NULL DEFAULT '',
  apt_name TEXT NOT NULL,
  area_m2 REAL NOT NULL,
  floor INTEGER NOT NULL DEFAULT 0,
  deal_ymd TEXT NOT NULL,
  deal_day INTEGER NOT NULL DEFAULT 0,
  deal_amount_man INTEGER NOT NULL,
  build_year INTEGER DEFAULT NULL,
  deal_type TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'molit_api',
  trade_hash TEXT NOT NULL UNIQUE,
  fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_re_trades_complex
  ON realestate_trades(lawd_cd, dong, apt_name, area_m2);
CREATE INDEX IF NOT EXISTS idx_re_trades_ymd
  ON realestate_trades(deal_ymd, deal_day);
"""


def load_config(path: pathlib.Path = CONFIG_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def init_db(db_path: pathlib.Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    return conn


def verify_db(path=DB_PATH):
    """Read-only structure check. No DDL, row scan, or initialization."""
    expected_cols = {"id", "lawd_cd", "district_name", "dong", "apt_name", "area_m2",
                     "floor", "deal_ymd", "deal_day", "deal_amount_man", "build_year",
                     "deal_type", "source", "trade_hash", "fetched_at"}
    expected_idx = {"idx_re_trades_complex": ["lawd_cd", "dong", "apt_name", "area_m2"],
                    "idx_re_trades_ymd": ["deal_ymd", "deal_day"]}
    conn = None
    try:
        p = pathlib.Path(path).resolve(strict=True)
        if not p.is_file():
            return 2
        conn = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True, timeout=3)
        conn.execute("PRAGMA query_only=ON")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(realestate_trades)")}
        indices = list(conn.execute("PRAGMA index_list(realestate_trades)"))
        index_cols = {r[1]: [x[0] for x in conn.execute(
            "SELECT name FROM pragma_index_info(?) ORDER BY seqno", (r[1],))]
                      for r in indices if r[4] == 0}
        unique_ok = any(r[2] == 1 and r[4] == 0 and index_cols.get(r[1]) == ["trade_hash"] for r in indices)
        return 0 if expected_cols <= cols and unique_ok and all(index_cols.get(k) == v for k, v in expected_idx.items()) else 1
    except (OSError, sqlite3.Error):
        return 2
    finally:
        if conn is not None:
            conn.close()


def _classify_service_checks(results):
    details, any_fail, any_unknown = {}, False, False
    for name in ("changedetection", "ntfy"):
        item = results.get(name) if isinstance(results, dict) else None
        status = item.get("status") if isinstance(item, dict) else None
        ok = item.get("ok") if isinstance(item, dict) else None
        if type(status) is int and ok is True and 200 <= status < 300:
            details[name] = {"status": "PASS", "http_status": status}
        elif type(ok) is bool and ok is False:
            details[name] = {"status": "FAIL", "http_status": status if type(status) is int else None}
            any_fail = True
        else:
            details[name] = {"status": "UNKNOWN"}
            any_unknown = True
    return (1 if any_fail else (2 if any_unknown else 0)), details


def _text(elem: ET.Element, *tags: str) -> str:
    for t in tags:
        child = elem.find(t)
        if child is not None and child.text:
            return child.text.strip()
    return ""


def _parse_int(val: str, default: int = 0) -> int:
    cleaned = "".join(ch for ch in (val or "") if ch.isdigit() or ch == "-")
    try:
        return int(cleaned) if cleaned else default
    except ValueError:
        return default


def _parse_float(val: str, default: float = 0.0) -> float:
    try:
        return float((val or "").replace(",", "").strip())
    except ValueError:
        return default


def _normalize_item(raw: dict, lawd_cd: str, district_name: str, default_ym: str) -> dict | None:
    apt_name = (raw.get("aptNm") or raw.get("아파트") or raw.get("apt_name") or "").strip()
    dong = (raw.get("umdNm") or raw.get("법정동") or raw.get("dong") or "").strip()
    amt_str = str(raw.get("dealAmount") or raw.get("거래금액") or raw.get("deal_amount_man") or "")
    amount_man = _parse_int(amt_str, 0)
    if not apt_name or amount_man <= 0:
        return None

    area_m2 = round(_parse_float(str(raw.get("excluUseAr") or raw.get("전용면적") or raw.get("area_m2") or "0")), 2)
    floor = _parse_int(str(raw.get("floor") or raw.get("층") or "0"), 0)
    yr = _parse_int(str(raw.get("dealYear") or raw.get("년") or default_ym[:4]), int(default_ym[:4]))
    mo = _parse_int(str(raw.get("dealMonth") or raw.get("월") or default_ym[4:6]), int(default_ym[4:6]))
    day = _parse_int(str(raw.get("dealDay") or raw.get("일") or "0"), 0)
    deal_ymd = f"{yr:04d}{mo:02d}"
    build_year = _parse_int(str(raw.get("buildYear") or raw.get("건축년도") or "0"), 0) or None
    deal_type = (raw.get("dealingGbn") or raw.get("거래유형") or raw.get("deal_type") or "").strip()

    key_str = f"{lawd_cd}|{deal_ymd}|{day}|{dong}|{apt_name}|{area_m2:.2f}|{floor}|{amount_man}"
    trade_hash = hashlib.sha1(key_str.encode("utf-8")).hexdigest()[:24]
    return {
        "lawd_cd": lawd_cd,
        "district_name": district_name,
        "dong": dong,
        "apt_name": apt_name,
        "area_m2": area_m2,
        "floor": floor,
        "deal_ymd": deal_ymd,
        "deal_day": day,
        "deal_amount_man": amount_man,
        "build_year": build_year,
        "deal_type": deal_type,
        "trade_hash": trade_hash,
    }


def parse_molit_payload(raw_bytes: bytes, lawd_cd: str, district_name: str, deal_ymd: str) -> tuple[list[dict], str | None]:
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return [], "empty_response"

    if text.startswith("{") or text.startswith("["):
        data = json.loads(text)
        if isinstance(data, list):
            items = data
        else:
            body = (data.get("response") or {}).get("body") or {}
            header = (data.get("response") or {}).get("header") or {}
            code = str(header.get("resultCode") or "")
            if code and code not in ("00", "000"):
                return [], f"api_error:{code}:{header.get('resultMsg', '')}"
            raw_items = (body.get("items") or {}).get("item") if isinstance(body.get("items"), dict) else body.get("items")
            if isinstance(raw_items, dict):
                items = [raw_items]
            elif isinstance(raw_items, list):
                items = raw_items
            else:
                items = []
        trades = [t for item in items if (t := _normalize_item(item, lawd_cd, district_name, deal_ymd))]
        return trades, None

    root = ET.fromstring(text)
    err_msg = _text(root, ".//returnAuthMsg", ".//errMsg")
    result_code = _text(root, ".//resultCode", ".//returnReasonCode")
    if result_code and result_code not in ("00", "000"):
        return [], f"api_error:{result_code}:{err_msg or _text(root, './/resultMsg')}"

    trades = []
    for elem in root.findall(".//item"):
        raw = {child.tag: (child.text or "").strip() for child in elem}
        t = _normalize_item(raw, lawd_cd, district_name, deal_ymd)
        if t:
            trades.append(t)
    return trades, None


def fetch_molit_trades(api_url: str, service_key: str, lawd_cd: str, district_name: str, deal_ymd: str) -> tuple[list[dict], str | None]:
    qs = urllib.parse.urlencode({
        "serviceKey": service_key,
        "LAWD_CD": lawd_cd,
        "DEAL_YMD": deal_ymd,
        "numOfRows": "1000",
        "pageNo": "1",
    })
    req = urllib.request.Request(f"{api_url}?{qs}", headers={"User-Agent": "HermesBusanRealEstate/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return parse_molit_payload(resp.read(), lawd_cd, district_name, deal_ymd)
    except urllib.error.HTTPError as exc:
        return [], f"http_{exc.code}"
    except Exception as exc:
        return [], f"fetch_err:{str(exc)[:100]}"


def match_watch_target(trade: dict, config: dict) -> tuple[bool, bool]:
    """(관심_지역_여부, 핵심_지정단지_여부)를 반환한다."""
    for c in config.get("complexes", []):
        if c.get("lawd_cd") != trade["lawd_cd"]:
            continue
        if c.get("dong") and c["dong"] != trade["dong"]:
            continue
        if c.get("name") and c["name"] not in trade["apt_name"]:
            continue
        tol = float(c.get("area_tolerance", 3.0))
        target_area = float(c.get("area_m2", 0))
        if target_area > 0 and abs(trade["area_m2"] - target_area) > tol:
            continue
        return True, True

    for d in config.get("districts", []):
        if d.get("lawd_cd") == trade["lawd_cd"]:
            dongs = d.get("dongs") or []
            if not dongs or trade["dong"] in dongs:
                return True, False
    return False, False


def send_ntfy_alert(ntfy_url: str, event_id: str, title: str, body: str, dry_run: bool = False) -> dict:
    try:
        import notify_dedupe
        dedupe_res = notify_dedupe.should_send(event_id, critical=False)
    except Exception as exc:
        dedupe_res = {"send": True, "reason": f"dedupe_fallback:{exc}"}

    if not dedupe_res.get("send"):
        return {"sent": False, "reason": dedupe_res.get("reason", "dedupe_blocked")}

    if dry_run:
        return {"sent": False, "reason": "dry_run", "title": title, "body": body}

    try:
        try:
            import ntfy_core_push
        except ImportError:
            _sd = str(pathlib.Path(__file__).resolve().parent)
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            import ntfy_core_push
        res = ntfy_core_push.push_notice(
            "busan_realestate", title, body, tags="house,chart_with_downwards_trend",
            gap_min=0, again_hours=0, dedup_key=event_id,
        )
        return {"sent": bool(res.get("sent") or res.get("feed_only")), "status": res.get("status"),
                "reason": res.get("reason", "")}
    except Exception as exc:
        return {"sent": False, "reason": f"ntfy_err:{str(exc)[:80]}"}


def evaluate_and_store(conn: sqlite3.Connection, trades: list[dict], config: dict, *, source: str = "molit_api", dry_run: bool = False) -> dict:
    drop_thresh = float(config.get("drop_pct_threshold", 5.0))
    min_base = int(config.get("min_baseline_trades", 2))
    ntfy_url = os.environ.get("JIWOO_ALERT_URL") or config.get("ntfy_url") or ""
    now_iso = datetime.now(KST).isoformat(timespec="seconds")

    inserted = 0
    skipped_dup = 0
    alerts = []

    for t in trades:
        watched, is_core_complex = match_watch_target(t, config)
        if not watched:
            continue

        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt, MAX(deal_amount_man) AS max_amt, AVG(deal_amount_man) AS avg_amt
            FROM realestate_trades
            WHERE lawd_cd = ? AND dong = ? AND apt_name = ? AND ABS(area_m2 - ?) <= 3.0
            """,
            (t["lawd_cd"], t["dong"], t["apt_name"], t["area_m2"]),
        ).fetchone()

        cur = conn.execute(
            """
            INSERT OR IGNORE INTO realestate_trades (
              lawd_cd, district_name, dong, apt_name, area_m2, floor,
              deal_ymd, deal_day, deal_amount_man, build_year, deal_type,
              source, trade_hash, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                t["lawd_cd"], t["district_name"], t["dong"], t["apt_name"],
                t["area_m2"], t["floor"], t["deal_ymd"], t["deal_day"],
                t["deal_amount_man"], t["build_year"], t["deal_type"],
                source, t["trade_hash"], now_iso,
            ),
        )
        if cur.rowcount == 0:
            skipped_dup += 1
            continue
        inserted += 1

        cnt = int(row["cnt"] or 0)
        max_amt = int(row["max_amt"] or 0)
        avg_amt = float(row["avg_amt"] or 0.0)
        drop_vs_max = ((max_amt - t["deal_amount_man"]) / max_amt * 100.0) if max_amt > 0 else 0.0
        drop_vs_avg = ((avg_amt - t["deal_amount_man"]) / avg_amt * 100.0) if avg_amt > 0 else 0.0

        meaningful_drop = cnt >= min_base and (drop_vs_max >= drop_thresh or drop_vs_avg >= drop_thresh)
        if meaningful_drop or is_core_complex:
            tag = "하락감지" if meaningful_drop else "신규거래"
            eok = t["deal_amount_man"] / 10000.0
            title = f"[부산부동산 {tag}] {t['dong']} {t['apt_name']}"
            body = (
                f"{t['district_name']} {t['dong']} {t['apt_name']} ({t['area_m2']}㎡, {t['floor']}층)\n"
                f"거래가: {eok:.2f}억 ({t['deal_amount_man']:,}만원) | 계약일: {t['deal_ymd']}.{t['deal_day']:02d}\n"
                f"직전최고 대비: {drop_vs_max:+.1f}% | 평균 대비: {drop_vs_avg:+.1f}% (표본 {cnt}건)"
            )
            ev_id = f"busan_re:{t['trade_hash']}"
            res = send_ntfy_alert(ntfy_url, ev_id, title, body, dry_run=dry_run)
            alerts.append({"apt": t["apt_name"], "tag": tag, "drop_vs_max_pct": round(drop_vs_max, 2), "ntfy": res})

    conn.commit()
    if alerts and not dry_run:
        try:
            from zr_modules.digest_and_alert import digest_and_alert
            _txt = [f"{a.get('tag')} {a.get('apt')} ({a.get('drop_vs_max_pct')}%)" for a in alerts[:6]]
            digest_and_alert("busan_realestate", f"부산 부동산 변동 {len(alerts)}건", _txt, lines=2, push_feed=True)
        except Exception:
            pass
    return {"inserted": inserted, "skipped_dup": skipped_dup, "alerts": alerts}


def check_services(config: dict) -> dict:
    out = {}
    try:
        import ntfy_core_push as _ncp
    except ImportError:
        _sd = str(pathlib.Path(__file__).resolve().parent)
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import ntfy_core_push as _ncp
    for name, url in (
        ("changedetection", config.get("changedetection_url", "http://127.0.0.1:18116")),
        ("ntfy", _ncp.ntfy_health_url()),
    ):
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                out[name] = {"ok": 200 <= resp.status < 300, "status": resp.status}
        except Exception as exc:
            out[name] = {"ok": False, "error": str(exc)[:80]}
    return out


def _verify_db_on():
    """261228 REALESTATE_VERIFY_DB_V1=0 롤백: --verify-db·typed 검사 대신 옛 check-services 출력 그대로."""
    return os.getenv("REALESTATE_VERIFY_DB_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="부산 부동산 실거래가 추적기")
    ap.add_argument("--init-db", action="store_true", help="DB 테이블만 초기화")
    ap.add_argument("--district", default=None, help="특정 법정동 시군구코드 5자리만 조회 (예: 26230)")
    ap.add_argument("--ym", default=datetime.now(KST).strftime("%Y%m"), help="조회 년월 YYYYMM")
    ap.add_argument("--sample-file", default=None, help="로컬 XML/JSON 샘플 파일 적재 검증용")
    ap.add_argument("--dry-run", action="store_true", help="실제 ntfy 발송 없이 실행")
    ap.add_argument("--check-services", action="store_true", help="changedetection·ntfy 상태만 점검")
    ap.add_argument("--verify-db", action="store_true", help="DB 구조 읽기 전용 검사; 초기화 없음")
    args = ap.parse_args(argv)

    if _verify_db_on():
        if sum(bool(x) for x in (args.verify_db, args.check_services, args.init_db, args.sample_file)) > 1:
            print(json.dumps({"ok": False, "status": "UNKNOWN", "reason": "conflicting_modes"}))
            return 2
        if args.verify_db:
            rc = verify_db()
            print(json.dumps({"ok": rc == 0, "status": ("PASS", "FAIL", "UNKNOWN")[rc],
                              "scope": "schema_structure"}))
            return rc
        if args.check_services:
            try:
                rc, details = _classify_service_checks(check_services(load_config()))
            except Exception:
                rc, details = 2, {}
            print(json.dumps({"ok": rc == 0, "status": ("PASS", "FAIL", "UNKNOWN")[rc],
                              "services": details}, ensure_ascii=False))
            return rc
    else:
        # 261228 REALESTATE_VERIFY_DB_V1=0 롤백: 옛 동작 그대로.
        if args.verify_db:
            print(json.dumps({"ok": False, "status": "UNKNOWN", "reason": "verify_db_disabled"}))
            return 2
        if args.check_services:
            print(json.dumps({"ok": True, "services": check_services(load_config())}, ensure_ascii=False))
            return 0

    config = load_config()
    conn = init_db()
    if args.init_db:
        cnt = conn.execute("SELECT COUNT(*) FROM realestate_trades").fetchone()[0]
        print(json.dumps({"ok": True, "db": str(DB_PATH), "realestate_trades_count": cnt}, ensure_ascii=False))
        return 0

    services = check_services(config)
    if args.sample_file:
        raw = pathlib.Path(args.sample_file).read_bytes()
        lawd_cd = args.district or "26230"
        d_name = next((d["name"] for d in config.get("districts", []) if d["lawd_cd"] == lawd_cd), "부산진구")
        trades, err = parse_molit_payload(raw, lawd_cd, d_name, args.ym)
        if err:
            print(json.dumps({"ok": False, "error": err}, ensure_ascii=False))
            return 1
        res = evaluate_and_store(conn, trades, config, source="sample_file", dry_run=args.dry_run)
        print(json.dumps({"ok": True, "mode": "sample_file", "parsed": len(trades), "services": services, **res}, ensure_ascii=False))
        return 0

    service_key = os.environ.get("MOLIT_API_KEY") or os.environ.get("DATA_GO_KR_API_KEY") or ""
    districts = [d for d in config.get("districts", []) if not args.district or d["lawd_cd"] == args.district]
    if not districts:
        print(json.dumps({"ok": False, "error": "no_matching_district"}, ensure_ascii=False))
        return 2

    if not service_key:
        print(json.dumps({
            "ok": True,
            "mode": "standby_no_api_key",
            "reason": "MOLIT_API_KEY_not_set",
            "districts": [d["lawd_cd"] for d in districts],
            "ym": args.ym,
            "services": services,
            "db_ready": True,
        }, ensure_ascii=False))
        return 0

    total_parsed = 0
    total_inserted = 0
    errors = []
    for d in districts:
        trades, err = fetch_molit_trades(config["molit_api_url"], service_key, d["lawd_cd"], d["name"], args.ym)
        if err:
            errors.append({"lawd_cd": d["lawd_cd"], "error": err})
            continue
        total_parsed += len(trades)
        res = evaluate_and_store(conn, trades, config, source="molit_api", dry_run=args.dry_run)
        total_inserted += res["inserted"]

    print(json.dumps({
        "ok": len(errors) == 0,
        "mode": "molit_api",
        "ym": args.ym,
        "parsed": total_parsed,
        "inserted": total_inserted,
        "errors": errors,
        "services": services,
    }, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
