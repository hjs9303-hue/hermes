#!/usr/bin/env python3
"""load_watch.py — N100 부하가 높을 때 원인을 자동으로 기록한다 (티켓 261213-169, keyring_3)

1분 부하(loadavg[0])가 임계(기본 15)를 넘으면 그 순간 CPU를 많이 쓰는 프로세스 5개를
로그에 남긴다. 같은 폭주가 이어질 때 줄이 쌓이지 않도록 쿨다운(기본 5분)을 둔다.

또 '뉴스 가져오는 일'이 원인인지 보기 위해, 상위 프로세스에 뉴스 관련 이름이
있으면 news_related=true 로 같이 적는다.

쓰는 법:
  python3 load_watch.py                  # 한 번 검사 (타이머가 부름)
  python3 load_watch.py --threshold 15
  python3 load_watch.py --force          # 부하와 무관하게 지금 상태를 기록(시험용)
  python3 load_watch.py --report         # 지금까지 기록 요약
"""
import argparse
import json
import os
import subprocess
import time

LOG = os.path.expanduser("~/.hermes/logs/load_spikes.log")
STATE = os.path.expanduser("~/.hermes/state/load_watch.json")
NEWS_HINTS = ("news", "yt-dlp", "ytdlp", "youtube", "collector", "rss", "feedparser",
              "google_news", "telegram", "bridge-raw-news", "dailybrief")


def top_procs(n=5):
    """CPU 사용률 상위 프로세스. ps 의 %CPU 는 프로세스 생애 평균이라
    짧게 튀는 범인을 놓칠 수 있어, /proc 의 utime+stime 을 1초 간격으로 두 번 재 차이로도 본다."""
    def snap():
        d = {}
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/stat", "r") as f:
                    parts = f.read().split()
                utime, stime = int(parts[13]), int(parts[14])
                name = parts[1].strip("()")
                d[pid] = (utime + stime, name)
            except (OSError, IndexError, ValueError):
                continue
        return d

    a = snap()
    time.sleep(1.0)
    b = snap()
    hz = os.sysconf("SC_CLK_TCK") or 100
    rows = []
    for pid, (t2, name) in b.items():
        if pid in a:
            delta = t2 - a[pid][0]
            if delta > 0:
                rows.append({"pid": int(pid), "name": name, "cpu_pct": round(delta / hz * 100.0, 1)})
    rows.sort(key=lambda r: r["cpu_pct"], reverse=True)
    if not rows:   # 델타가 전부 0이면 ps 평균으로 대신한다
        out = subprocess.run(["ps", "-eo", "pid=,pcpu=,comm=", "--sort=-pcpu"],
                             capture_output=True, text=True, timeout=15).stdout
        for line in out.splitlines()[:n]:
            p = line.split(None, 2)
            if len(p) == 3:
                rows.append({"pid": int(p[0]), "name": p[2][:40], "cpu_pct": float(p[1])})
    return rows[:n]


def read_load():
    import load_gate
    l1, l5, l15 = load_gate.raw_loads()
    g = load_gate.check(persist=False)
    return l1, float(g.get("load1") or l5), l15, g.get("d_state")


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def save_state(s):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(s, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)



def triage_summary():
    """261231-361 fix20 zone1: spike 때 메모리·스왑 상위와 좀비/고아 분류를 함께 남긴다.
    읽기 전용, 실패하면 빈 값(fail-open). 롤백 LOAD_SWAP_TRIAGE_V1=0."""
    if os.environ.get("LOAD_SWAP_TRIAGE_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return {}
    try:
        import importlib.util
        from pathlib import Path
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules", "load_swap_triage.py")
        spec = importlib.util.spec_from_file_location("load_swap_triage", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rep = mod.build_report(Path(os.path.expanduser("~/.hermes")))
        slim = lambda rows, k: [{"name": r["name"], "pid": r["pid"], k: r[k],
                                 "cat": r["triage"]["category"]} for r in rows[:5]]
        return {
            "swap_used_pct": rep["system"]["swap_used_pct"],
            "top_rss": slim(rep["item1_top10_rss"], "rss_mb"),
            "top_swap": slim(rep["item1_top10_swap"], "swap_mb"),
            "zombie_orphan": [{"name": r["name"], "pid": r["pid"],
                               "cat": r["triage"]["category"]}
                              for r in rep["item2_browsers_and_orphans"][:10]],
            "heavy_no_nice": len(rep["item3_heavy_batch_missing_nice_ionice"]),
        }
    except Exception as e:
        return {"error": type(e).__name__}

def check(threshold=15.0, cooldown=300, force=False):
    l1, l5, l15, runq = read_load()
    st = load_state()
    now = time.time()
    hot = l5 >= threshold or force  # 261227 load5 정본
    if not hot:
        st["last_checked"] = now
        st["last_load1"] = l1
        save_state(st)
        return 0
    last = st.get("last_spike", 0)
    if not force and (now - last) < cooldown:
        st["last_checked"] = now
        save_state(st)
        return 0
    procs = top_procs(5)
    news = [p for p in procs if any(h in p["name"].lower() for h in NEWS_HINTS)]
    rec = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "load1": l1, "load5": l5, "load15": l15, "runq": runq,
        "threshold": threshold,
        "top": procs,
        "news_related": bool(news),
        "news_procs": news,
        "triage": triage_summary(),
        "mem": {},
    }
    try:
        with open("/proc/meminfo") as f:
            mi = {}
            for line in f:
                k, _, v = line.partition(":")
                mi[k] = int(v.split()[0])
        rec["mem"] = {
            "total_mb": mi.get("MemTotal", 0) // 1024,
            "avail_mb": mi.get("MemAvailable", 0) // 1024,
            "swap_used_mb": (mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)) // 1024,
        }
    except Exception:
        pass
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    st["last_spike"] = now
    st["spikes"] = st.get("spikes", 0) + 1
    st["last_checked"] = now
    st["last_load1"] = l1
    save_state(st)
    return 0


def report(limit=20):
    if not os.path.exists(LOG):
        print("기록 없음 — 아직 임계를 넘은 적이 없다")
        return 0
    rows = [json.loads(l) for l in open(LOG, encoding="utf-8") if l.strip()]
    print(f"부하 폭주 기록 {len(rows)}건 (최근 {min(limit,len(rows))}건)")
    for r in rows[-limit:]:
        names = ", ".join(f"{p['name']}({p['cpu_pct']}%)" for p in r["top"][:5])
        print(f"  {r['ts']} load={r['load1']}/{r['load5']}/{r['load15']} 뉴스관련={r['news_related']} → {names}")
    news = sum(1 for r in rows if r.get("news_related"))
    print(f"\n뉴스 관련 프로세스가 상위에 있던 폭주: {news}/{len(rows)}건")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=15.0)
    ap.add_argument("--cooldown", type=int, default=300)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report:
        raise SystemExit(report())
    raise SystemExit(check(a.threshold, a.cooldown, a.force))
