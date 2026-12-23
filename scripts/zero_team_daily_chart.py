#!/usr/bin/env python3
"""0토큰 팀 일간 처리량·반납률 차트 데이터. 완료 티켓 앞머리와 폴더 숫자를 집계한다."""
import argparse, json, os, re, sys, tempfile, time
from collections import Counter, defaultdict
from datetime import date, timedelta

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
OUT = os.path.expanduser("~/.hermes/services/runtime/dashboard/team_daily_chart.json")

def front(path):
    try:
        head = open(path, encoding="utf-8", errors="ignore").read(3000)
    except OSError:
        return {}
    meta = {}
    for key in ("claimed_by", "owner", "release_count", "return_count"):
        m = re.search(rf"^{key}:\s*[\"']?([^\"'\n]+)", head, re.M)
        if m:
            meta[key] = m.group(1).strip()
    return meta

def count_md(path):
    n = 0
    for root, _dirs, files in os.walk(path):
        n += sum(1 for f in files if f.endswith(".md"))
    return n

def summarize(queue, days=14):
    today = date.today(); since = today - timedelta(days=days - 1)
    daily = defaultdict(Counter); agent_total = Counter()
    releases = Counter(); done_total = 0
    done_dir = os.path.join(queue, "완료")
    for root, _dirs, files in os.walk(done_dir):
        for name in files:
            if not name.endswith(".md"):
                continue
            p = os.path.join(root, name)
            try:
                d = date.fromtimestamp(os.path.getmtime(p))
            except OSError:
                continue
            meta = front(p)
            agent = meta.get("claimed_by") or meta.get("owner") or "unknown"
            if agent in ("any", ""):
                agent = "unknown"
            try:
                rel = int(float(meta.get("release_count") or meta.get("return_count") or 0))
            except ValueError:
                rel = 0
            done_total += 1; agent_total[agent] += 1; releases[agent] += rel
            if since <= d <= today:
                daily[d.isoformat()][agent] += 1
                daily[d.isoformat()]["_total"] += 1
                daily[d.isoformat()]["_releases"] += rel
    series = []
    for i in range(days):
        d = (since + timedelta(days=i)).isoformat()
        row = {"date": d, "total": daily[d]["_total"], "releases": daily[d]["_releases"],
               "by_agent": {k: v for k, v in sorted(daily[d].items()) if not k.startswith("_")}}
        row["release_rate"] = round(row["releases"] / row["total"], 3) if row["total"] else None
        series.append(row)
    agents = [{"agent": a, "done": agent_total[a], "releases": releases[a],
               "release_rate": round(releases[a] / agent_total[a], 3) if agent_total[a] else None}
              for a in sorted(agent_total, key=lambda a: -agent_total[a])]
    return {"generated_for": today.isoformat(), "window_days": days,
            "done_total": done_total, "daily": series, "agents": agents[:30],
            "queue_now": {s: count_md(os.path.join(queue, s))
                          for s in ("대기", "보류", "제안함", "진행중", "완료")},
            "note": "완료일=파일 수정일, 오류율 대용=반납 횟수/완료 건수"}

def self_test():
    with tempfile.TemporaryDirectory() as td:
        for s in ("대기", "보류", "제안함", "진행중", "완료"):
            os.makedirs(os.path.join(td, s))
        open(os.path.join(td, "완료", "a.md"), "w").write(
            '---\nclaimed_by: "keyring_2"\nrelease_count: 1\n---\n# a\n')
        open(os.path.join(td, "대기", "b.md"), "w").write("# b\n")
        s = summarize(td)
        assert s["done_total"] == 1 and s["queue_now"]["대기"] == 1, s
        assert s["daily"][-1]["by_agent"] == {"keyring_2": 1}, s
        assert s["agents"][0]["release_rate"] == 1.0, s
    print("self-test ok")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", default=QUEUE)
    ap.add_argument("--output", default=OUT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test(); return 0
    # 261220-1309: 기간 0·없는 큐를 빈 차트로 덮고 성공/충돌로 끝내지 않는다
    if a.days < 1:
        ap.error("--days는 1 이상이어야 합니다")
    if not os.path.isdir(os.path.join(a.queue, "완료")):
        print("팀일간차트 실패: 큐 완료 폴더가 없어요:", a.queue, file=sys.stderr)
        return 1
    s = summarize(a.queue, a.days)
    tmp = a.output + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(tmp, a.output)
    print(json.dumps({"done_total": s["done_total"], "today": s["daily"][-1],
                      "queue_now": s["queue_now"]}, ensure_ascii=False))
    print("output:", a.output)
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_team_daily_chart', 1, True)
    sys.exit(main())
