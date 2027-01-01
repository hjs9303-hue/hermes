#!/usr/bin/env python3
"""261227-479: syncthing .sync-conflict 개수 + TLS 인증서 만료 D-Day 0토큰 일일 점검.

- syncthing: config.xml 의 동기화 폴더에서 *sync-conflict* 파일 수를 세어 전일 대비 늘면 1줄 알림.
- TLS: ~/.hermes/secrets/ssl/*.fullchain.pem 의 notAfter 까지 D-30/14/7/1 경계면 1줄 알림.
- 롤백: TIMER_SYNCTHING_SCAN=0 / TIMER_TLS_AUDIT=0.  파일 삭제 0(읽기만).
- 상태: ~/.hermes/state/syncthing_tls_scan.json   시험: --selftest
"""
import glob, json, os, re, ssl, subprocess, sys, tempfile
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
CFG = os.path.join(HOME, "syncthing-config", "config.xml")
CERTS = os.path.join(HOME, ".hermes", "secrets", "ssl", "*.fullchain.pem")
STATE = os.path.join(HOME, ".hermes", "state", "syncthing_tls_scan.json")
THRESH = (30, 14, 7, 1)


def _honest():
    return os.environ.get("SYNCTHING_TLS_HONEST_V1", "1").strip() != "0"


def _rc(out):
    # 261231-786 체크2: 못 본 것(NOT_SEEN)=rc2, 오류=rc1, 정상=rc0
    if not _honest():
        return 0
    errs = out.get("errors") or []
    if any(e.startswith("NOT_SEEN") for e in errs):
        return 2
    return 1 if errs else 0


def _on(env):
    return os.environ.get(env, "1").strip() != "0"


def _paths(cfg=CFG):
    try:
        txt = open(cfg, encoding="utf-8", errors="ignore").read()
    except OSError:
        return []
    return [p for p in re.findall(r'path="([^"]+)"', txt) if p]


def count_conflicts(paths):
    return sum(len(glob.glob(os.path.join(glob.escape(r), "**", "*sync-conflict*"), recursive=True)) for r in paths)


def days_left(cert, now=None):
    d = ssl._ssl._test_decode_cert(cert)["notAfter"]
    exp = datetime.strptime(d, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    return (exp - (now or datetime.now(timezone.utc))).days


def bucket(days):
    for t in sorted(THRESH):
        if days <= t:
            return t
    return None


def alert(title, body, key):
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ntfy_core_push
        r = ntfy_core_push.push_notice("syncthing_tls_scan", title, body, dedup_key=key, gap_min=0, again_hours=20)
        return bool(r.get("ok"))
    except Exception as e:  # 알림 실패가 점검을 막지 않는다
        print(f"notify_err: {e}")
        return False


def scan(state_path=STATE):
    try:
        state = json.load(open(state_path, encoding="utf-8"))
    except Exception:
        state = {}
    out = {"ts": datetime.now().isoformat(timespec="seconds")}
    errors = []
    if _on("TIMER_SYNCTHING_SCAN"):
        paths = _paths(CFG)
        out["syncthing_paths"] = len(paths)
        if not paths:
            errors.append("NOT_SEEN:syncthing_config")
        n = count_conflicts(paths)
        prev = state.get("conflicts")
        out["conflicts"] = n
        if prev is not None and n > prev:
            alert("syncthing 충돌파일 증가", f".sync-conflict {prev}→{n}개", f"syncthing_conflict:{n}")
        state["conflicts"] = n
    else:
        out["syncthing"] = "off"
    if _on("TIMER_TLS_AUDIT"):
        res = {}
        certs = sorted(glob.glob(CERTS))
        out["tls_certs"] = len(certs)
        if not certs:
            errors.append("NOT_SEEN:tls_certs")
        for c in certs:
            try:
                dl = days_left(c)
            except Exception as e:
                errors.append("%s:%s" % (os.path.basename(c), type(e).__name__))
                continue
            res[os.path.basename(c)] = dl
            t = bucket(dl)
            if t is not None:
                alert(f"TLS 인증서 만료 D-{dl}", f"{os.path.basename(c)} 만료까지 {dl}일 (경보선 D-{t})", f"tls:{os.path.basename(c)}:{t}")
        out["tls_days_left"] = res
        state["tls_days_left"] = res
    else:
        out["tls"] = "off"
    try:
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
    except OSError as e:
        out["state_err"] = str(e)
        errors.append("STATE_WRITE:%s" % type(e).__name__)
    out["errors"] = errors
    out["ok"] = not errors
    return out


def selftest():
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "s", "sub"))
        for f in ("a.sync-conflict-20261228-1.txt", "sub/b.sync-conflict-20261228-2.txt"):
            open(os.path.join(td, "s", f), "w").write("x")
        n = count_conflicts([os.path.join(td, "s")])
        assert n == 2, n
        assert len(glob.glob(os.path.join(td, "s", "**", "*sync-conflict*"), recursive=True)) == 2  # 삭제 0
        cert = os.path.join(td, "t.fullchain.pem")
        key = os.path.join(td, "t.key")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key,
                        "-out", cert, "-days", "13", "-subj", "/CN=selftest"],
                       check=True, capture_output=True)
        dl = days_left(cert)
        assert dl in (12, 13, 14), dl
        assert bucket(dl) == 14 and bucket(dl - 7) == 7 and bucket(31) is None
        # 정직화: 설정·인증서 없음은 정상 0건이 아니라 NOT_SEEN rc2
        global CFG, CERTS
        _cfg, _certs = CFG, CERTS
        CFG = os.path.join(td, "nope", "config.xml")
        CERTS = os.path.join(td, "nope", "*.fullchain.pem")
        o2 = scan(os.path.join(td, "st2.json"))
        assert o2["ok"] is False and _rc(o2) == 2, o2
        assert "NOT_SEEN:syncthing_config" in o2["errors"], o2
        assert "NOT_SEEN:tls_certs" in o2["errors"], o2
        os.environ["SYNCTHING_TLS_HONEST_V1"] = "0"
        assert _rc(o2) == 0  # 롤백
        os.environ.pop("SYNCTHING_TLS_HONEST_V1")
        CFG, CERTS = _cfg, _certs
        os.environ["TIMER_SYNCTHING_SCAN"] = "0"
        os.environ["TIMER_TLS_AUDIT"] = "0"
        st = os.path.join(td, "st.json")
        o = scan(st)
        assert o.get("syncthing") == "off" and o.get("tls") == "off", o
        os.environ.pop("TIMER_SYNCTHING_SCAN"); os.environ.pop("TIMER_TLS_AUDIT")
        print("SELFTEST OK conflicts=2 days_left=%d bucket=14 rollback=off" % dl)
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    _out = scan()
    print(json.dumps(_out, ensure_ascii=False))
    raise SystemExit(_rc(_out))
