#!/usr/bin/env python3
"""hermes_secrets — 비밀값을 읽는 유일한 입구.

2026-12-13 피클4 (구조 제안 5번): 스크립트 31개가 `~/.hermes/registry/secrets/*.secret`
를 각자 열어 읽고 있었다. 그 길이 있으면 언젠가 로그에 찍히고, 어느 값이 진짜인지도
갈라진다(실제로 봇 토큰이 두 곳에 다른 값으로 둘 다 살아 있었다).

이 모듈만 비밀 파일을 연다. 정본은 canonical_loader 가 정한 자리이고,
옛 경로(registry)는 정본을 가리키는 링크로만 남긴다. 값은 절대 출력하지 않는다.
"""
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

try:
    from canonical_loader import load_secret as _load_secret  # 정본 경로 강제 로더
except Exception:  # 로더를 못 읽는 환경에서도 일은 계속돼야 한다
    _load_secret = None

REGISTRY = Path.home() / ".hermes" / "registry" / "secrets"


def read(name: str) -> str:
    """비밀값 하나를 문자열로 돌려준다(끝 공백 제거). 없으면 RuntimeError."""
    name = str(name).strip()
    if _load_secret is not None:
        try:
            return _load_secret(name).strip()
        except Exception:
            pass
    p = REGISTRY / f"{name}.secret"
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError(f"비밀값을 읽지 못했습니다: {name}") from exc


def path(name: str) -> Path:
    """값이 아니라 파일 자리만 필요할 때(권한·존재 확인 등)."""
    p = REGISTRY / f"{name}.secret"
    return p


def bridge_token() -> str:
    """피클 브리지 공용 토큰 — 정본은 ~/.hermes/.env 한 곳뿐이다.

    2026-12-16 키링2 (티켓 261216-78): 같은 토큰이 .env 와
    runtime/config/services/pickle_bridge.env 두 곳에 '서로 다른 값'으로
    살아 있어서, 12-15 12:49 에 한쪽만 갈리자 접근과 자동근무가 함께 죽었다.
    이제 이 함수만 .env 를 읽는다. 토큰을 바꿀 때는 .env 한 줄만 고치면 되고
    코드는 손대지 않는다. 못 읽으면 조용히 빈 문자열이 아니라 RuntimeError 를 낸다.
    """
    v = os.environ.get("PICKLE_BRIDGE_TOKEN", "").strip()
    if v:
        return v
    env = Path.home() / ".hermes" / ".env"
    try:
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("PICKLE_BRIDGE_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError as exc:
        raise RuntimeError(f"브리지 토큰을 읽지 못했습니다: {env}") from exc
    raise RuntimeError(f"브리지 토큰이 비어 있습니다: {env} 의 PICKLE_BRIDGE_TOKEN")


def masked(value: str, keep: int = 4) -> str:
    """로그에 남길 때 쓰는 가림판. 앞 keep 글자만 남긴다."""
    v = str(value or "")
    if len(v) <= keep:
        return "*" * len(v)
    return v[:keep] + "*" * (len(v) - keep)


def read_text(relative: str) -> str:
    """secrets 폴더 안의 파일 하나를 통째로 읽는다(여러 토큰이 든 yaml 등).
    값은 절대 출력하지 말 것 — 이 함수도 유일한 입구를 지키기 위해 여기 있다."""
    base = Path.home() / ".hermes" / "resources" / "secrets"
    target = (base / relative).resolve()
    if base.resolve() not in target.parents and target.parent != base.resolve():
        raise RuntimeError(f"secrets 밖은 읽지 않습니다: {relative}")
    return target.read_text(encoding="utf-8")


# ══════════════════════════════════════════════════════════════════════════════
# 270102 SEC① (피클4): 출력 직전 마스킹 헬퍼 · 비밀 보관 권한 점검 · 로그 노출 스캔
#   - mask_secrets(): 옵트인(호출자가 명시적으로 부를 때만) · SECRETS_MASK_V1=0 → 원문 그대로(1초 롤백)
#   - audit_secret_permissions(): 읽기 전용. 파일 내용은 절대 읽어서 내보내지 않고 존재·모드만 집계
#   - scan_log_exposure(): 읽기 전용. logs/ 최근 표본에서 비밀값 패턴 '건수'만 집계(값 비출력)
# ══════════════════════════════════════════════════════════════════════════════
import gzip as _gzip
import json as _json
import re as _re
import time as _time


def mask_secrets_enabled(env=None):
    """SECRETS_MASK_V1=0 이면 마스킹 비활성(롤백). 기본 1(활성)."""
    _env = env if env is not None else os.environ
    return str(_env.get("SECRETS_MASK_V1", "1")).strip() != "0"


def _keep_prefix_token(s, n=2):
    return (s[:n] + "***") if s else ""


_MASK_RULES = (
    ("google_api_key", _re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), lambda m: _keep_prefix_token(m.group(0), 4)),
    ("openai_key", _re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), lambda m: _keep_prefix_token(m.group(0), 3)),
    ("github_token", _re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"), lambda m: _keep_prefix_token(m.group(0), 4)),
    ("github_pat", _re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"), lambda m: _keep_prefix_token(m.group(0), 4)),
    ("slack_token", _re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"), lambda m: _keep_prefix_token(m.group(0), 4)),
    ("pickle_bridge_token", _re.compile(r"\bpk_[A-Za-z0-9]{12,}\b"), lambda m: _keep_prefix_token(m.group(0), 3)),
    ("aws_access_key", _re.compile(r"\bAKIA[0-9A-Z]{16}\b"), lambda m: _keep_prefix_token(m.group(0), 4)),
    ("telegram_bot_token", _re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b"), lambda m: _keep_prefix_token(m.group(0), 2)),
    ("jwt", _re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"), lambda m: "eyJ***"),
    ("bearer_header", _re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{12,}"), lambda m: m.group(0)[:7] + "***"),
    ("secret_assignment", _re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passwd|pwd)(\s*[=:]\s*)([\"']?)[A-Za-z0-9._\-]{8,}"),
     lambda m: m.group(1) + m.group(2) + m.group(3) + "***"),
)

_KNOWN_SECRET_CACHE = {"at": 0.0, "values": ()}


def _known_secret_values(max_age_sec=60.0):
    """마스킹 대조용 실제 비밀값 목록(메모리 안에서만 쓴다 — 밖으로 절대 내보내지 않음)."""
    now = _time.time()
    if _KNOWN_SECRET_CACHE["values"] and (now - _KNOWN_SECRET_CACHE["at"]) < max_age_sec:
        return _KNOWN_SECRET_CACHE["values"]
    vals = set()
    for k, v in os.environ.items():
        ku = str(k).upper()
        if any(t in ku for t in ("TOKEN", "KEY", "SECRET", "PASSWORD")) and len(str(v).strip()) >= 12:
            vals.add(str(v).strip())
    roots = [Path.home() / ".hermes" / "registry" / "secrets",
             Path.home() / ".hermes" / "resources" / "secrets",
             Path.home() / ".hermes" / "bridge_keys"]
    for root in roots:
        try:
            for p in root.rglob("*"):
                try:
                    if p.is_symlink() or not p.is_file():
                        continue
                    if p.suffix not in (".secret", ".key"):
                        continue
                    if p.stat().st_size > 65536:
                        continue
                    v = p.read_text(encoding="utf-8", errors="ignore").strip()
                    if len(v) >= 8:
                        vals.add(v)
                except OSError:
                    continue
        except OSError:
            continue
    ordered = tuple(sorted(vals, key=len, reverse=True))
    _KNOWN_SECRET_CACHE["at"] = now
    _KNOWN_SECRET_CACHE["values"] = ordered
    return ordered


def mask_secrets(obj, extra_values=None):
    """출력·로그 직전에 비밀값을 가리는 옵트인 헬퍼.

    - 문자열·dict·list·tuple 을 받아 같은 모양으로 가린 사본을 돌려준다.
    - 알려진 비밀값(비밀 파일·환경변수) + API 키·JWT·Bearer·텔레그램 토큰·key=value 모양을 가린다.
    - SECRETS_MASK_V1=0 이면 아무것도 바꾸지 않고 원문을 그대로 돌려준다(1초 롤백).
    """
    if not mask_secrets_enabled():
        return obj
    known = list(_known_secret_values())
    if extra_values:
        known.extend(str(v) for v in extra_values if v and len(str(v)) >= 6)
    known = sorted(set(known), key=len, reverse=True)

    def _mask_str(s):
        out = s
        for v in known:
            if v and v in out:
                out = out.replace(v, _keep_prefix_token(v, 2))
        for _name, rx, fn in _MASK_RULES:
            out = rx.sub(fn, out)
        return out

    def _walk(o):
        if isinstance(o, str):
            return _mask_str(o)
        if isinstance(o, dict):
            return {k: _walk(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_walk(v) for v in o]
        if isinstance(o, tuple):
            return tuple(_walk(v) for v in o)
        return o

    return _walk(obj)


def _secret_value_paths():
    """비밀값이 담긴 파일 후보(내용은 읽지 않고 존재·모드만 본다)."""
    home = Path.home()
    out = []
    roots = [home / ".hermes" / "registry" / "secrets",
             home / ".hermes" / "resources" / "secrets",
             home / ".hermes" / "bridge_keys"]
    for root in roots:
        try:
            for p in root.rglob("*"):
                try:
                    if p.is_symlink() or not p.is_file():
                        continue
                    if p.suffix in (".sh", ".py", ".md"):
                        continue
                    out.append(p)
                except OSError:
                    continue
        except OSError:
            continue
    for p in (home / ".hermes" / ".env", home / ".hermes" / "auth.json",
              home / ".hermes" / "bridge_agent_keys.json", home / ".hermes" / "config.yaml",
              home / ".codex" / "auth.json"):
        if p.is_file() and not p.is_symlink():
            out.append(p)
    return sorted(set(out))


def _secret_dir_paths():
    home = Path.home()
    return [d for d in (home / ".hermes" / "registry" / "secrets",
                        home / ".hermes" / "resources" / "secrets",
                        home / ".hermes" / "resources" / "secrets" / "telegram",
                        home / ".hermes" / "resources" / "secrets" / "auth",
                        home / ".hermes" / "bridge_keys") if d.is_dir()]


def audit_secret_permissions():
    """비밀값 보관 위치·파일 모드 실측(읽기 전용 · 내용은 절대 읽지 않음).

    - 값 파일: 0600 권장. 그룹/기타 권한이 하나라도 있으면 too_open.
    - 디렉터리: 0700 권장(775는 목록만 보이고 값 파일은 600이면 내용은 안 열림).
    - 코드 파일 hermes_secrets.py: 값 없음. 664의 그룹 쓰기만 별도 표시(권장 644/640).
    """
    def _mode(p):
        return oct(p.stat().st_mode & 0o777)

    value_files = []
    modes = {}
    for p in _secret_value_paths():
        try:
            m = _mode(p)
        except OSError:
            continue
        modes[m] = modes.get(m, 0) + 1
        value_files.append({"path": str(p), "mode": m, "too_open": bool(int(m, 8) & 0o077)})
    too_open = [x for x in value_files if x["too_open"]]

    dirs = []
    for d in _secret_dir_paths():
        try:
            m = _mode(d)
        except OSError:
            continue
        dirs.append({"path": str(d), "mode": m, "too_open": bool(int(m, 8) & 0o077)})

    code = []
    try:
        me = Path(__file__).resolve()
        m = _mode(me)
        code.append({"path": str(me), "mode": m, "recommended": "644",
                     "group_or_other_writable": bool(int(m, 8) & 0o022)})
    except OSError:
        pass

    recs = []
    if too_open:
        recs.append("값 파일 %d개가 그룹/기타에 열려 있음 → chmod 600 권장" % len(too_open))
    if any(d["too_open"] for d in dirs):
        recs.append("비밀 디렉터리에 그룹/기타 권한 있음 → chmod 700 권장(값 파일 600과 함께)")
    if any(c["group_or_other_writable"] for c in code):
        recs.append("hermes_secrets.py 코드 파일이 그룹 쓰기 가능(664) → chmod 644 권장(호출자 영향 없음)")
    if not recs:
        recs.append("추가 권한 조치 없음(값 파일 모두 600)")

    return {
        "ok": True, "read_only": True, "values_read": False,
        "value_files_total": len(value_files),
        "value_file_modes": modes,
        "value_files_too_open": too_open,
        "directories": dirs,
        "code_files": code,
        "recommendations": recs,
    }


def _read_head_text(p, limit):
    try:
        if p.name.endswith(".gz"):
            with _gzip.open(p, "rt", encoding="utf-8", errors="replace") as fh:
                return fh.read(limit)
        size = p.stat().st_size
        with open(p, "rb") as fh:
            if size > limit:
                fh.seek(size - limit)  # 최근 꼬리(활성 로그는 끝이 최신)
            b = fh.read(limit)
        return b.decode("utf-8", errors="replace")
    except OSError:
        return ""


def scan_log_exposure(log_dir=None, hours=72.0, max_files=600, max_bytes=24 * 1024 * 1024,
                      per_file_bytes=2 * 1024 * 1024):
    """logs/ 최근 표본에서 비밀값 노출 패턴을 읽기 전용으로 센다(값 비출력 · 건수만 집계)."""
    root = Path(log_dir) if log_dir else (Path.home() / ".hermes" / "logs")
    now = _time.time()
    cutoff = now - float(hours) * 3600.0
    if not root.is_dir():
        return {"ok": False, "read_only": True, "error": "log_dir_unreadable",
                "log_dir": str(root), "pattern_hits": {}, "total_pattern_hits": 0,
                "known_secret_value_hits": 0, "scanned_files": 0, "scanned_bytes": 0}
    cands = []
    try:
        for p in root.iterdir():
            try:
                if not p.is_file():
                    continue
                st = p.stat()
                if st.st_mtime < cutoff:
                    continue
                cands.append((st.st_mtime, p, st.st_size))
            except OSError:
                continue
    except OSError:
        cands = []
    cands.sort(key=lambda x: x[0], reverse=True)
    known = _known_secret_values()
    pattern_hits = {name: 0 for name, _rx, _fn in _MASK_RULES}
    files_with_hits = []
    scanned_files = 0
    scanned_bytes = 0
    known_hits_total = 0
    truncated = False
    for _mt, p, _size in cands:
        if scanned_files >= int(max_files) or scanned_bytes >= int(max_bytes):
            truncated = True
            break
        limit = min(int(per_file_bytes), int(max_bytes) - scanned_bytes)
        if limit <= 0:
            truncated = True
            break
        text = _read_head_text(p, limit)
        scanned_files += 1
        scanned_bytes += len(text)
        fhits = {}
        for name, rx, _fn in _MASK_RULES:
            n = len(rx.findall(text))
            if n:
                pattern_hits[name] += n
                fhits[name] = n
        kh = 0
        for v in known:
            if v:
                c = text.count(v)
                if c:
                    kh += c
        known_hits_total += kh
        if fhits or kh:
            entry = {"file": p.name, "pattern_hits": fhits}
            if kh:
                entry["known_secret_value_hits"] = kh
            files_with_hits.append(entry)
    return {
        "ok": True, "read_only": True, "log_dir": str(root), "hours": float(hours),
        "scanned_files": scanned_files, "scanned_bytes": scanned_bytes, "truncated": truncated,
        "pattern_hits": pattern_hits,
        "total_pattern_hits": int(sum(pattern_hits.values())),
        "known_secret_value_hits": int(known_hits_total),
        "files_with_hits": files_with_hits,
        "note": "값은 출력하지 않고 패턴별 건수만 집계",
    }


def _main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "--audit-perms" in args:
        print(_json.dumps(audit_secret_permissions(), ensure_ascii=False, indent=2))
        return 0
    if "--scan-logs" in args:
        hours = 72.0
        if "--hours" in args:
            try:
                hours = float(args[args.index("--hours") + 1])
            except (IndexError, ValueError):
                pass
        print(_json.dumps(scan_log_exposure(hours=hours), ensure_ascii=False, indent=2))
        return 0
    print("usage: hermes_secrets.py [--audit-perms] [--scan-logs [--hours N]]")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
