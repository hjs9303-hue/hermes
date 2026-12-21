#!/usr/bin/env python3
"""Zero-token nightly 3-line scorecard: backlog file counts, N100 load, token cache savings (261217-9918)."""
import datetime, json, os

QROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
STATE = os.path.expanduser("~/.hermes/state/nightly_3line_score.json")
USAGE = os.path.expanduser("~/.hermes/logs/llm-usage.jsonl")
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


def main():
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    today_s = now.strftime("%Y-%m-%d")
    yest_s = (now - datetime.timedelta(days=1)).strftime("%Y-%m-%d")

    counts = {k: count_dir(os.path.join(QROOT, k)) for k in ("대기", "진행중", "보류", "완료")}
    load1, load5, load15 = os.getloadavg()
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
    report = f"# 3줄 0원 성적표 ({now.strftime('%Y-%m-%d %H:%M KST')})\n\n" + "\n".join(lines) + "\n"
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp_s = STATE + ".tmp"
    with open(tmp_s, "w", encoding="utf-8") as f:
        json.dump({"ts": now.isoformat(timespec="seconds"), "counts": counts, "load": [round(load1, 2), round(load5, 2), round(load15, 2)], "today_cache_rate": t_rate, "yest_cache_rate": y_rate}, f, ensure_ascii=False, indent=2)
    os.replace(tmp_s, STATE)
    tmp_m = OUT_MD + ".tmp"
    with open(tmp_m, "w", encoding="utf-8") as f:
        f.write(report)
    os.replace(tmp_m, OUT_MD)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
