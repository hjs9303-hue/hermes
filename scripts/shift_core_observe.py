#!/usr/bin/env python3
"""shift_core_observe.py — 교번앱 관찰 훅 (읽기 전용 · 기본 OFF).

켜기:  SHIFT_CORE_OBS_V1=1 python3 ~/.hermes/scripts/shift_core_observe.py
      (기본값 0 → {"disabled": true} 만 출력하고 rc=0 으로 끝난다)

하는 일
  - 라이브 교번앱 DB(`~/.hermes/services/runtime/dashboard/shift_dia.db`)를
    SQLite 읽기 전용(`file:...?mode=ro`)으로 열어 구조 불변식만 센다.
  - 함께 보관한 공통 근무 계산 엔진(`codepack_modules/shift_app_261228/shift_core_engine.py`)으로
    윤년(2024-02-29)·연말(2027-12-31) 야간 경계를 다시 계산해 본다.
  - 파일 쓰기 0 · 네트워크 0 · 라이브 요청/라우트 수정 0 · 사람 이름/사번은 읽지 않는다.

종료코드: 0 정상 · 2 이상 발견 · 1 실행 오류
롤백: SHIFT_CORE_OBS_V1=0 (또는 환경변수 제거) — 이 파일을 안 부르면 영향 0.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import sys
from pathlib import Path

ENV_FLAG = "SHIFT_CORE_OBS_V1"
DB_PATH = Path.home() / ".hermes/services/runtime/dashboard/shift_dia.db"
MOD_DIRS = (
    Path.home() / ".hermes/scripts/codepack_modules/shift_app_261228",
    Path.home() / ".hermes/scripts/shift_core",
)
ALLOWED_KINDS = {"day", "night", "rest", "off", "standby", "d1", "d2"}
DIA_KINDS = ("weekday", "saturday", "holiday")


def is_enabled() -> bool:
    return (os.environ.get(ENV_FLAG, "0") or "").strip().lower() in ("1", "true", "on", "yes")


def _find_mod_dir() -> Path | None:
    for d in MOD_DIRS:
        if (d / "shift_core_engine.py").is_file():
            return d
    return None


def observe() -> dict:
    out: dict = {"ok": True, "anomalies": [], "counts": {}, "engine": {}}
    anomalies = out["anomalies"]

    if not DB_PATH.is_file():
        out["ok"] = False
        anomalies.append(f"DB 없음: {DB_PATH.name}")
        return out

    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.execute("PRAGMA query_only = ON")
    try:
        # 1) 120일(사업소별) 마스터 순환 pattern: idx 가 0..N-1 빈칸 없이 이어지는가
        pat: dict = {}
        for office, in con.execute("SELECT DISTINCT office FROM pattern ORDER BY office"):
            idxs = [r[0] for r in con.execute(
                "SELECT idx FROM pattern WHERE office=? ORDER BY idx", (office,))]
            contig = idxs == list(range(len(idxs)))
            hist = {t: c for t, c in con.execute(
                "SELECT t, COUNT(*) FROM pattern WHERE office=? GROUP BY t", (office,))}
            bad_kind = sorted(set(hist) - ALLOWED_KINDS)
            pat[office] = {"len": len(idxs), "contiguous": contig,
                           "first": idxs[0] if idxs else None,
                           "last": idxs[-1] if idxs else None,
                           "kinds": hist, "bad_kind": bad_kind}
            if not contig:
                anomalies.append(f"pattern {office}: idx 빈칸")
            if bad_kind:
                anomalies.append(f"pattern {office}: 알 수 없는 종류 {bad_kind}")
        out["counts"]["pattern"] = pat

        # 2) pattern 의 주간/야간 번호가 dia 시간표(평일/토/공휴일)에 있는가
        cover = {}
        for office in pat:
            miss_weekday = []
            miss_weekend = 0
            total = 0
            for _, t, n in con.execute(
                    "SELECT office, t, n FROM pattern WHERE office=? AND t IN ('day','night')",
                    (office,)):
                total += 1
                for kind in DIA_KINDS:
                    if not con.execute(
                            "SELECT 1 FROM dia WHERE office=? AND kind=? AND n=?",
                            (office, kind, n)).fetchone():
                        if kind == "weekday":
                            miss_weekday.append(f"{t}:{n}")
                        else:
                            miss_weekend += 1
            cover[office] = {"pattern_duty_rows": total,
                             "missing_weekday": len(miss_weekday),
                             "missing_weekday_sample": miss_weekday[:8],
                             "missing_weekend_rows": miss_weekend}
            if miss_weekday:
                anomalies.append(f"dia {office}: 평일 시간표 누락 {len(miss_weekday)}건")
        out["counts"]["dia_cover"] = cover

        # 3) dia 시간표 JSON 파싱 + 총계
        n_dia = 0
        bad_dia = 0
        for (js,) in con.execute("SELECT json FROM dia"):
            n_dia += 1
            try:
                j = json.loads(js)
                if not isinstance(j, dict) or "summary" not in j:
                    bad_dia += 1
            except Exception:
                bad_dia += 1
        out["counts"]["dia_rows"] = n_dia
        out["counts"]["dia_bad_json"] = bad_dia
        if bad_dia:
            anomalies.append(f"dia JSON 이상 {bad_dia}건")

        # 4) 2027 확정 계획 365일 빈칸 없음
        dates = [r[0] for r in con.execute("SELECT date FROM plan2027 ORDER BY date")]
        d0, d1 = dt.date(2027, 1, 1), dt.date(2027, 12, 31)
        days = []
        cur = d0
        while cur <= d1:
            days.append(cur.isoformat())
            cur += dt.timedelta(days=1)
        gaps = sorted(set(days) - set(dates))[:5]
        out["counts"]["plan2027"] = {"rows": len(dates), "expected": len(days),
                                     "first": dates[0] if dates else None,
                                     "last": dates[-1] if dates else None,
                                     "gaps": gaps}
        if len(dates) != len(days) or gaps:
            anomalies.append("plan2027: 365일 빈칸/누락")

        # 5) 개인 변경(user_ov)·동료 변경(mate_ov)·날짜별 overrides — 개수만 센다
        n_ov = con.execute("SELECT COUNT(*) FROM overrides").fetchone()[0]
        n_uov = con.execute("SELECT COUNT(*) FROM user_ov").fetchone()[0]
        n_mov = con.execute("SELECT COUNT(*) FROM mate_ov").fetchone()[0]
        bad_ov = 0
        for (d,) in con.execute("SELECT date FROM overrides"):
            try:
                dt.date.fromisoformat(str(d)[:10])
            except Exception:
                bad_ov += 1
        out["counts"]["overrides_rows"] = n_ov
        out["counts"]["overrides_bad_date"] = bad_ov
        out["counts"]["user_ov_rows"] = n_uov
        out["counts"]["mate_ov_rows"] = n_mov
        if bad_ov:
            anomalies.append(f"overrides 날짜 형식 이상 {bad_ov}건")
    finally:
        con.close()

    # 6) 공통 근무 계산 엔진(코드팩)으로 윤년·연말 야간 경계 재계산
    md = _find_mod_dir()
    if md is None:
        out["engine"] = {"loaded": False}
        anomalies.append("shift_core_engine.py 를 찾지 못함")
    else:
        if str(md) not in sys.path:
            sys.path.insert(0, str(md))
        try:
            import shift_core_engine as eng  # noqa: E402
            _s, e1, g1, net1, ov1 = eng.compute_shift_window(
                dt.date(2024, 2, 29), "17:42", "08:15", overnight=True, break_min=60)
            _s, e2, g2, net2, ov2 = eng.compute_shift_window(
                dt.date(2027, 12, 31), "22:00", "06:30", overnight=True)
            ok_leap = (e1 == dt.datetime(2024, 3, 1, 8, 15) and g1 == 873 and net1 == 813 and ov1)
            ok_year = (e2 == dt.datetime(2028, 1, 1, 6, 30) and g2 == 510 and ov2)
            out["engine"] = {
                "loaded": True,
                "module_dir": str(md),
                "patterns": len(eng.BASE_PATTERNS),
                "leap_2024_02_29_end": e1.isoformat(sep=" "),
                "leap_ok": bool(ok_leap),
                "yearend_2027_12_31_end": e2.isoformat(sep=" "),
                "yearend_ok": bool(ok_year),
            }
            if not ok_leap:
                anomalies.append("엔진 윤년 경계 불일치")
            if not ok_year:
                anomalies.append("엔진 연말 경계 불일치")
        except Exception as e:  # pragma: no cover - 관찰 실패는 이상으로
            out["engine"] = {"loaded": False, "error": type(e).__name__}
            anomalies.append("엔진 실행 오류 " + type(e).__name__)

    out["ok"] = not anomalies
    return out


def main() -> int:
    if not is_enabled():
        print(json.dumps({"disabled": True, "env": ENV_FLAG + "=0"}, ensure_ascii=False))
        return 0
    try:
        res = observe()
    except Exception as e:
        print(json.dumps({"ok": False, "error": type(e).__name__}, ensure_ascii=False))
        return 1
    print(json.dumps(res, ensure_ascii=False, sort_keys=True))
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
