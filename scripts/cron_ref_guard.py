#!/usr/bin/env python3
"""cron_ref_guard.py — 아카이브로 옮기기 전에 '실제 참조 경로'로 판정한다.

261217-02(이름만 보던 1세대) → 261218-10021(실참조 경로 판정)

  python3 cron_ref_guard.py <경로>                 # 참조/보호 대상이면 rc=0, 아니면 rc=1
  python3 cron_ref_guard.py --quiet <경로>         # 출력 없이 rc 만
  python3 cron_ref_guard.py --json <경로>          # 판정 결과 JSON
  python3 cron_ref_guard.py --list                 # 수집한 실제 참조 경로 목록
  python3 cron_ref_guard.py --check-broken [경로]  # 끊긴 참조 한 줄 보고(없으면 rc=0, 있으면 rc=4)

무엇을 참조로 보는가(모두 실제 절대경로로 정규화)
  1) 살아 있는 허메스 크론 잡(~/.hermes/cron/jobs.json)의 script·pre_script·
     monitor_script·command 등 실행 경로 필드  (비활성 enabled=false·paused·completed 제외)
  2) ~/.hermes/scripts 와 ~/.hermes/services/runtime 현역 코드가 문자열·import 로
     가리키는 경로(실행에 쓰는 .py/.sh/데이터 경로)
  3) 스킬 문서(~/.hermes/skills·공유/스킬의 .md)와 크론 잡 지시문
     (prompt·instruction 등)이 가리키는 경로 (2026-12-18-meta-improve-1639:
     스킬이 정본으로 가리키는 공유/improvement_scan.py 를 못 봐 아카이브로
     옮겨진 사고 재발 방지)
  4) 보호 예외: knowledge/textbooks, scripts/knowledge_base/youtube_*
판정: 이름 낱말 부분매칭이 아니라 실제 경로 일치 또는 대상 디렉터리 하위에
      참조 경로가 포함되는지로 본다.
시험용 환경변수(기본 동작 안 바뀜): CRON_REF_GUARD_JOBS, CRON_REF_GUARD_CODE_DIRS
"""
import argparse
import glob
import json
import os
import re
import sys
from functools import lru_cache

H = os.path.realpath(os.path.expanduser("~/.hermes"))
HOME = os.path.realpath(os.path.expanduser("~"))
SCRIPTDIR = os.path.join(H, "scripts")
JOBS = [os.path.join(H, "cron", "jobs.json"),
        os.path.join(H, "resources", "cron", "jobs.json")]
CODE_DIRS = [os.path.join(H, "scripts"), os.path.join(H, "services", "runtime")]
SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
DOC_DIRS = [os.path.join(H, "skills"), os.path.join(SHARE, "스킬")]
JOB_TEXT_FIELDS = ("prompt", "instruction", "instructions", "description", "task")
JOB_PATH_FIELDS = ("script", "pre_script", "monitor_script", "command", "cmd",
                   "run_script", "entry_script", "entrypoint")
PROTECT_PATTERNS = [
    re.compile(r"(?:^|/)knowledge/textbooks(?:/|$)"),
    re.compile(r"(?:^|/)scripts/knowledge_base/youtube_[^/]*(?:/|$)"),
]
SKIP_DIR_NAMES = {"__pycache__", ".git", "node_modules", "venvs", ".venv",
                  "_archive", "archive", "backups", "archive_bak",
                  "dashboard_bak_archive", "backups_muse2"}
SKIP_NAME_PARTS = (".bak", ".before_", ".orig", ".old")
CODE_EXTS = (".py", ".sh", ".service", ".timer")

PATH_TOKEN = re.compile(
    r"(?:~|\$HOME|\$\{HOME\})/[A-Za-z0-9_.\-\uac00-\ud7a3/]*"
    r"|/(?:home|mnt|tmp|opt|srv|var|etc|usr/local)/[A-Za-z0-9_.\-\uac00-\ud7a3/]*")
REL_TOKEN = re.compile(
    r"""["']((?:\.{0,2}/)?(?:scripts|knowledge|services|skills|profiles|archive|"""
    r"""config|runtime|data|resources|libs|tools|hermes)[A-Za-z0-9_./\uac00-\ud7a3-]*)["']""")
BASE_TOKEN = re.compile(r"""["']([A-Za-z0-9_][A-Za-z0-9_.-]{0,80}\.(?:py|sh))["']""")
ANY_PYSH = re.compile(r"[A-Za-z0-9_./-]{1,120}\.(?:py|sh)")
IMPORT_TOKEN = re.compile(
    r"^\s*(?:from\s+([A-Za-z_][A-Za-z0-9_]*)\s+import|import\s+([A-Za-z_][A-Za-z0-9_]*))",
    re.M)


@lru_cache(maxsize=200000)
def _norm(p, base=None):
    p = str(p or "").strip().strip("\"'")
    if not p:
        return ""
    p = os.path.expandvars(os.path.expanduser(p))
    if not os.path.isabs(p):
        p = os.path.join(base or HOME, p)
    try:
        return os.path.realpath(p)
    except Exception:
        return os.path.normpath(p)


def is_protected_path(p):
    return any(rx.search(p.rstrip("/")) for rx in PROTECT_PATTERNS)


def protected_roots():
    """실제 디스크에 있는 보호 경로의 기준 자리들."""
    out = set()
    for cand in [os.path.join(H, "knowledge", "textbooks")]:
        out.add(_norm(cand))
    for pat in (os.path.join(H, "profiles", "*", "knowledge", "textbooks"),
                os.path.join(H, "scripts", "knowledge_base", "youtube_*")):
        for g in glob.glob(pat):
            out.add(_norm(g))
    return out


def _extra_paths(env_name):
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return []
    return [x for x in re.split(re.escape(os.pathsep) + r"|[,;]", raw) if x.strip()]


def job_files():
    files = list(JOBS)
    for p in _extra_paths("CRON_REF_GUARD_JOBS"):
        files.append(os.path.expanduser(p))
    return files


def code_dirs():
    dirs = list(CODE_DIRS)
    for p in _extra_paths("CRON_REF_GUARD_CODE_DIRS"):
        dirs.append(os.path.expanduser(p))
    return dirs


def doc_dirs():
    dirs = list(DOC_DIRS)
    for p in _extra_paths("CRON_REF_GUARD_DOC_DIRS"):
        dirs.append(os.path.expanduser(p))
    return dirs


SHARE_TOKEN = re.compile(r"(?:공유|share)/([A-Za-z0-9_.\-/가-힣]+\.(?:py|sh|json|md))")


def _text_refs(text, src, add):
    """문서·지시문 글에서 실제 경로 참조를 뽑는다(있는 파일만 basename 인정)."""
    for m in PATH_TOKEN.finditer(text):
        tok = m.group(0).rstrip(".")
        if tok in ("~", "~/", "$HOME", "$HOME/", "${HOME}", "${HOME}/"):
            continue
        add(_norm(tok), src)
    for m in SHARE_TOKEN.finditer(text):
        add(_norm(os.path.join(SHARE, m.group(1))), src)
    for m in ANY_PYSH.finditer(text):
        tok = m.group(0).strip("./")
        if "/" in tok:
            continue
        for base in (SHARE, SCRIPTDIR):
            c = _norm(tok, base)
            if os.path.exists(c):
                add(c, src)


def _is_live_job(j):
    if not isinstance(j, dict):
        return False
    if j.get("enabled") is False:
        return False
    if str(j.get("enabled")).strip().lower() in ("false", "0", "no", "off"):
        return False
    state = str(j.get("state") or "").strip().lower()
    if state in ("paused", "completed", "disabled", "done"):
        return False
    return True


def _resolve_job_token(tok, workdir):
    """크론 실행 필드의 한 토큰을 실제 경로 후보로 바꾼다."""
    tok = str(tok or "").strip().strip("\"'")
    if not tok:
        return []
    tok = os.path.expandvars(os.path.expanduser(tok))
    if os.path.isabs(tok):
        return [_norm(tok)]
    # 상대 이름/경로: workdir → scripts → ~/.hermes 순에서 실제 있는 곳을 고른다.
    cands = []
    if workdir:
        cands.append(_norm(tok, workdir))
    cands.append(_norm(tok, SCRIPTDIR))
    cands.append(_norm(tok, H))
    cands.append(_norm(tok, HOME))
    for c in cands:
        if os.path.exists(c):
            return [c]
    return [cands[0]] if cands else []


def _job_field_tokens(val):
    if isinstance(val, (list, tuple)):
        for v in val:
            for t in _job_field_tokens(v):
                yield t
        return
    if isinstance(val, dict):
        for v in val.values():
            for t in _job_field_tokens(v):
                yield t
        return
    s = str(val or "").strip()
    if not s:
        return
    if not re.search(r"\s", s):
        yield s
        return
    found = False
    for m in re.finditer(r"""(?:~|\$HOME|\$\{HOME\})?/[^\s"']+|[A-Za-z0-9_.-]+\.(?:py|sh)""", s):
        found = True
        yield m.group(0)
    if not found:
        yield s


def collect_cron_refs():
    """{실제경로: [출처...]} — 살아 있는 크론의 실행 경로."""
    refs = {}

    def add(p, why):
        if p:
            refs.setdefault(p, set()).add(why)

    for jp in job_files():
        try:
            with open(jp, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        jobs = data.get("jobs") if isinstance(data, dict) else data
        if isinstance(jobs, dict):
            jobs = list(jobs.values())
        if not isinstance(jobs, list):
            continue
        for j in jobs:
            if not _is_live_job(j):
                continue
            jid = str(j.get("id") or j.get("name") or "job")[:40]
            wd = j.get("workdir") or ""
            if wd:
                wd = _norm(wd)
            for fld in JOB_PATH_FIELDS:
                val = j.get(fld)
                if not val:
                    continue
                for tok in _job_field_tokens(val):
                    for p in _resolve_job_token(tok, wd):
                        add(p, "cron:%s:%s" % (fld, jid))
            for fld in JOB_TEXT_FIELDS:
                val = j.get(fld)
                if isinstance(val, str) and val:
                    _text_refs(val, "cron-text:%s:%s" % (fld, jid), add)
    return refs


def collect_doc_refs():
    """{실제경로: [출처...]} — 스킬 문서(.md)가 가리키는 경로."""
    refs = {}

    def add(p, why):
        if p:
            refs.setdefault(p, set()).add(why)

    seen = set()
    for root in doc_dirs():
        root = os.path.realpath(os.path.expanduser(root))
        if not os.path.isdir(root):
            continue
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs
                       if d not in SKIP_DIR_NAMES and not d.startswith(".")]
            for fn in files:
                if not fn.endswith(".md"):
                    continue
                if any(x in fn for x in SKIP_NAME_PARTS):
                    continue
                fp = os.path.join(dirpath, fn)
                rp = os.path.realpath(fp)
                if rp in seen:
                    continue
                seen.add(rp)
                try:
                    if os.path.getsize(fp) > 512 * 1024:
                        continue
                    with open(fp, encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except Exception:
                    continue
                src = "doc:" + (os.path.relpath(rp, SHARE)
                                if rp.startswith(SHARE + os.sep) else rp)
                _text_refs(text, src, add)
    return refs


def _iter_code_files():
    seen = set()
    for root in code_dirs():
        root = os.path.realpath(os.path.expanduser(root))
        if not os.path.isdir(root):
            continue
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs
                       if d not in SKIP_DIR_NAMES and not d.startswith(".")]
            for fn in files:
                if not fn.endswith(CODE_EXTS):
                    continue
                if any(x in fn for x in SKIP_NAME_PARTS):
                    continue
                fp = os.path.join(dirpath, fn)
                rp = os.path.realpath(fp)
                if rp in seen:
                    continue
                seen.add(rp)
                try:
                    if os.path.getsize(fp) > 2 * 1024 * 1024:
                        continue
                except Exception:
                    continue
                yield fp, rp


def collect_code_refs():
    """{실제경로: [출처...]} — 현역 코드가 참조하는 경로·import."""
    refs = {}

    def add(p, why):
        if p:
            refs.setdefault(p, set()).add(why)

    for fp, rp in _iter_code_files():
        try:
            with open(fp, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception:
            continue
        src = "code:" + os.path.relpath(rp, H) if rp.startswith(H + os.sep) else "code:" + rp
        fdir = os.path.dirname(rp)
        for m in PATH_TOKEN.finditer(text):
            tok = m.group(0).rstrip(".")
            if tok in ("~", "~/", "$HOME", "$HOME/", "${HOME}", "${HOME}/"):
                continue
            add(_norm(tok), src)
        for rx in (REL_TOKEN, BASE_TOKEN):
            for m in rx.finditer(text):
                tok = m.group(1).strip()
                if not tok or tok.startswith("/") or tok.startswith("~") or tok.startswith("$"):
                    continue
                cands = []
                if "/" in tok or tok.startswith("."):
                    cands = [_norm(tok, fdir), _norm(tok, SCRIPTDIR), _norm(tok, H)]
                else:
                    cands = [_norm(tok, fdir), _norm(tok, SCRIPTDIR)]
                hit = [c for c in cands if os.path.exists(c)]
                if not hit and "/" in tok:
                    hit = [cands[0]]
                for c in hit:
                    add(c, src)
        if fp.endswith(".py") or fp.endswith(".sh"):
            for m in ANY_PYSH.finditer(text):
                tok = m.group(0).strip("./")
                if tok.endswith((".py", ".sh")):
                    cands = []
                    if "/" in tok:
                        cands = [_norm(tok, fdir), _norm(tok, SCRIPTDIR), _norm(tok, H)]
                    else:
                        cands = [_norm(tok, fdir), _norm(tok, SCRIPTDIR)]
                    for c in cands:
                        if os.path.exists(c):
                            add(c, src)
        if fp.endswith(".py"):
            for m in IMPORT_TOKEN.finditer(text):
                mod = m.group(1) or m.group(2)
                if not mod:
                    continue
                for base in (fdir, SCRIPTDIR):
                    c = _norm(mod.replace(".", os.sep) + ".py", base)
                    if os.path.exists(c):
                        add(c, src + "#import")
    return refs


class Index:
    def __init__(self):
        self.cron = collect_cron_refs()
        self.code = collect_code_refs()
        self.doc = collect_doc_refs()
        self.protect = protected_roots()
        self.merged = {}
        for p, s in list(self.cron.items()) + list(self.code.items()) + list(self.doc.items()):
            self.merged.setdefault(p, set()).update(s)

    def evaluate(self, target):
        T = _norm(target)
        hits = []

        def add(why, p):
            item = (why, p)
            if item not in hits:
                hits.append(item)

        if is_protected_path(T):
            add("보호경로 규칙", T)
        for P in self.protect:
            if is_protected_path(P) and (P == T or P.startswith(T.rstrip("/") + "/")
                                         or T.startswith(P.rstrip("/") + "/")):
                add("보호경로", P)
        prefix = T.rstrip("/") + "/"
        for R, srcs in self.merged.items():
            if R == T or R.startswith(prefix):
                for s in sorted(srcs):
                    add(s, R)
        # 대상이 디렉터리면 그 안에 보호경로 모양의 파일이 있는지 직접 확인
        if os.path.isdir(T) and not any(w.startswith("보호경로") for w, _ in hits):
            scanned = 0
            stop = False
            for dirpath, dirs, files in os.walk(T, followlinks=False):
                for n in list(dirs) + list(files):
                    p = os.path.join(dirpath, n)
                    if is_protected_path(p):
                        add("보호경로 규칙", p)
                        stop = True
                        break
                    scanned += 1
                    if scanned > 20000:
                        stop = True
                        break
                if stop:
                    break
        return T, hits

    def check_broken(self, moved_src=None):
        broken = []
        checked = 0
        moved = _norm(moved_src) if moved_src else ""
        for R, srcs in self.cron.items():
            checked += 1
            if not os.path.exists(R):
                broken.append("%s (cron %s)" % (R, ",".join(sorted(srcs))[:60]))
        for P in self.protect:
            if not is_protected_path(P):
                continue
            checked += 1
            if not os.path.exists(P):
                broken.append("%s (보호경로 없음)" % P)
        # 보호 규칙에 맞는 youtube_* 가 하나도 없으면 끊긴 것으로 본다
        ydir = os.path.join(H, "scripts", "knowledge_base")
        if os.path.isdir(ydir):
            checked += 1
            if not glob.glob(os.path.join(ydir, "youtube_*")):
                broken.append("%s/youtube_* (보호경로 없음)" % ydir)
        if moved:
            for R, srcs in self.merged.items():
                if (R == moved or R.startswith(moved.rstrip("/") + "/")) and not os.path.exists(R):
                    broken.append("%s (%s, 이동 후 없음)" % (R, ",".join(sorted(srcs))[:60]))
        return checked, broken


def _print_list(idx):
    rows = []
    for p, srcs in idx.cron.items():
        rows.append((p, "cron", ",".join(sorted(srcs))))
    for p, srcs in idx.code.items():
        rows.append((p, "code", ",".join(sorted(srcs))))
    for p in idx.protect:
        rows.append((p, "protect", "보호경로"))
    seen = set()
    for p, kind, why in sorted(rows):
        if p in seen:
            continue
        seen.add(p)
        print("%-6s %s\t%s" % (kind, p, why))


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("path", nargs="?")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check-broken", nargs="?", const="", default=None,
                    metavar="MOVED_SRC")
    a = ap.parse_args()

    idx = Index()
    if a.list:
        _print_list(idx)
        return 0
    if a.check_broken is not None:
        checked, broken = idx.check_broken(a.check_broken or None)
        if broken:
            print("REF_CHECK: 끊긴 참조 %d개 — %s (점검 %d)" % (len(broken), " ; ".join(broken[:5]), checked))
            return 4
        print("REF_CHECK: 끊긴 참조 없음 (크론·보호 경로 %d개 점검)" % checked)
        return 0
    if not a.path:
        ap.print_help()
        return 2

    T, hits = idx.evaluate(a.path)
    hit = bool(hits)
    if a.json:
        print(json.dumps({"file": T, "referenced": hit,
                          "verdict": "참조·보호 대상 — 옮기면 안 됨" if hit else "참조 없음",
                          "hits": [{"why": w, "path": p} for w, p in hits[:20]],
                          "cron_refs": len(idx.cron), "code_refs": len(idx.code),
                          "protect_roots": len(idx.protect)},
                         ensure_ascii=False, indent=1))
    elif not a.quiet:
        print(json.dumps({"file": T, "referenced": hit,
                          "verdict": ("참조·보호 대상 — 옮기면 안 됨" if hit
                                      else "참조 없음"),
                          "hits": [{"why": w, "path": p} for w, p in hits[:10]]},
                         ensure_ascii=False, indent=1))
    return 0 if hit else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
