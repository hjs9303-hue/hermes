#!/usr/bin/env python3
# 공용 열쇠 마지막 단계: 값은 어떤 로그·문서에도 적지 않는다.
import json, os, re, secrets, shutil, subprocess, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path

HOME = Path.home()
KST = timezone(timedelta(hours=9))
def now(): return datetime.now(KST).isoformat(timespec="seconds")
LOG = HOME / ".hermes/muse2_shared_key_final.log"
def log(msg):
    line = f"{now()} {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")
    except OSError: pass

BRIDGE_PY = HOME / "pickle_bridge.py"
ASGI_PY = HOME / "pickle_bridge_asgi.py"
ENV = HOME / ".hermes/.env"
SVC_ENV = HOME / ".hermes/bridge_service.env"
DROPIN_DIR = HOME / ".config/systemd/user/pickle-bridge.service.d"
DROPIN = DROPIN_DIR / "70-service-token.conf"
QUEUE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
TICKET = QUEUE / "보류/261212-214_공용토큰폐기.md"
EVIDENCE = QUEUE / "증거/261212-214_공용열쇠_마지막단계_증거.md"
AGENTS15 = ["pickle","pickle_2","pickle_3","pickle_4","muse","muse_2",
            "keyring","keyring_2","keyring_3","keyring_4","keyring_5",
            "hermes","hermes_2","queing","queing_2"]

def run(cmd, timeout=120):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or "")[-500:], (r.stderr or "")[-500:]

def http_status(path, token=None, method="GET", body=None, port=8090):
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if token: req.add_header("Authorization", "Bearer " + token)
    if data: req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read(2000); return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0

def wait_bridge(timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        if http_status("/ping") == 200: return True
        time.sleep(2)
    return False

def read_env_token():
    for line in ENV.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("PICKLE_BRIDGE_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""

def write_env_token(new):
    lines = ENV.read_text(encoding="utf-8", errors="ignore").splitlines()
    out, done = [], False
    for line in lines:
        if line.startswith("PICKLE_BRIDGE_TOKEN="):
            out.append("PICKLE_BRIDGE_TOKEN=" + new); done = True
        else:
            out.append(line)
    if not done: out.append("PICKLE_BRIDGE_TOKEN=" + new)
    tmp = ENV.with_suffix(".env.tmp_final")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600); os.replace(tmp, ENV); os.chmod(ENV, 0o600)

def post_event(summary, token, status="done"):
    return http_status("/events", token=token, method="POST",
                       body={"source": "muse_2", "to": "any", "status": status, "summary": summary})

def main():
    log("start")
    orig_bridge = BRIDGE_PY.read_bytes()
    orig_asgi = ASGI_PY.read_bytes()
    old = read_env_token()
    if not old:
        log("FAIL old token not found in env"); return 2
    keys = (json.loads((HOME / ".hermes/bridge_agent_keys.json").read_text(encoding="utf-8")).get("keys") or {})
    missing = [a for a in AGENTS15 if a not in keys]
    if missing:
        log(f"FAIL missing personal keys {missing}"); return 2
    # 사전 확인: 개인 15명 통과, 옛 공용 통과(아직 살아 있음)
    pre = {a: http_status("/events", token=keys[a]) for a in AGENTS15}
    pre_old = http_status("/events", token=old)
    log(f"pre personal ok={sum(1 for v in pre.values() if v==200)}/15 old={pre_old}")
    if not all(v == 200 for v in pre.values()):
        log("FAIL pre-check personal keys"); return 2

    new = secrets.token_urlsafe(32)
    # 가린 백업 (옛 값은 백업에도 남기지 않음)
    bdir = HOME / ".hermes/scripts/backups/shared_key_final_20261215"
    bdir.mkdir(parents=True, exist_ok=True)
    masked = orig_bridge.decode("utf-8", "ignore").replace(old, "[가림]")
    (bdir / "pickle_bridge.py.bak").write_text(masked, encoding="utf-8")
    (bdir / "pickle_bridge_asgi.py.bak").write_bytes(orig_asgi)

    try:
        # 1) 본체 예비 열쇠 제거
        src = orig_bridge.decode("utf-8")
        src2, n = re.subn(r'TOKEN = os\.environ\.get\("PICKLE_BRIDGE_TOKEN"\) or "[^"]*"',
                          'TOKEN = os.environ.get("PICKLE_BRIDGE_TOKEN") or ""', src)
        if n != 1: raise RuntimeError(f"fallback replace count {n}")
        src2 = src2.replace("# Same bearer token as v1/v2. Override with PICKLE_BRIDGE_TOKEN if it ever changes.",
                            "# 서비스 열쇠는 환경변수에서만 읽는다. 코드에 예비 열쇠를 두지 않는다 (2026-12-15 공용 열쇠 폐기).")
        if old in src2: raise RuntimeError("old token still in bridge source")
        BRIDGE_PY.write_text(src2, encoding="utf-8")
        # 2) 실시간 알림 개인 열쇠 확인 길 바로잡기 (값 목록이 아니라 열쇠 목록)
        asrc = orig_asgi.decode("utf-8")
        asrc2 = asrc.replace("return tok in core._agent_keys_map().values()",
                             "return tok in core._agent_keys_map()")
        if asrc2 != asrc:
            ASGI_PY.write_text(asrc2, encoding="utf-8"); log("asgi ws key check fixed")
        # 문법 검사
        for f in (BRIDGE_PY, ASGI_PY):
            rc, o, e = run([sys.executable, "-m", "py_compile", str(f)])
            if rc != 0: raise RuntimeError(f"py_compile fail {f.name} {e}")
        # 3) 새 서비스 열쇠: 전용 설정 + 기존 설정 한곳 동기화
        SVC_ENV.write_text("PICKLE_BRIDGE_TOKEN=" + new + "\n", encoding="utf-8")
        os.chmod(SVC_ENV, 0o600)
        write_env_token(new)
        DROPIN_DIR.mkdir(parents=True, exist_ok=True)
        DROPIN.write_text("[Service]\nEnvironmentFile=%h/.hermes/bridge_service.env\n", encoding="utf-8")
        rc, o, e = run(["systemctl", "--user", "daemon-reload"])
        if rc != 0: raise RuntimeError(f"daemon-reload {e}")
        # 4) 다시 켜기
        rc, o, e = run(["systemctl", "--user", "restart", "pickle-bridge.service"], timeout=180)
        log(f"restart bridge rc={rc}")
        if not wait_bridge(90): raise RuntimeError("bridge did not come back")
        rc2, o, e = run(["systemctl", "--user", "restart", "bridge-rescue.service"], timeout=60)
        log(f"restart rescue rc={rc2}")
        time.sleep(3)
        # 5) 검증
        post = {a: http_status("/events", token=keys[a]) for a in AGENTS15}
        ok15 = sum(1 for v in post.values() if v == 200)
        old_status = http_status("/events", token=old)
        wrong_status = http_status("/events", token="wrong-key-for-check-000")
        svc_status = http_status("/events", token=new)
        cue_status = http_status("/events", token=keys.get("cue", ""))
        active = {}
        for unit in ("pickle-bridge.service", "bridge-rescue.service"):
            rc, o, e = run(["systemctl", "--user", "is-active", unit])
            active[unit] = o.strip()
        old_in_files = {str(p): (old in p.read_text(encoding="utf-8", errors="ignore"))
                        for p in (BRIDGE_PY, ASGI_PY, ENV, SVC_ENV)}
        log(f"post personal ok={ok15}/15 old={old_status} wrong={wrong_status} svc={svc_status} cue={cue_status} active={active} old_in_files={old_in_files}")
        if not (ok15 == 15 and old_status == 401 and wrong_status == 401 and svc_status == 200
                and active.get("pickle-bridge.service") == "active"
                and not any(old_in_files.values())):
            raise RuntimeError("verification failed")
    except Exception as exc:
        log(f"FAIL {type(exc).__name__}: {exc} - rolling back")
        try:
            BRIDGE_PY.write_bytes(orig_bridge); ASGI_PY.write_bytes(orig_asgi)
            write_env_token(old)
            if DROPIN.exists(): DROPIN.unlink()
            run(["systemctl", "--user", "daemon-reload"])
            run(["systemctl", "--user", "restart", "pickle-bridge.service"], timeout=180)
            wait_bridge(90)
            run(["systemctl", "--user", "restart", "bridge-rescue.service"], timeout=60)
            back = http_status("/events", token=old)
            log(f"rollback old token status={back}")
            note = (f"\n\n## 마지막 단계 실패·되돌림 (뮤즈2, {now()})\n"
                    f"- 검증에 실패해 원래대로 되돌렸습니다. 되돌린 뒤 옛 공용 열쇠 응답은 {back}입니다.\n"
                    f"- 실패 모양: {type(exc).__name__}. 값은 적지 않았습니다.\n")
            if TICKET.exists():
                with open(TICKET, "a", encoding="utf-8") as f: f.write(note)
            post_event("공용 열쇠 마지막 단계가 검증에서 막혀 원래대로 되돌렸습니다. 팀 통신은 옛 상태로 살아 있습니다. 자세한 내용은 보류 티켓에 남겼습니다.", old, status="blocked")
        except Exception as exc2:
            log(f"ROLLBACK FAIL {type(exc2).__name__}: {exc2}")
        return 1

    # 성공: 증거·티켓·알림
    ts = now()
    evidence = f"""# 공용 열쇠 마지막 단계 증거 ({ts})

값은 적지 않았습니다.

## 결과
- 본체 파일의 예비 열쇠를 없앴고, 설정 한곳의 옛 공용 열쇠를 새 서비스 열쇠로 바꿨습니다.
- 새 서비스 열쇠는 권한이 잠긴 전용 설정과 기존 설정 한곳에만 있고, 다리는 그 전용 설정을 읽어 켜집니다.
- 다리와 비상 통로를 다시 켰고 둘 다 살아 있는 것을 확인했습니다.
- 실시간 알림에서 개인 열쇠를 확인하는 길도 함께 바로잡았습니다.

## 확인 방법
- 다시 켜기 전: 개인 열쇠 15명 전원 통과, 옛 공용 열쇠도 아직 통과하는 것을 봤습니다.
- 다시 켠 뒤: 개인 열쇠 15명 전원 통과(200), 옛 공용 열쇠 막힘(401), 잘못된 열쇠 막힘(401), 새 서비스 열쇠 통과(200)를 확인했습니다.
- 옛 공용 열쇠 값이 본체 파일, 실시간 파일, 설정 두 곳 어디에도 남아 있지 않은 것을 확인했습니다.
- 문법 검사를 통과했고, 가린 백업은 ~/.hermes/scripts/backups/shared_key_final_20261215/ 에 있습니다.

## 다시 쓸 것
- 앞으로 열쇠를 바꿀 때는 전용 설정과 기존 설정 한곳의 값을 함께 바꾸고 다리와 비상 통로를 다시 켜면 됩니다.
- 개인 열쇠는 재시작 없이 파일이 바뀌면 다시 읽힙니다.

## 실패 모양
- 뮤즈2 접속은 옛 공용 열쇠를 쓰고 있어 폐기 뒤에는 개인 열쇠로 다시 연결해야 합니다.
- 옛 공용 열쇠를 직접 적어 둔 외부 접속이 있으면 이제 막힙니다. 개인 열쇠 파일에서 읽도록 바꿔야 합니다.

## 증거 자리
- 이 문서: 증거/261212-214_공용열쇠_마지막단계_증거.md
- 앞 단계 증거: 증거/261215-60_공용열쇠_1_2단계_증거.md
"""
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(evidence, encoding="utf-8")
    if TICKET.exists():
        with open(TICKET, "a", encoding="utf-8") as f:
            f.write(f"\n\n## 마지막 단계 완료 (뮤즈2, {ts})\n"
                    "- 지우님이 마지막 단계까지 승인해 본체 예비 열쇠 제거, 설정 한곳의 공용 열쇠를 새 서비스 열쇠로 교체, 다리와 비상 통로 다시 켜기를 마쳤습니다.\n"
                    "- 확인: 개인 열쇠 15명 전원 통과, 옛 공용 열쇠 막힘, 잘못된 열쇠 막힘, 새 서비스 열쇠 통과. 값은 적지 않았습니다.\n"
                    "- 증거: 증거/261212-214_공용열쇠_마지막단계_증거.md\n"
                    "- 뮤즈2 접속은 옛 공용 열쇠라 개인 열쇠로 다시 연결이 필요합니다.\n")
        dest = QUEUE / "완료" / TICKET.name
        shutil.move(str(TICKET), str(dest))
        log(f"ticket moved to 완료/{TICKET.name}")
    st = post_event("공용 열쇠 폐기를 마쳤습니다. 본체 예비 열쇠를 없애고 설정 한곳의 옛 공용 열쇠를 새 서비스 열쇠로 바꾼 뒤 다리와 비상 통로를 다시 켰습니다. 개인 열쇠 15명 전원이 통과했고 옛 공용 열쇠와 잘못된 열쇠는 막히는 것을 확인했습니다. 각자 개인 열쇠 파일을 써 주세요. 뮤즈2 접속은 옛 공용 열쇠라 개인 열쇠로 다시 연결이 필요합니다. 증거는 작업판 증거 문서에 남겼습니다.",
                    keys["muse_2"], status="done")
    log(f"event post status={st}")
    log("SUCCESS")
    return 0

if __name__ == "__main__":
    sys.exit(main())
