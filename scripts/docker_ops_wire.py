#!/usr/bin/env python3
"""261223-WIRE-B1-DOCKER-OPS: 기보유 Docker 부품 3종 상태 수집 → 대시보드 static/data/docker_ops_wire.json

- changedetection (18116): 감시 목록 수·제목·마지막 확인. API 키가 꺼져 있어 컨테이너 안 datastore 를 읽는다.
- beszel (18102): 허브 health + 등록 시스템 수(sqlite). 시스템 0이면 '허브만 가동'으로 표시.
- crowdsec (18130): cscli decisions/alerts 개수 → 보안 요약 1줄.
"""
import json, os, subprocess, time

H = os.path.expanduser("~/.hermes")
OUT = os.path.join(H, "state/docker_ops_wire.json")
DASH = os.path.join(H, "services/runtime/dashboard/static/data/docker_ops_wire.json")


def sh(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or ""), (r.stderr or "")
    except Exception as e:
        return -1, "", str(e)


def changedetection():
    out = {"container": "changedetection", "port": 18116}
    rc, so, _ = sh("docker inspect -f '{{.State.Status}}' changedetection")
    out["status"] = so.strip() or "unknown"
    code = os.system("curl -s -m 5 -o /dev/null http://127.0.0.1:18116/")
    out["http"] = 200 if code == 0 else 0
    rc, so, _ = sh(
        "docker exec changedetection python3 -c \""
        "import json,glob;"
        "w=[json.load(open(f)) for f in sorted(glob.glob('/datastore/*/watch.json'))];"
        "print(json.dumps([{'title':x.get('title'),'url':x.get('url'),'last_checked':x.get('last_checked')} for x in w], ensure_ascii=False))\"",
        timeout=30)
    try:
        watches = json.loads(so.strip() or "[]")
    except Exception:
        watches = []
    out["watch_count"] = len(watches)
    out["watches"] = [{"title": w.get("title") or "(제목 없음)", "url": w.get("url")} for w in watches][:30]
    out["bctc_watch"] = any("humetro" in (w.get("url") or "") or "부산교통" in (w.get("title") or "") for w in watches)
    out["api_key_enabled"] = False  # 08:14 실측: /api/v1/watch → "Invalid access - API key invalid."
    return out


def beszel():
    out = {"container": "beszel", "port": 18102}
    rc, so, _ = sh("docker inspect -f '{{.State.Status}}' beszel")
    out["status"] = so.strip() or "unknown"
    code = os.system("curl -s -m 5 -o /dev/null http://127.0.0.1:18102/api/health")
    out["http"] = 200 if code == 0 else 0
    db = os.path.join(H, "services/beszel/beszel_data/data.db")
    systems = None
    try:
        import sqlite3
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
        systems = c.execute("select count(*) from systems").fetchone()[0]
        c.close()
    except Exception:
        systems = None
    out["systems"] = systems
    out["hub_only"] = (systems == 0)
    return out


def crowdsec():
    out = {"container": "crowdsec", "port": 18130}
    rc, so, _ = sh("docker inspect -f '{{.State.Status}}' crowdsec")
    out["status"] = so.strip() or "unknown"
    code = os.system("curl -s -m 5 -o /dev/null http://127.0.0.1:18130/health")
    out["http"] = 200 if code == 0 else 0
    rc, so, _ = sh("docker exec crowdsec cscli decisions list -o json", timeout=25)
    try:
        decisions = json.loads(so or "[]")
    except Exception:
        decisions = []
    rc2, so2, _ = sh("docker exec crowdsec cscli alerts list -o json", timeout=25)
    try:
        alerts = json.loads(so2 or "[]")
    except Exception:
        alerts = []
    out["decisions"] = len(decisions)
    out["alerts"] = len(alerts)
    out["top_scenario"] = (alerts[0].get("scenario") if alerts else None)
    return out


def main():
    cd, bz, cs = changedetection(), beszel(), crowdsec()
    sec_line = ("보안: 차단 %d건 · 경보 %d건 (crowdsec %s)" %
                (cs.get("decisions", 0), cs.get("alerts", 0), cs.get("status")))
    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "keyring_4 261223-WIRE-B1-DOCKER-OPS",
        "changedetection": cd,
        "beszel": bz,
        "crowdsec": cs,
        "security_line": sec_line,
        "counts": {"ok": sum(1 for x in (cd, bz, cs) if x.get("status") == "running" and x.get("http") == 200), "total": 3},
    }
    raw = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    for p in (OUT, DASH):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(tmp, p)
    print("wrote", OUT, "ok=%d/3" % out["counts"]["ok"], "|", sec_line)


if __name__ == "__main__":
    main()
