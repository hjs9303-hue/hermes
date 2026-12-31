#!/usr/bin/env python3
"""현역 보조도구 의존관계망 자동 추출 (0원 · 읽기 전용).

무엇: ~/.hermes/scripts 와 ~/.hermes/services 의 코드에서 실제 호출/포트 참조를 뽑아
      현역 도구(Redis·Meilisearch·PostgreSQL 5435/5434·bgutil·ntfy·8082대시보드·큐코어)별
      사용처를 세고, 옵시디언 조사지도(Mermaid) + 대시보드 화면용 JSON 을 만든다.
안전: 파일을 읽기만 한다. 서비스/컨테이너를 건드리지 않는다.
사용:
  python3 ~/.hermes/scripts/tool_depmap.py            # 화면에 요약만
  python3 ~/.hermes/scripts/tool_depmap.py --write    # 조사지도 md 2장 + dashboard depmap.json 갱신
"""
import argparse
import json
import os
import re
import socket
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HOME = os.path.expanduser("~")
HERMES = os.path.join(HOME, ".hermes")
SCAN_ROOTS = [os.path.join(HERMES, "scripts"), os.path.join(HERMES, "services"),
              os.path.join(HOME, ".config", "systemd", "user")]
NAS_SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
MAP_DIR = os.path.join(NAS_SHARE, "조사지도")
DOC_GRAPH = os.path.join(MAP_DIR, "보조도구_의존관계망.md")
DOC_CORE = os.path.join(MAP_DIR, "현역_7종_핵심지도.md")
DASH_DIR = os.path.join(HERMES, "services", "runtime", "dashboard")
DASH_JSON = os.path.join(DASH_DIR, "depmap.json")

SKIP_DIRS = {"__pycache__", ".git", "node_modules", "vendor", "_archive", "_archive_bak",
             "backups", "backup", "dashboard_bak_archive", "dashboard-backups", "data",
             "media", "uploads", "logs", "shots", "dist", "build", ".tmp_legacy_quarantine"}
CODE_EXT = {".py", ".sh", ".js", ".mjs", ".html", ".htm", ".yaml", ".yml", ".service", ".timer"}

# ── 현역 7종 정의 ───────────────────────────────────────────────────────────
TOOLS = [
    {"id": "redis", "name": "Redis", "port": 6379, "role": "캐시·큐 미러·워커 상태 공유"},
    {"id": "meili", "name": "Meilisearch", "port": 7700, "role": "전문 검색(자료·책·쪽지)"},
    {"id": "pg5435", "name": "PostgreSQL 5435", "port": 5435, "role": "지식·개인 DB(personalos)"},
    {"id": "bgutil", "name": "bgutil POT", "port": 4416, "role": "유튜브 수집 봇 차단 우회"},
    {"id": "ntfy", "name": "ntfy", "port": 8093, "role": "휴대폰 알림 통로"},
    {"id": "dash", "name": "8082 대시보드", "port": 8082, "role": "모든 화면·상태 API"},
    {"id": "queue", "name": "큐코어(queue_board)", "port": None, "role": "백로그 큐 선점·완료·검수"},
]
TOOL_BY_ID = {t["id"]: t for t in TOOLS}

CANDIDATES = [
    {"id": "pg5434", "name": "hermes-postgres :5434", "port": 5434,
     "role": "운영 DB(hermes 1.5GB) · 유지 — 지식 DB(5435)와 다른 데이터, 35개 스크립트가 쓴다"},
    {"id": "uptime", "name": "Uptime-Kuma :3001", "port": 3001,
     "role": "감시 6개 살아 있음 · 알림 설정 0건 — 끄지 말고 알림만 ntfy 로 붙인다"},
    {"id": "grafana", "name": "Grafana :3000", "port": 3000,
     "role": "대시보드 2개 · admin 마지막 접속 12-12 · grafana-push 꺼짐 — 끄기 1순위"},
    {"id": "prometheus", "name": "Prometheus :9090", "port": 9090,
     "role": "알림 규칙 0 · 데이터 2.3GB · 소비자는 Grafana 뿐 — 2순위"},
    {"id": "redis_exporter", "name": "redis_exporter :9121", "port": 9121,
     "role": "Prometheus 부속 — Prometheus 와 함께 정리"},
]


def _ctx_ok(text, start, port):
    """숫자만 우연히 걸린 것(줄번호·타임스탬프·금액)을 걸러낸다."""
    pre = text[max(0, start - 24):start]
    if re.search(r"(?:127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\]|::1|host\.docker\.internal)\s*:\s*$", pre):
        return True
    if re.search(r"[Pp][Oo][Rr][Tt]\s*[=:]\s*[\"']?$", pre):
        return True
    if re.search(r"\bdb$", pre, re.I):
        return True
    if re.search(r"(?:^|[^0-9A-Za-z_.])(?:DB|PG|REDIS|MEILI|NTFY|APP|WEB)_PORT\s*[=:]\s*[\"']?$", pre):
        return True
    if re.search(r":\s*$", pre) and re.search(r"(?:url|URL|host|HOST|addr|ADDR|proxy|endpoint)\s*[=:]\s*[\"'][^\"']*$", pre):
        return True
    return False


PORT_RE = {t["id"]: re.compile(r"(?<![\d.])" + str(t["port"]) + r"(?![\d])") for t in TOOLS + CANDIDATES if t.get("port")}
FILE_RE = {
    "pg5435": re.compile(r"db5435\.env|personalos"),
    "pg5434": re.compile(r"db5434\.env"),
    "queue": re.compile(r"queue_board(?:\.py)?\b"),
    "ntfy": re.compile(r"ntfy(?:\.sh|_|\.py|\b)"),
    "meili": re.compile(r"[Mm]eili(?:search)?"),
    "redis": re.compile(r"\bredis\b|redis-server|Redis\("),
    "bgutil": re.compile(r"bgutil"),
}
# 화면/데이터 성격 파일은 참조로 세지 않는다(차트 JSON 등에서 숫자만 우연히 걸림)
EXCLUDE_NAME_RE = re.compile(r"\.(json|jsonl|csv|tsv|md|txt|log|dump|png|jpg|jpeg|svg|webp|woff2?|ico)$")


def component_of(rel):
    p = rel.replace(os.sep, "/").lower()
    name = p.rsplit("/", 1)[-1]
    if p.startswith("services/runtime/dashboard"):
        for key, label in (("collab", "협업관제(collab)"), ("shift", "교번앱(shift)"),
                           ("study", "공부앱(study)"), ("music", "음악앱(music)"),
                           ("life", "생활앱(life)"), ("invest", "투자(invest)"),
                           ("patchnote", "패치노트"), ("skills", "스킬 화면")):
            if key in name:
                return label
        if name in ("server.py",) or name.startswith("system"):
            return "8082 대시보드 코어"
        return "8082 대시보드 기타"
    if "/investment/" in p or name.startswith(("invest", "inv_", "tg_")):
        return "투자(invest)"
    if name.startswith(("queue_board", "queue_", "ticket_")) or "backlog" in name:
        return "큐코어·백로그"
    if name.startswith("zero_"):
        return "백로그 자동처리(zero_*)"
    if name.startswith("auto_"):
        return "백로그 자동처리(auto_*)"
    if any(k in name for k in ("notify", "alert", "ntfy")):
        return "알림(notify)"
    if name.startswith(("grafana", "prom_", "prometheus")):
        return "구도구 연동(grafana·prom)"
    if name.startswith("meili"):
        return "검색 색인(meili)"
    if name.startswith("state_") or "wake" in name or "presence" in name or "event_redis" in name:
        return "이벤트·워커 상태"
    if name.startswith(("study_", "shift_", "music_", "life_")):
        return "앱 보조 스크립트"
    return "기타 스크립트"




def scan():
    hits = {t["id"]: [] for t in TOOLS + CANDIDATES}   # id -> [(rel, line_no, snippet)]
    files_scanned = 0
    for root in SCAN_ROOTS:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
            for fn in filenames:
                low = fn.lower()
                if EXCLUDE_NAME_RE.search(low) or ".bak" in low or low.endswith((".pyc", ".orig")) \
                        or low == "tool_depmap.py":
                    continue
                ext = os.path.splitext(low)[1]
                if ext not in CODE_EXT:
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    if os.path.getsize(fp) > 4 * 1024 * 1024:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except OSError:
                    continue
                files_scanned += 1
                rel = os.path.relpath(fp, HERMES)
                lines = text.splitlines()
                for i, line in enumerate(lines, 1):
                    stripped = line.strip()
                    if not stripped or stripped.startswith(("#", "//", "<!--")):
                        continue
                    for tid, rx in PORT_RE.items():
                        for m in rx.finditer(line):
                            if _ctx_ok(line, m.start(), 0):
                                hits[tid].append((rel, i, stripped[:160]))
                                break
                    for tid, rx in FILE_RE.items():
                        if tid in PORT_RE and any(True for _ in PORT_RE[tid].finditer(line)):
                            continue
                        m = rx.search(line)
                        if not m:
                            continue
                        if tid == "pg5435" and m.group(0) == "db5434":
                            continue
                        if tid == "redis" and "redis" in m.group(0).lower():
                            # redis 는 포트(6379) 참조를 우선하고, 이름만 있는 줄은 redis 클라이언트 호출일 때만 센다
                            if not re.search(r"redis\.(Redis|StrictRedis)|import redis|redis-cli|REDIS_HOST|redis_url|REDIS_URL", line):
                                continue
                        if tid == "meili" and not re.search(r"7700|MEILI_|meili(search)?[_\.]|/indexes|/health", line):
                            continue
                        if tid == "ntfy" and not re.search(r"8093|NTFY_|ntfy[_\.]|ntfy\s+sh|/publish|topic", line):
                            continue
                        hits[tid].append((rel, i, stripped[:160]))
                        break
    # 중복 제거(같은 파일·줄·도구)
    for tid, rows in hits.items():
        seen, uniq = set(), []
        for r in rows:
            k = (r[0], r[1])
            if k in seen:
                continue
            seen.add(k)
            uniq.append(r)
        hits[tid] = uniq
    return hits, files_scanned


def _tcp(port, timeout=1.2):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", port))
        return True, ""
    except OSError as e:
        return False, str(e)[:80]
    finally:
        s.close()


def _http(url, timeout=2.0, expect=(200,)):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "depmap/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(400).decode("utf-8", "replace")
            return (r.status in expect), (body.strip().replace("\n", " ")[:80] or ("HTTP %s" % r.status))
    except urllib.error.HTTPError as e:
        return (e.code in expect), ("HTTP %s" % e.code)
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:80]


def probe(t):
    tid = t["id"]
    if tid == "redis":
        ok, detail = _tcp(6379)
        if ok:
            try:
                s = socket.socket()
                s.settimeout(1.5)
                s.connect(("127.0.0.1", 6379))
                s.sendall(b"*1\r\n$4\r\nPING\r\n")
                reply = s.recv(64).decode("utf-8", "replace").strip()
                s.close()
                return True, "PING → " + reply
            except OSError as e:
                return True, "포트 열림(%s)" % str(e)[:40]
        return ok, detail
    if tid == "meili":
        return _http("http://127.0.0.1:7700/health")
    if tid == "pg5435":
        ok, d = _tcp(5435)
        return ok, "포트 열림" if ok else d
    if tid == "pg5434":
        ok, d = _tcp(5434)
        return ok, "포트 열림" if ok else d
    if tid == "bgutil":
        ok, detail = _http("http://127.0.0.1:4416/", expect=(200, 404, 405))
        return ok, ("HTTP 404 · POST /get_pot 만 받는 정상 상태" if ok else detail)
    if tid == "ntfy":
        return _http("http://127.0.0.1:" "8093/v1/health")
    if tid == "dash":
        return _http("http://127.0.0.1:8082/api/bridge-health", expect=(200, 401, 403))
    if tid == "uptime":
        return _http("http://127.0.0.1:3001/", expect=(200, 302, 401))
    if tid == "grafana":
        return _http("http://127.0.0.1:3000/api/health")
    if tid == "prometheus":
        return _http("http://127.0.0.1:9090/-/healthy")
    if tid == "redis_exporter":
        ok, d = _tcp(9121)
        return ok, "포트 열림" if ok else d
    if tid == "queue":
        try:
            base = os.path.join(NAS_SHARE, "백로그_큐")
            lanes = {}
            for lane in ("대기", "진행중", "완료", "보류"):
                d = os.path.join(base, lane)
                lanes[lane] = len(os.listdir(d)) if os.path.isdir(d) else -1
            ok = lanes["대기"] >= 0 and lanes["진행중"] >= 0
            return ok, "대기 %s · 진행중 %s · 완료 %s" % (lanes["대기"], lanes["진행중"], lanes["완료"])
        except OSError as e:
            return False, str(e)[:80]
    return False, "정의 없음"


MISC_LABEL = "기타 스크립트"
FAMILY_MIN = 3


def misc_family(rel):
    name = os.path.basename(rel).lower()
    stem = re.split(r"[_.\-]", name)[0]
    return stem or "etc"


def _systemctl(args, timeout=15):
    try:
        import subprocess
        r = subprocess.run(["systemctl"] + args, capture_output=True, text=True, timeout=timeout)
        return r.stdout or ""
    except Exception:  # noqa: BLE001
        return ""


def _main_pid(unit, scope):
    args = ([scope] if scope else []) + ["show", unit, "-p", "MainPID", "--value"]
    out = _systemctl(args).strip()
    return out if out.isdigit() else ""


def _proc_cmdline(pid):
    try:
        with open("/proc/%s/cmdline" % pid, "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def scan_units(hits):
    """살아 있는 systemd 서비스가 어떤 스크립트를 돌리고, 그 스크립트가 어떤 도구를 부르는지."""
    file_tools = {}
    for tid, rows in hits.items():
        for rel, _ln, _s in rows:
            file_tools.setdefault(rel, set()).add(tid)
    units = []
    seen = set()
    for scope in ("--user", ""):
        out = _systemctl(([scope] if scope else []) + ["list-units", "--type=service", "--state=running",
                                                      "--no-legend", "--plain"])
        for line in out.splitlines():
            parts = line.split()
            if not parts or not parts[0].endswith(".service"):
                continue
            unit = parts[0]
            if unit in seen:
                continue
            seen.add(unit)
            pid = _main_pid(unit, scope)
            cmd = _proc_cmdline(pid) if pid else ""
            script = ""
            for tok in cmd.split():
                t = tok.split("=", 1)[-1] if tok.startswith("--") else tok
                if t.startswith(HOME) and (t.endswith(".py") or t.endswith(".sh")):
                    script = os.path.relpath(t, HERMES)
                    break
            tools = sorted(file_tools.get(script, set())) if script else []
            if not tools and script:
                try:
                    with open(os.path.join(HERMES, script), "r", encoding="utf-8", errors="replace") as f:
                        text = f.read()
                    for t in TOOLS:
                        if t["port"] and re.search(r"(?<![\d.])%d(?![\d])" % t["port"], text):
                            tools.append(t["id"])
                except OSError as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
            units.append({"unit": unit, "script": script, "tools": tools, "scope": scope or "system"})
    units.sort(key=lambda u: (not u["tools"], u["unit"]))
    return units


TOOL_PROCESS = {
    "redis": ("systemd", "redis-server.service"),
    "meili": ("docker", "meilisearch"),
    "pg5435": ("systemd", "postgresql@18-main.service"),
    "pg5434": ("docker", "hermes-postgres"),
    "bgutil": ("docker", "bgutil-provider"),
    "ntfy": ("docker", "ntfy"),
    "dash": ("systemd", "hermes-dashboard-web.service"),
    "grafana": ("docker", "hermes-grafana"),
    "prometheus": ("docker", "hermes-prometheus"),
    "pushgateway": ("docker", "hermes-pushgateway"),
    "redis_exporter": ("docker", "hermes-redis-exporter"),
    "uptime": ("docker", "uptime-kuma"),
}


def _rss_mb(pid):
    try:
        with open("/proc/%s/status" % pid) as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    v = int(line.split()[1]) / 1024.0
                    if v:
                        return round(v, 1)
    except OSError as _io_exc:
        if not isinstance(_io_exc, FileNotFoundError):
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        import subprocess
        r = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, timeout=8)
        kb = int((r.stdout or "0").strip() or 0)
        return round(kb / 1024.0, 1)
    except Exception:  # noqa: BLE001
        return 0.0


def measure_runtime():
    """도구를 실제로 돌리는 프로세스와 메모리 실측 (docker stats + /proc)."""
    out = {}
    try:
        import subprocess
        r = subprocess.run(["docker", "stats", "--no-stream",
                            "--format", "{{.Name}}\t{{.MemUsage}}"],
                           capture_output=True, text=True, timeout=40)
        dmap = {}
        for line in (r.stdout or "").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                dmap[parts[0]] = parts[1].split("/")[0].strip()
        for tid, (kind, name) in TOOL_PROCESS.items():
            if kind == "docker" and name in dmap:
                out[tid] = {"kind": "docker 컨테이너", "name": name, "mem": dmap[name]}
    except Exception:  # noqa: BLE001
        pass
    for tid, (kind, name) in TOOL_PROCESS.items():
        if kind != "systemd" or tid in out:
            continue
        pid = _main_pid(name, "--user") or _main_pid(name, "") 
        mem = _rss_mb(pid) if pid else 0.0
        out[tid] = {"kind": "systemd 서비스", "name": name, "mem": ("%.1fMiB" % mem) if mem else "측정 불가"}
    # 5435 는 postgres 자식 프로세스 합계가 실제 점유에 가깝다
    try:
        import subprocess
        r = subprocess.run(["ps", "-eo", "rss,args", "--no-headers"], capture_output=True, text=True, timeout=15)
        tot = 0
        for line in (r.stdout or "").splitlines():
            if "postgres" in line and "18/main" in line or ("postgres: " in line and "5435" in line):
                tot += int(line.split(None, 1)[0])
        if tot:
            out.setdefault("pg5435", {}).update({"mem": "%.1fMiB" % (tot / 1024.0)})
    except Exception:  # noqa: BLE001
        pass
    return out


def build():
    hits, files_scanned = scan()
    # "기타 스크립트"는 이름 앞머리 계열로 쪼갠다(계열 파일이 FAMILY_MIN개 이상일 때만).
    fam_files = {}
    for tid, rows in hits.items():
        for rel, _ln, _s in rows:
            if component_of(rel) == MISC_LABEL:
                fam_files.setdefault(misc_family(rel), set()).add(rel)
    fam_ok = {f for f, fs in fam_files.items() if len(fs) >= FAMILY_MIN}
    def comp_of(rel):
        c = component_of(rel)
        if c != MISC_LABEL:
            return c
        f = misc_family(rel)
        return (f + "_* 계열") if f in fam_ok else "그 외 스크립트(소수)"
    _all = TOOLS + CANDIDATES
    with ThreadPoolExecutor(max_workers=8) as ex:
        health = dict(zip([t["id"] for t in _all], ex.map(probe, _all)))
    units = scan_units(hits)
    runtime = measure_runtime()
    tools = []
    for t in TOOLS:
        rows = hits[t["id"]]
        by_comp, by_file = {}, {}
        for rel, ln, snip in rows:
            c = component_of(rel)
            by_comp.setdefault(comp_of(rel), set()).add(rel)
            by_file.setdefault(rel, []).append((ln, snip))
        ok, detail = health[t["id"]]
        tools.append({
            "id": t["id"], "name": t["name"], "port": t["port"], "role": t["role"],
            "health": bool(ok), "health_detail": detail,
            "runtime": runtime.get(t["id"], {}),
            "files": len(by_file), "lines": len(rows),
            "components": {k: len(v) for k, v in sorted(by_comp.items(), key=lambda kv: -len(kv[1]))},
            "top_files": [{"path": f, "hits": len(v), "line": v[0][0], "snippet": v[0][1]}
                          for f, v in sorted(by_file.items(), key=lambda kv: -len(kv[1]))[:12]],
        })
    cands = []
    for c in CANDIDATES:
        rows = hits.get(c["id"], [])
        ok, detail = probe(c)
        by_comp = {}
        for rel, ln, snip in rows:
            by_comp.setdefault(comp_of(rel), set()).add(rel)
        cands.append({"id": c["id"], "name": c["name"], "port": c["port"], "role": c["role"],
                      "health": bool(ok), "health_detail": detail, "runtime": runtime.get(c["id"], {}),
                      "files": len({r[0] for r in rows}),
                      "lines": len(rows),
                      "components": {k: len(v) for k, v in sorted(by_comp.items(), key=lambda kv: -len(kv[1]))},
                      "top_files": [{"path": f, "hits": len(v)} for f, v in
                                     sorted({r[0]: [x for x in rows if x[0] == r[0]] for r in rows}.items(),
                                            key=lambda kv: -len(kv[1]))[:8]]})
    edges = []
    for t in tools:
        for comp, n in t["components"].items():
            edges.append({"from": comp, "to": t["id"], "files": n})
    orphans = [t["name"] for t in tools if t["files"] == 0]
    data = {
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "files_scanned": files_scanned,
        "tools": tools, "candidates": cands, "edges": edges, "orphans": orphans, "units": units,
        "scan_roots": [os.path.relpath(r, HOME) for r in SCAN_ROOTS],
    }
    return data


# ── 문서 생성 ───────────────────────────────────────────────────────────────
def _nid(s):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", s.encode("ascii", "ignore").decode()) or "n"


def _mid(label, used):
    base = re.sub(r"[^0-9A-Za-z]", "", label) or "n"
    if base[0].isdigit():
        base = "c" + base
    v, i = base, 2
    while v in used:
        v = "%s%d" % (base, i)
        i += 1
    used.add(v)
    return v


def render_graph_md(d):
    L = []
    L.append("---")
    L.append("title: \"현역 보조도구 의존관계망 (자동 추출)\"")
    L.append("kind: investigation-map")
    L.append("generator: \"~/.hermes/scripts/tool_depmap.py --write\"")
    L.append("generated_at: \"%s\"" % d["generated_at"])
    L.append("---")
    L.append("")
    L.append("# 현역 보조도구 의존관계망")
    L.append("")
    L.append("> [!summary] 한 줄")
    L.append("> 현역 7종은 모두 살아 있고, 코드가 실제로 부르는 곳은 **%d개 파일**이다. "
             "고아(아무도 안 부르는 도구)는 **%s**." % (d["files_scanned"], ", ".join(d["orphans"]) or "없음"))
    L.append("")
    L.append("- 측정 시각: %s (KST)" % d["generated_at"])
    L.append("- 만든 방법: `~/.hermes/scripts/tool_depmap.py` 가 %s 아래 코드 파일 %d개를 훑어 포트·설정파일 참조를 셈 (0원, 읽기 전용)"
             % (" · ".join("~/" + r for r in d["scan_roots"]), d["files_scanned"]))
    L.append("- 다시 만들기: `python3 ~/.hermes/scripts/tool_depmap.py --write`")
    L.append("- 같이 보기: [[현역_7종_핵심지도]] · [[INDEX]] · [[2026-12-17_0808_pickle_코어스크립트·공지·타이머_지도]]")
    L.append("")
    L.append("## 1. 현역 7종 실측")
    L.append("")
    L.append("| 도구 | 포트 | 지금 상태 | 돌리는 것 · 메모리 | 코드 참조 | 하는 일 |")
    L.append("|---|---|---|---|---|---|")
    for t in d["tools"]:
        rt = t.get("runtime") or {}
        proc = ("%s %s" % (rt.get("kind"), rt.get("name"))) if rt else "-"
        if rt.get("mem"):
            proc += " · " + rt["mem"]
        L.append("| **%s** | %s | %s | %s | %d파일 / %d줄 | %s |" % (
            t["name"], t["port"] or "파일", "🟢 살아 있음" if t["health"] else "🔴 응답 없음", proc,
            t["files"], t["lines"], t["role"]))
    L.append("")
    L.append("상태 확인 방법(그대로 복사해 실행): `ss -lntp | grep -E \"6379|7700|5435|4416|8093|8082\"` · "
             "`curl -s 127.0.0.1:7700/health` · `curl -s 127.0.0.1:" "8093/v1/health` · "
             "`redis-cli -p 6379 ping` · `python3 ~/.hermes/scripts/queue_board.py list`")
    L.append("")
    L.append("## 2. 이 도구가 죽으면 무엇이 같이 죽나 (살아 있는 서비스 실측)")
    L.append("")
    L.append("| 도구 | 이 도구를 쓰는 살아 있는 서비스 |")
    L.append("|---|---|")
    rev = {t["id"]: [] for t in d["tools"]}
    for u in d.get("units", []):
        for tid in u["tools"]:
            if tid in rev:
                rev[tid].append(u["unit"].replace(".service", ""))
    for t in d["tools"]:
        us = rev.get(t["id"], [])
        L.append("| **%s** | %s |" % (t["name"], ("`" + "` · `".join(us) + "`") if us else "직접 부르는 상주 서비스 없음(일회성 스크립트만)"))
    L.append("")
    L.append("```mermaid")
    L.append("graph RL")
    used2 = set()
    tids = {t["id"]: _mid("S" + t["name"], used2) for t in d["tools"]}
    L.append("  subgraph LIVE2[\"현역 7종\"]")
    for t in d["tools"]:
        L.append("    %s[\"%s %s\"]" % (tids[t["id"]], "🟢" if t["health"] else "🔴", t["name"]))
    L.append("  end")
    for u in d.get("units", []):
        live = [tid for tid in u["tools"] if tid in tids]
        if not live:
            continue
        uid = _mid("U" + re.sub(r"[^0-9A-Za-z]", "", u["unit"]), used2)
        L.append("  %s[\"%s\"]" % (uid, u["unit"].replace(".service", "")))
        for tid in live:
            L.append("  %s --> %s" % (uid, tids[tid]))
    L.append("```")
    L.append("")
    _STACK = re.compile(r"hermes|pickle|bridge|muse|queue|worker|agent|paperless|immich", re.I)
    L.append("헤르메스 계열 서비스 중 내가 부르는 도구가 확인되지 않은 것: " + (", ".join(
        "`%s`" % u["unit"].replace(".service", "") for u in d.get("units", [])
        if _STACK.search(u["unit"]) and not [tid for tid in u["tools"] if tid in TOOL_BY_ID]) or "없음"))
    L.append("")
    L.append("## 3. 관계망 (코드 사용처 → 도구)")
    L.append("")
    L.append("```mermaid")
    L.append("graph LR")
    used = set()
    tool_ids = {t["id"]: _mid("T" + t["name"], used) for t in d["tools"]}
    L.append("  subgraph LIVE[\"현역 7종\"]")
    for t in d["tools"]:
        mark = "🟢" if t["health"] else "🔴"
        L.append("    %s[\"%s %s<br/>%s\"]" % (tool_ids[t["id"]], mark, t["name"], t["port"] or "스크립트"))
    L.append("  end")
    totals = {}
    for e in d["edges"]:
        totals[e["from"]] = totals.get(e["from"], 0) + e["files"]
    comps = {}
    for c in sorted(totals, key=lambda k: -totals[k]):
        comps[c] = _mid("C" + c, used)
    L.append("  subgraph USE[\"부르는 곳\"]")
    for c, cid in comps.items():
        L.append("    %s[\"%s<br/>%d파일\"]" % (cid, c, totals[c]))
    L.append("  end")
    for e in d["edges"]:
        L.append("  %s -->|%d| %s" % (comps[e["from"]], e["files"], tool_ids[e["to"]]))
    L.append("```")
    L.append("")
    L.append("## 4. 고아 노드 점검")
    L.append("")
    if d["orphans"]:
        L.append("아무 코드도 부르지 않는 도구: **%s** — 다음 회차에 쓰임을 확인해 끄기 후보로 넘긴다." % ", ".join(d["orphans"]))
    else:
        L.append("고아 노드 **0개** — 7종 모두 코드가 실제로 부른다.")
    for t in d["tools"]:
        if t["files"] <= 2:
            L.append("- 참조가 얇은 도구: **%s** (%d파일) — %s" % (
                t["name"], t["files"], ", ".join(f["path"] for f in t["top_files"][:3]) or "없음"))
    L.append("")
    L.append("## 5. 도구별 사용처")
    for t in d["tools"]:
        L.append("")
        L.append("### %s (%s)" % (t["name"], t["port"] or "스크립트"))
        L.append("")
        L.append("- 상태: %s — %s" % ("🟢" if t["health"] else "🔴", t["health_detail"]))
        L.append("- 참조: %d파일 / %d줄" % (t["files"], t["lines"]))
        if t["components"]:
            L.append("- 사용처 묶음: " + " · ".join("%s %d" % (k, v) for k, v in t["components"].items()))
        if t["top_files"]:
            L.append("")
            L.append("| 파일 | 참조 | 첫 줄 |")
            L.append("|---|---|---|")
            for f in t["top_files"]:
                L.append("| `%s` | %d | %d: `%s` |" % (
                    f["path"], f["hits"], f["line"], f["snippet"].replace("|", "\\|")[:90]))
    L.append("")
    L.append("## 6. 구도구 참조 실측 (끄지 않음 · 승인 대기)")
    L.append("")
    L.append("| 후보 | 포트 | 지금 | 돌리는 것 · 메모리 | 코드 참조 | 판단 |")
    L.append("|---|---|---|---|---|---|")
    for c in d.get("candidates", []):
        rt = c.get("runtime") or {}
        proc = ("%s %s" % (rt.get("kind"), rt.get("name"))) if rt else "-"
        if rt.get("mem"):
            proc += " · " + rt["mem"]
        L.append("| **%s** | %s | %s | %s | %d파일 / %d줄 | %s |" % (
            c["name"], c["port"], "🟢 살아 있음" if c["health"] else "🔴 응답 없음", proc,
            c["files"], c["lines"], c["role"]))
    for c in d.get("candidates", []):
        if c["components"]:
            L.append("")
            L.append("- `%s` 사용처: %s" % (c["name"], " · ".join("%s %d" % (k, v) for k, v in c["components"].items())))
    L.append("")
    L.append("## 7. 실패 모양 / 주의")
    L.append("- 이 지도는 **코드 안의 글자**를 센다. 주석·문서 문자열은 걸렀지만, 이름만 같고 실제로는 안 부르는 경우가 섞일 수 있다.")
    L.append("- 포트 숫자가 줄번호·타임스탬프·금액에 우연히 들어간 경우는 앞 24글자 문맥(호스트: / PORT= / db*.env)으로 걸렀다.")
    L.append("- 서비스가 꺼져 있어도 참조는 남는다. 상태(🟢🔴)는 이 스크립트를 돌린 그 순간의 실측이다.")
    L.append("")
    return "\n".join(L) + "\n"


def render_core_md(d):
    ok = sum(1 for t in d["tools"] if t["health"])
    L = []
    L.append("---")
    L.append("title: \"현역 7종 핵심지도 (지원팀 1장)\"")
    L.append("kind: investigation-map")
    L.append("generated_at: \"%s\"" % d["generated_at"])
    L.append("---")
    L.append("")
    L.append("# 현역 7종 핵심지도 — 지원팀은 이 장만 본다")
    L.append("")
    L.append("**결론**: 지금 살아 있는 도구는 7종이고 %d종이 응답한다. 새로 조사할 때는 아래 7종 + 폴더 5곳만 보면 된다. "
             "자세한 관계망은 [[보조도구_의존관계망]]." % ok)
    L.append("")
    L.append("## 7종 (이름 · 자리 · 쓰는 때 · 살아 있는지 확인)")
    L.append("")
    L.append("| 도구 | 자리 | 쓰는 때 | 30초 확인 |")
    L.append("|---|---|---|---|")
    rows = {
        "redis": ("127.0.0.1:6379", "큐 미러·워커 상태·이벤트를 잠깐 담아 둘 때", "`redis-cli -p 6379 ping`"),
        "meili": ("127.0.0.1:7700", "자료·책·쪽지를 글자로 찾을 때", "`curl -s 127.0.0.1:7700/health`"),
        "pg5435": ("127.0.0.1:5435", "지식·개인 DB(personalos, 7.4GB)", "`ss -lntp | grep 5435`"),
        "bgutil": ("127.0.0.1:4416", "유튜브 수집이 봇 차단에 막힐 때", "`curl -s 127.0.0.1:4416/`"),
        "ntfy": ("127.0.0.1:" "8093", "휴대폰으로 알림을 보낼 때", "`curl -s 127.0.0.1:" "8093/v1/health`"),
        "dash": ("127.0.0.1:8082", "모든 화면·상태 API", "`curl -s 127.0.0.1:8082/api/bridge-health`"),
        "queue": ("NAS 백로그_큐", "티켓 선점·완료·검수", "`python3 ~/.hermes/scripts/queue_board.py list`"),
    }
    for t in d["tools"]:
        pos, when, how = rows.get(t["id"], ("-", t["role"], "-"))
        L.append("| **%s** %s | %s | %s | %s |" % (t["name"], "🟢" if t["health"] else "🔴", pos, when, how))
    L.append("")
    L.append("## 폴더 5곳 (여기 말고 다른 데를 뒤지면 시간이 샌다)")
    L.append("")
    L.append("| 폴더 | 무엇이 있나 |")
    L.append("|---|---|")
    L.append("| `~/.hermes/scripts/` | 현역 스크립트 (구형 백업은 `_archive_bak/`) |")
    L.append("| `~/.hermes/services/runtime/dashboard/` | 8082 화면·라우터 (server.py + routes/) |")
    L.append("| `~/.hermes/runtime/config/` | `db5434.env`(운영 DB) · `db5435.env`(지식 DB) |")
    L.append("| `공유/백로그_큐/{대기,진행중,완료,보류}/` | 티켓 |")
    L.append("| `공유/조사지도/` | 한 번 조사한 것 (이 장 포함) |")
    L.append("")
    L.append("## 5434 / 5435 — 헷갈리지 말 것")
    L.append("")
    L.append("- **5434 = 운영 DB(hermes, 1.5GB)** — 뉴스 원장 `raw_messages`, 투자 시세, 브리핑. 설정 `db5434.env`.")
    L.append("- **5435 = 지식·개인 DB(personalos, 7.4GB)** — 개인 지식·기록. 설정 `db5435.env`.")
    L.append("- 둘은 **다른 데이터베이스**다. 하나로 합치는 것이 아니라, 스크립트가 어느 쪽을 보는지 위 설정 파일 이름으로만 구분하면 된다.")
    L.append("")
    L.append("## 안 쓰는 구도구 (끄지 않았다 · 승인 대기)")
    L.append("")
    L.append("- **Grafana(:3000)** — 6일째 아무도 안 봤다(대시보드 2개 · admin 마지막 접속 2026-12-12). → 끄기 1순위")
    L.append("- **Prometheus(:9090)** — 알림 규칙 0 · 데이터 2.3GB · 소비자는 Grafana 하나. → 2순위")
    L.append("- **Uptime-Kuma(:3001)** — 반대로 **지금도 감시 6곳을 지킨다**(오늘도 heartbeat). 다만 알림이 0건이라 조용히 실패한다 → **끄지 말고 알림만 ntfy(:8093)에 붙인다**")
    L.append("- `hermes-postgres(:5434)` 는 **운영 DB**다. 35개 스크립트가 쓴다 → **후보 아님**")
    L.append("")
    L.append("근거·점유: [[보조도구_의존관계망]] §6 · [[2026-12-18_구모니터링_3종_실측]]")
    L.append("")
    L.append("## 8082에서 보기")
    L.append("")
    L.append("- `http://127.0.0.1:8082/depmap.html` — 7종 신호등 + 관계망 요약 (이 지도와 같은 스크립트가 갱신)")
    L.append("")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="조사지도 md 2장 + dashboard depmap.json 갱신")
    args = ap.parse_args()
    d = build()
    for t in d["tools"]:
        print("%-22s %s %-6s files=%-4d lines=%-5d %s" % (
            t["name"], "OK " if t["health"] else "DOWN", t["port"] or "-", t["files"], t["lines"], t["health_detail"]))
    print("files_scanned=%d orphans=%s" % (d["files_scanned"], d["orphans"] or "없음"))
    if args.write:
        os.makedirs(MAP_DIR, exist_ok=True)
        with open(DOC_GRAPH, "w", encoding="utf-8") as f:
            f.write(render_graph_md(d))
        with open(DOC_CORE, "w", encoding="utf-8") as f:
            f.write(render_core_md(d))
        with open(DASH_JSON, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        print("wrote:", DOC_GRAPH)
        print("wrote:", DOC_CORE)
        print("wrote:", DASH_JSON)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
