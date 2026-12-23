import os, json, subprocess, time, urllib.request

H = os.path.expanduser("~/.hermes")
OUT = os.path.join(H, "state/infra_wire_manifest.json")
DASH = os.path.join(H, "services/runtime/dashboard/static/data/infra_wire_manifest.json")

TARGETS = [
    ("actual-budget", "actual-budget", "127.0.0.1", 18112, "http://127.0.0.1:18112/"),
    ("syncthing", "syncthing", "127.0.0.1", 8384, "http://127.0.0.1:8384/"),
    ("uptime-kuma", "uptime-kuma", "0.0.0.0", 3001, "http://127.0.0.1:3001/"),
    ("grafana", "hermes-grafana", "0.0.0.0", 3000, "http://127.0.0.1:3000/api/health"),
    ("pushgateway", "hermes-pushgateway", "0.0.0.0", 9091, "http://127.0.0.1:9091/metrics"),
    ("bgutil-provider", "bgutil-provider", "127.0.0.1", 4416, "http://127.0.0.1:4416/ping"),
]

def http(url, t=4):
    try:
        with urllib.request.urlopen(url, timeout=t) as r:
            return r.status
    except Exception as e:
        code = getattr(e, "code", None)
        return code if code else 0

def docker_state(name):
    try:
        r = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}", name],
                           capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            st, hl = r.stdout.strip().split("|", 1)
            return {"status": st, "health": hl or None}
    except Exception:
        pass
    return {"status": "unknown", "health": None}

def main():
    svcs = []
    for key, cname, bind, port, url in TARGETS:
        d = docker_state(cname)
        svcs.append({
            "name": key, "container": cname, "bind": bind, "port": port,
            "url": url, "http": http(url), "container_status": d["status"],
            "health": d["health"], "ok": (http(url) > 0 and d["status"] == "running"),
        })
    # GPU / VAAPI 실측
    gpu = {"device": "/dev/dri/renderD128", "exists": os.path.exists("/dev/dri/renderD128")}
    gpu["user_readable"] = os.access("/dev/dri/renderD128", os.R_OK)
    gpu["user_groups"] = subprocess.run(["id", "-nG"], capture_output=True, text=True).stdout.strip().split()
    gpu["va_drivers"] = sorted(f for f in os.listdir("/usr/lib/x86_64-linux-gnu/dri") if f.endswith("_drv_video.so"))
    gpu["intel_va_driver_present"] = any(f.startswith(("iHD", "i965")) for f in gpu["va_drivers"])
    gpu["vaapi_usable"] = False  # 19:50 실측: VAAPI 초기화 실패(드라이버 없음), 사용자 render 그룹 아님
    gpu["note"] = "renderD128 존재하나 fred9303 비권한(render/video 그룹 아님) + Intel VA 드라이버(iHD_drv_video.so) 미설치 → VAAPI 불가. sudo 로도 실패."
    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "keyring_4 261223-WIRE-FINAL-INFRA",
        "services": svcs,
        "gpu_vaapi": gpu,
        "yt_dlp_bgutil": {"config": os.path.expanduser("~/.config/yt-dlp/config"), "base_url": "http://127.0.0.1:4416"},
        "counts": {"services": len(svcs), "ok": sum(1 for s in svcs if s["ok"])},
    }
    raw = json.dumps(out, ensure_ascii=False, indent=1)
    for p in (OUT, DASH):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(raw + "\n")
        os.replace(tmp, p)
    print("wrote", OUT, len(raw), "ok=%d/%d" % (out["counts"]["ok"], len(svcs)))

main()
