#!/usr/bin/env python3
"""Zero-token nightly 3-line scorecard: backlog file counts, N100 load, token cache savings (261217-9918)."""
import datetime, json, os

QROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
STATE = os.path.expanduser("~/.hermes/state/nightly_3line_score.json")
USAGE = os.path.expanduser("~/.hermes/logs/llm-usage.jsonl")
PREWORK_METRICS = os.path.expanduser("~/.hermes/state/free_prework_metrics.jsonl")
OUT_MD = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/성적표_3줄_최신.md"


def count_dir(p):
    if not os.path.isdir(p):
        return 0
    return sum(1 for _, _, fs in os.walk(p) for f in fs if f.endswith(".md"))


def token_stats(today_s, yest_s):
    t_in = t_cached = y_in = y_cached = 0
    if os.path.exists(USAGE):
        with open(USAGE, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if today_s not in line and yest_s not in line:
                    continue
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                ts = str(d.get("ts") or "")
                iv = int(d.get("in") or 0)
                cv = int(d.get("cached") or 0)
                if ts.startswith(today_s):
                    t_in += iv; t_cached += cv
                elif ts.startswith(yest_s):
                    y_in += iv; y_cached += cv
    t_rate = round(t_cached * 100.0 / t_in, 1) if t_in else 0.0
    y_rate = round(y_cached * 100.0 / y_in, 1) if y_in else 0.0
    return t_in, t_cached, t_rate, y_in, y_cached, y_rate


def _collect_24h_scorecard_metrics(now_dt):
    """0토큰: 최근 24시간 로그/디스크에서 성적표 지표를 집계한다."""
    cutoff_ts = now_dt.timestamp() - 86400
    tokens_24h = empty_24h = free_ok = free_fail = 0
    if os.path.exists(USAGE):
        with open(USAGE, encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    ts_s = str(d.get("ts") or "")
                    if not ts_s:
                        continue
                    dt = datetime.datetime.fromisoformat(ts_s)
                    if dt.timestamp() < cutoff_ts:
                        continue
                except Exception:
                    continue
                iv = int(d.get("in") or 0)
                ov = int(d.get("out") or 0)
                prov = str(d.get("provider") or "").lower()
                agent = str(d.get("agent") or "").strip()
                tokens_24h += (iv + ov)
                # EMPTY_AGENT_GUARD: 빈 응답·EMPTY_AGENT 발생 건수를 24h 지표로 집계
                if ov <= 0 or agent.upper() == "EMPTY_AGENT":
                    empty_24h += 1
                if prov in ("nvidia", "openrouter", "free"):
                    if ov > 0:
                        free_ok += 1
                    else:
                        free_fail += 1
    if os.path.exists(PREWORK_METRICS):
        with open(PREWORK_METRICS, encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    dt = datetime.datetime.fromisoformat(str(d.get("at") or ""))
                    if dt.timestamp() < cutoff_ts:
                        continue
                    for tm in d.get("teams", []):
                        ok_n = int(tm.get("ok") or 0)
                        att_n = int(tm.get("attempted") or 0)
                        free_ok += ok_n
                        free_fail += max(0, att_n - ok_n)
                except Exception:
                    continue
    done_24h = 0
    done_dir = os.path.join(QROOT, "완료")
    if os.path.isdir(done_dir):
        for root, _, fs in os.walk(done_dir):
            for fn in fs:
                if not fn.endswith(".md"):
                    continue
                try:
                    if os.path.getmtime(os.path.join(root, fn)) >= cutoff_ts:
                        done_24h += 1
                except OSError:
                    pass
    zero_done_24h = max(0, done_24h - empty_24h) if done_24h else 0
    return {
        "done_24h": done_24h,
        "zero_done_24h": zero_done_24h,
        "free_ok_24h": free_ok,
        "free_fail_24h": free_fail,
        "tokens_24h": tokens_24h,
        "empty_24h": empty_24h,
    }


def calc_token_scorecard(metrics: dict) -> dict:
    # TOKEN_SCORECARD_V1=0 즉시 롤백
    if os.getenv("TOKEN_SCORECARD_V1", "1") == "0":
        return {"enabled": False}
    done_24h = max(1, int(metrics.get("done_24h", 0)))
    zero_done = int(metrics.get("zero_done_24h", 0))
    free_ok = int(metrics.get("free_ok_24h", 0))
    free_fail = int(metrics.get("free_fail_24h", 0))
    tok_24h = int(metrics.get("tokens_24h", 0))
    empty_24h = int(metrics.get("empty_24h", 0))
    zero_pct = round(zero_done / done_24h * 100, 1)
    free_pct = round(free_ok / max(1, free_ok + free_fail) * 100, 1)
    waste_pct = round(empty_24h / max(1, done_24h + empty_24h) * 100, 1)
    est_base = done_24h * 3000
    save_pct = round((est_base - tok_24h) / max(1, est_base) * 100, 1)  # 270102 오푸스 감사: 적자 숨김(max 0.0) 제거
    return {
        "enabled": True,
        "line1": f"0토큰 미측정 · 무료LLM 성공 {free_pct}% · 추정절감 {save_pct}%",
        "line2": f"헛호출 낭비 {waste_pct}% ({empty_24h}건) · 실사용 {tok_24h:,} tok / {done_24h}건",
    }


def main():
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    today_s = now.strftime("%Y-%m-%d")
    yest_s = (now - datetime.timedelta(days=1)).strftime("%Y-%m-%d")

    counts = {k: count_dir(os.path.join(QROOT, k)) for k in ("대기", "진행중", "보류", "완료")}
    import load_gate as _lg_n3
    load1, _l5raw, load15 = _lg_n3.raw_loads()
    load5 = float(_lg_n3.check(persist=False).get("load1") or _l5raw)
    t_in, t_c, t_rate, y_in, y_c, y_rate = token_stats(today_s, yest_s)

    prev = {}
    if os.path.exists(STATE):
        try:
            prev = json.load(open(STATE, encoding="utf-8"))
        except Exception:
            prev = {}
    p_wait = prev.get("counts", {}).get("대기")
    wait_diff = f" (어제 대비 {counts['대기']-p_wait:+d})" if isinstance(p_wait, int) else ""

    lines = [
        f"1) 파일수: 대기 {counts['대기']}{wait_diff} · 진행중 {counts['진행중']} · 보류 {counts['보류']} · 완료 {counts['완료']}",
        f"2) N100 부하: 1분 {load1:.2f} / 5분 {load5:.2f} / 15분 {load15:.2f}",
        f"3) 토큰 절감률(캐시): 오늘 {t_rate}% ({t_c:,}/{t_in:,}) vs 어제 {y_rate}% ({y_c:,}/{y_in:,})",
    ]
    sc = calc_token_scorecard(_collect_24h_scorecard_metrics(now))
    if sc.get("enabled"):
        lines.append(f"4) 성적표1: {sc['line1']}")
        lines.append(f"5) 성적표2: {sc['line2']}")
    report = f"# 3줄 0원 성적표 ({now.strftime('%Y-%m-%d %H:%M KST')})\n\n" + "\n".join(lines) + "\n"
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp_s = STATE + ".tmp"
    with open(tmp_s, "w", encoding="utf-8") as f:
        json.dump({"ts": now.isoformat(timespec="seconds"), "counts": counts, "load": [round(load1, 2), round(load5, 2), round(load15, 2)], "today_cache_rate": t_rate, "yest_cache_rate": y_rate, "token_scorecard": sc}, f, ensure_ascii=False, indent=2)
    os.replace(tmp_s, STATE)
    tmp_m = OUT_MD + ".tmp"
    with open(tmp_m, "w", encoding="utf-8") as f:
        f.write(report)
    os.replace(tmp_m, OUT_MD)
    print("\n".join(lines))


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
