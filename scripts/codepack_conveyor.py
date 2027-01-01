#!/usr/bin/env python3
"""코드팩 무인 컨베이어 벨트 — 코덱스_함(단일 택배함)의 CODEPACK ZIP 자동 검사·도장 (261228).

한 건 흐름(0토큰·로컬·stdlib만):
  0) .txt 봉투    : 이름에 CODEPACK 이 있고 첫 3줄이 REQ_ID:/BASE_SHA:/KIND: 인 .txt 문서는
                    cloud_envelope_receipt 봉투 규칙으로만 1줄 영수증 기록(가짜 GO 0:
                    BASE_SHA: UNVERIFIED → WAIT(base_sha_unverified), 유효 hex base_sha → RECEIVED).
  1) 후보 판별    : 이름에 CODEPACK 포함 또는 ZIP 안에 manifest/SUM 파일 존재
  2) 안전 압축해제: 임시폴더에만 — 경로이탈(..)·절대경로·중복·비정규·용량/비율 상한 검사
  3) 해시 확인    : SHA256SUMS(.txt) 줄별 대조(전 파일 커버리지 포함),
                    없으면 manifest.json "files" 해시 대조, 둘 다 없으면 REJECTED(hash_manifest_missing)
  4) 정적 시험    : .py compile(실행 0) · .sh bash -n · .json json.loads · .js/.mjs node --check
  5) 얇은 호출    : intake_contract.inspect_pack(참고 기록 — 판정은 1~4 기준)
  6) 도장/영수증  : 통과 READY_TO_PLUG / 실패 REJECTED(<사유>) → 1줄 원장 cloud_comm_receipts.tsv

원칙: 압축 내용 실행 0 · 라이브 덮어쓰기 0 · 삭제 0 · 네트워크 0 · 새 데몬/타이머/DB 0.
롤백: CODEPACK_CONVEYOR_V1=0 (즉시 비활성, 원장 쓰기 0) · CONVEYOR_TXT_ENVELOPE_V1=0 (.txt 봉투 수거만 끔) · CLOUD_ENVELOPE_V1=0 (원장 쓰기 0)
  261230 양방향(둘 다 기본 0=OFF): CONVEYOR_SAFE_APPLY_V1=1 (APPLY_ 안전 적용 게이트) · CONVEYOR_REPLY_V1=1 (REPLY_ 아웃박스 회신)
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import io
import json
import os
import py_compile
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as xml_etree
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cloud_envelope_receipt as CER  # 같은 폴더 정본(3줄 봉투·1줄 원장)

KST = dt.timezone(dt.timedelta(hours=9))
CONVEYOR_FLAG_ENV = "CODEPACK_CONVEYOR_V1"
BOX_ROOT = Path(os.environ.get("CONVEYOR_BOX_ROOT", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"))
DEFAULT_BOX_NAMES = ("코덱스_함",)  # 261228 단일 택배함 통일(공지): 수거는 코덱스_함 1곳만
DEFAULT_LEDGER = CER.DEFAULT_LEDGER  # ~/.hermes/state/cloud_comm_receipts.tsv (단일 원장)
TXT_FLAG_ENV = "CONVEYOR_TXT_ENVELOPE_V1"  # .txt 3줄 봉투 자동 수거 롤백 스위치
# 261229 CONVEYOR_TXT_PACK_V1: `.txt` 안에 === FILE: 이름 === … === END_FILE === (또는 FILE_BEGIN/FILE_END) 섹션과
#   SHA256SUMS.txt 를 품은 '임베디드 코드팩'(제미나이 배달 형식)을 ZIP 과 같은 기준(해시·정적검사·REVIEW_ONLY)으로
#   검증해 READY_TO_PLUG / REVIEW_ONLY_HOLD / REJECTED 영수증을 남긴다. =0 이면 옛 봉투 경로만 돈다(1초 롤백).
TXT_PACK_FLAG_ENV = "CONVEYOR_TXT_PACK_V1"
TXT_PACK_ENV_PREFIX = "CODEPACK_ENV_"  # drive_box 8.5 가 만든 별칭 사본 접두어(정본 이름으로 되돌려 req_id 계산)
_SECTION_ANY_RE = re.compile(r"^=== (.+?) ===\s*$")
_SECTION_FILE_RE = re.compile(r"^(FILE|FILE_BEGIN):\s*(.+?)\s*$")
# 제미나이 배달본은 FILE 머리말에 주석을 붙이기도 한다: `x.py (240L)` · `x.py (18942 bytes, sha256=…)`
_SECTION_NAME_ANNOT_RE = re.compile(
    r"\s*\(\s*(?:\d+\s*L|\d+\s*bytes(?:\s*,\s*sha256=[0-9a-fA-F]{64})?)\s*\)\s*$")
_PLACEHOLDER_BASE_SHA_RE = re.compile(
    r"^(?:\[\s*미\s*확\s*인\s*\]?|\(?\s*미\s*확\s*인\s*\)?|UNKNOWN|UNVERIFIED|N/?A|TBD|NONE|NULL|-+|없음|미측정|LIVE_MEASURED)$",
    re.I)
MAX_TXT = 2 * 1024 * 1024
TXT_PEEK_BYTES = 4096
SKIP_SPLIT_FLAG_ENV = "CONVEYOR_SKIP_SPLIT_V1"  # 261228 skipped 지표 분리 — 0이면 옛 한 줄(skipped만) 출력

MAX_ZIP = 2 * 1024 * 1024
MAX_MEMBER = 512 * 1024
MAX_TOTAL = 8 * 1024 * 1024
MAX_ENTRIES = 96
MAX_RATIO = 200
MAX_PER_RUN = 8

SUM_NAMES = ("SHA256SUMS.txt", "SHA256SUMS")
CANDIDATE_MARKERS = ("manifest.json", "patch_manifest.json", "pack_manifest.json", "SHA256SUMS.txt", "SHA256SUMS")
SUM_LINE_RE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
VERDICT_READY = "READY_TO_PLUG"
VERDICT_REJECTED = "REJECTED"
# 261228 CONVEYOR_REVIEW_ONLY_GUARD_V1: REVIEW_ONLY / DO NOT DEPLOY 표시 팩은 READY_TO_PLUG 대신
#   REVIEW_ONLY_HOLD 로만 기록해 배포 전제 티켓·자동 적용으로 넘어가지 않게 막는다(=0 1초 롤백).
VERDICT_REVIEW_ONLY = "REVIEW_ONLY_HOLD"
REVIEW_ONLY_FLAG_ENV = "CONVEYOR_REVIEW_ONLY_GUARD_V1"

WARN_PATTERNS = (
    ("shell_true", re.compile(r"shell\s*=\s*True")),
    ("os_system", re.compile(r"\bos\.system\s*\(")),
    ("eval_exec", re.compile(r"(?<![A-Za-z0-9_])(?:eval|exec)\s*\(")),
    ("rm_rf", re.compile(r"rm\s+-[a-zA-Z]*r[a-zA-Z]*f|rm\s+-[a-zA-Z]*f[a-zA-Z]*r")),
    ("chmod_777", re.compile(r"chmod\s+[0-7]?777")),
    ("curl_pipe_sh", re.compile(r"(?:curl|wget)[^\n|]*\|\s*(?:ba)?sh")),
)


def now_kst_iso():
    return dt.datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def is_enabled():
    """롤백 스위치: CODEPACK_CONVEYOR_V1=0 이면 즉시 비활성(원장 쓰기 0)."""
    return os.environ.get(CONVEYOR_FLAG_ENV, "1").strip() != "0"


def is_txt_envelope_enabled():
    """롤백 스위치: CONVEYOR_TXT_ENVELOPE_V1=0 이면 .txt 3줄 봉투 수거만 건너뛴다(ZIP 흐름 유지)."""
    return os.environ.get(TXT_FLAG_ENV, "1").strip() != "0"


def review_only_guard_enabled():
    """롤백 스위치: CONVEYOR_REVIEW_ONLY_GUARD_V1=0 이면 검토전용 표시 검사를 끈다(옛 동작)."""
    return os.environ.get(REVIEW_ONLY_FLAG_ENV, "1").strip() != "0"


def skip_split_enabled():
    """롤백 스위치: CONVEYOR_SKIP_SPLIT_V1=0 이면 skipped 세부 분리 없이 옛 요약 한 줄만 찍는다."""
    return os.environ.get(SKIP_SPLIT_FLAG_ENV, "1").strip() != "0"


def is_txt_pack_enabled():
    """롤백 스위치: CONVEYOR_TXT_PACK_V1=0 이면 임베디드 .txt 코드팩 자동 검증만 끈다(옛 봉투 경로 유지)."""
    return os.environ.get(TXT_PACK_FLAG_ENV, "1").strip() != "0"


G08_FLAG_ENV = "STRUCT_G08_CODEPACK_SHA_V1"  # 261230 STRUCT_AUDIT_10GAPS g08 — 기본 OFF(=0), =1 일 때만 게이트
G08_BASE_SHA_REL = {
    "work_core": "scripts/work_core.py",
    "queue_board": "scripts/queue_board.py",
    "team_bus": "scripts/team_bus.py",
    "policy_gate": "scripts/policy_gate.py",
    "server": "services/runtime/dashboard/server.py",
}


def is_g08_enabled():
    """롤백 스위치: STRUCT_G08_CODEPACK_SHA_V1 기본 OFF(=0). =1 일 때만 코드팩 봉투·BASE_SHA 표류 게이트를 돈다."""
    return os.environ.get(G08_FLAG_ENV, "0").strip() == "1"


def _g08_live_sha8_map(rels):
    """라이브 핵심 파일의 현재 sha8(앞 8자) — ~/.hermes/<relpath> 읽기 전용. 없는 파일은 생략(거짓 표류 금지)."""
    out = {}
    base = Path(os.environ.get("STRUCT_G08_LIVE_HOME", str(Path.home() / ".hermes")))
    for rel in rels:
        try:
            p = base / rel
            if p.is_file():
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:8]
        except OSError:
            continue
    return out


def _g08_envelope_gate(raw_bytes):
    """261230 STRUCT_AUDIT_10GAPS g08: 코드팩 봉투 + BASE_SHA 표류 게이트.

    OFF(기본) → None(호출부 무변경). ON → {"ok", "issues", "drifts", "blocked", "verdict", "reason"}.
    봉투 문제(BOM/CRLF/3줄 머리글/[미확인]/FILE 마커/SHA256SUMS/INSTALL README) → REJECTED,
    BASE_SHA 표류(라이브 핵심 파일 sha8 불일치) → REJECTED(g08:base_sha_drift). 가드 실패는 fail-open.
    """
    if not is_g08_enabled():
        return None
    try:
        import importlib
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        g08 = importlib.import_module("zr_modules.struct_10gaps.g08_codepack_sha_gate")
        env = {"ENV": "1", "STRUCT_10GAPS_V1": "1"}
        er = g08.verify_codepack_envelope(raw_bytes, env=env)
        issues = [str(x) for x in (er.get("issues") or [])]
        drifts = {}
        base_line_out = ""
        try:
            text = raw_bytes.decode("utf-8", errors="ignore")
            base_line = ""
            for ln in text.splitlines()[:3]:
                if ln.startswith("BASE_SHA:"):
                    base_line = ln[len("BASE_SHA:"):].strip()
                    break
            base_line_out = base_line
            raw = base_line[5:] if base_line.lower().startswith("live:") else base_line
            exp = {}
            for tok in raw.split(","):
                if "=" not in tok:
                    continue
                k, v = tok.split("=", 1)
                rel = G08_BASE_SHA_REL.get(k.strip())
                v = v.strip().lower()
                if rel and v and v != "unverified":
                    exp[rel] = v
            if exp:
                live = _g08_live_sha8_map(exp.keys())
                cmp_map = {r: s for r, s in exp.items() if r in live}
                if cmp_map:
                    dr = g08.check_base_sha_drift(cmp_map, live)
                    if not dr.get("ok"):
                        drifts = dr.get("drifts") or {}
        except Exception:
            drifts = {}
        if issues:
            return {"ok": False, "issues": issues, "drifts": drifts, "blocked": True,
                    "verdict": VERDICT_REJECTED, "reason": _clean("g08:" + ",".join(issues), 120),
                    "base_sha_line": base_line_out}
        if drifts:
            return {"ok": False, "issues": [], "drifts": drifts, "blocked": True,
                    "verdict": VERDICT_REJECTED,
                    "reason": _clean("g08:base_sha_drift:" + ",".join(sorted(drifts)[:4]), 120),
                    "base_sha_line": base_line_out}
        return {"ok": True, "issues": [], "drifts": {}, "blocked": False, "verdict": "",
                "base_sha_line": base_line_out}
    except Exception as exc:
        return {"ok": True, "issues": [], "drifts": {}, "blocked": False, "verdict": "",
                "error": type(exc).__name__}


def format_skip_part(summary):
    """skipped 총계 뒤에 붙일 세부 2항목(비코드팩 파일 / 이미 본 코드팩) 표기."""
    if not skip_split_enabled():
        return ""
    return (" skipped_non_codepack=%d skipped_seen=%d"
            % (summary.get("skipped_non_codepack", 0), summary.get("skipped_seen", 0)))


def detect_review_only(files, filename=""):
    """ZIP 안 manifest·문서에서 REVIEW_ONLY / DO NOT DEPLOY 표시를 찾는다(실행 0, 읽기만).

    반환: 발견 표시 목록(최대 3개: '<파일>:<표시>'), 없으면 [].
    261228 구조개선S(READY_DIFF): drive_box_0token_sync.sh detect_review_only 와 같은 기준 —
      ZIP 파일명 표시 · 이름에 manifest 가 든 json(대소문자 무관·review_manifest.json 포함) · '검토 전용' 한글까지 본다.
    """
    hits = []
    try:
        _m0 = re.search(r"REVIEW[\s_\-]*ONLY|DO[\s_\-]*NOT[\s_\-]*DEPLOY|검토\s*전용", str(filename or ""), re.I)
        if _m0:
            hits.append("파일명:%s" % " ".join(_m0.group(0).split()))
    except Exception:
        pass
    try:
        for name in sorted(files):
            _base = name.rsplit("/", 1)[-1].lower()
            if _base not in ("manifest.json", "patch_manifest.json", "pack_manifest.json") and "manifest" not in _base:
                continue
            blob = files.get(name)
            if not blob or len(blob) > 65536:
                continue
            try:
                obj = json.loads(blob.decode("utf-8", "ignore"))
            except Exception:
                obj = None
            if not isinstance(obj, dict):
                continue
            vals = " ".join(str(obj.get(k, "")) for k in
                            ("kind", "level", "deploy", "deploy_policy", "mode", "status",
                             "policy", "scope", "note")).upper()
            vals_n = vals.replace("-", "_")
            if ("REVIEW_ONLY" in vals_n or "DO_NOT_DEPLOY" in vals_n or "DO NOT DEPLOY" in vals
                    or str(obj.get("review_only", "")).strip().lower() in ("true", "1", "yes")):
                hits.append("%s:%s" % (name, "REVIEW_ONLY" if "REVIEW_ONLY" in vals_n else "DO_NOT_DEPLOY"))
            if len(hits) >= 3:
                break
    except Exception:
        pass
    if not hits:
        try:
            for name in sorted(files):
                low = name.lower()
                if not (low.endswith((".md", ".txt", ".rst")) or "readme" in low or "guide" in low):
                    continue
                blob = files.get(name)
                if not blob or len(blob) > 200000:
                    continue
                t = blob.decode("utf-8", "ignore").upper()
                if "REVIEW_ONLY" in t or "REVIEW-ONLY" in t or "REVIEW ONLY" in t:
                    hits.append("%s:REVIEW_ONLY" % name)
                elif "DO NOT DEPLOY" in t or "DO_NOT_DEPLOY" in t or "DO-NOT-DEPLOY" in t:
                    hits.append("%s:DO_NOT_DEPLOY" % name)
                elif "검토 전용" in t or "검토전용" in t:
                    hits.append("%s:검토전용" % name)
                if len(hits) >= 3:
                    break
        except Exception:
            pass
    return hits[:3]


class PackRejected(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = str(reason)[:120]


def _clean(value, limit=90):
    s = str(value).replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()
    return s[:limit]


def default_boxes():
    return [(n, BOX_ROOT / n) for n in DEFAULT_BOX_NAMES]


def valid_member(name):
    if not isinstance(name, str) or len(name) > 240 or not name or "\\" in name or ":" in name:
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        return False
    p = PurePosixPath(name)
    return (not p.is_absolute()) and str(p) == name and all(s not in ("", ".", "..") for s in p.parts)


def make_req_id(filename, sha):
    """REQ_ID = <ZIP줄기 정제>.<sha8>  (내용 주소라 같은 이름 새 내용은 새 줄이 된다)."""
    stem = Path(str(filename)).stem
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", stem).lstrip("._-")
    if not safe:
        safe = "pack"
    rid = "%s.%s" % (safe[:110], sha[:8])
    if not CER.REQ_ID_RE.match(rid) or ".." in rid:
        rid = "PACK_%s.%s" % (re.sub(r"[^A-Za-z0-9_-]", "_", safe)[:100] or "pack", sha[:8])
    return rid


def fingerprint(path, filename):
    """zip 지문: 2MB 이하면 내용 sha256, 초과면 (이름·크기·mtime) 지문."""
    st = os.stat(path)
    if st.st_size <= MAX_ZIP:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest(), st.st_size
    fp = "%s|%d|%d" % (filename, st.st_size, st.st_mtime_ns)
    return hashlib.sha256(fp.encode("utf-8")).hexdigest(), st.st_size


def peek_names(path):
    try:
        with zipfile.ZipFile(path) as z:
            return z.namelist()
    except Exception:
        return []


def candidate_signal(filename, names):
    """후보 신호: 이름에 CODEPACK 또는 안에 manifest/SUM 파일."""
    if "CODEPACK" in str(filename).upper():
        return "name"
    if any(m in names for m in CANDIDATE_MARKERS):
        return "marker"
    return ""


def txt_envelope_signal(filename, path):
    """`.txt` 후보 신호: 이름에 CODEPACK + 앞부분 첫 3줄이 3줄 봉투(REQ_ID:/BASE_SHA:/KIND:)."""
    if "CODEPACK" not in str(filename).upper():
        return ""
    try:
        with open(path, "rb") as fh:
            head = fh.read(TXT_PEEK_BYTES)
    except OSError:
        return ""
    text = head.decode("utf-8", "ignore").lstrip("\ufeff")
    non_empty = [ln.strip() for ln in text.splitlines() if ln.strip() != ""]
    if len(non_empty) < 3:
        return ""
    if (non_empty[0].startswith("REQ_ID:") and non_empty[1].startswith("BASE_SHA:")
            and non_empty[2].startswith("KIND:")):
        return "envelope"
    return ""

def normalize_txt_envelope_text(text):
    """BASE_SHA 자리의 자리표시자([미확인]·LIVE_MEASURED 등)를 UNVERIFIED 로 읽게 맞춘다.

    제미나이 배달본이 `BASE_SHA: [미확인]` 으로 오면 parse_envelope 가 invalid_base_sha 로 거부해
    컨베이어가 조용히 건너뛰고(원장 미기록 → 현황판 '컨베이어 차례를 기다림' 무한 대기) 됐다.
    자리표시자는 '기준 해시를 모른다'는 뜻이므로 UNVERIFIED 와 같게 취급한다(가짜 GO 는 여전히 0).
    """
    text = str(text)
    lines = text.lstrip("\ufeff").splitlines()
    non_empty = [i for i, ln in enumerate(lines) if ln.strip() != ""]
    if len(non_empty) < 3:
        return text
    i_sha = non_empty[1]
    ln = lines[i_sha].strip()
    if not ln.startswith("BASE_SHA:"):
        return text
    val = ln[len("BASE_SHA:"):].strip()
    if val == "UNVERIFIED" or CER.SHA_RE.match(val):
        return text
    if _PLACEHOLDER_BASE_SHA_RE.match(val):
        prefix = lines[i_sha].split("BASE_SHA:", 1)[0]
        lines[i_sha] = prefix + "BASE_SHA: UNVERIFIED"
        return "\n".join(lines) + "\n"
    return text


def _pack_member_bytes(s):
    """임베디드 섹션 본문 → bytes. 줄바꿈 통일 후 끝 줄바꿈을 정확히 1개로 맞춘다(제미나이 SHA256SUMS 규약)."""
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    if s == "":
        return b""
    if s.strip("\n") == "":
        return b"\n"
    return (s.rstrip("\n") + "\n").encode("utf-8")


def _clean_pack_member_name(name):
    """섹션 머리말의 파일 이름에서 길이·해시 주석(`(240L)` / `(18942 bytes, sha256=…)`)을 떼어낸다."""
    return _SECTION_NAME_ANNOT_RE.sub("", str(name or "")).strip()


TXT_SECTION_FORMATS_ENV = "CONVEYOR_TXT_SECTION_FORMATS_V1"  # 261230 새 배달 형식(==== 블록·# / ### 머리글). =0 1초 롤백
_TXT_BAR_BLOCK_RE = re.compile(r"(?m)^[ \t]*={5,}[ \t]*\n([ \t]*(?:FILE|FILE_BEGIN):[^\n]+?)[ \t]*\n[ \t]*={5,}[ \t]*$")
_TXT_HASH_SECTION_RE = re.compile(r"(?m)^[ \t]*#+[^\n]*?===+[ \t]*((?:FILE|FILE_BEGIN):[^\n=]+?)[ \t]*===+[^\n]*$")


def _normalize_txt_sections(text):
    """261230: 제미나이 .txt 코드팩의 새 섹션 머리글 2종을 표준 `=== FILE: 이름 ===` 로 맞춘다.
      ① `=====` 줄 / `FILE: 이름` / `=====` 줄   ② `# === FILE: 이름 ===` · `### 1.3 === FILE: 이름 === (...)`
    이미 표준 형식인 줄은 건드리지 않는다(읽기만)."""
    try:
        text = _TXT_BAR_BLOCK_RE.sub(lambda m: "=== %s ===" % m.group(1).strip(), text)
        text = _TXT_HASH_SECTION_RE.sub(lambda m: "=== %s ===" % m.group(1).strip(), text)
    except Exception:
        pass
    return text


def parse_txt_pack(text):
    """`.txt` 안의 코드팩 섹션(=== FILE: 이름 === … === END_FILE === / === FILE_BEGIN: 이름 === … === FILE_END: 이름 ===)을
    {"상대경로": bytes} 로 읽는다. 실행 0 · 디스크 쓰기 0(읽기만). 섹션이 없으면 {}.
    """
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    if os.environ.get(TXT_SECTION_FORMATS_ENV, "1").strip().lower() not in ("0", "false", "off", "no"):
        text = _normalize_txt_sections(text)
    files = {}
    cur = None
    buf = []
    saw = False
    for ln in text.splitlines(keepends=True):
        bare = ln[:-1] if ln.endswith("\n") else ln
        m = _SECTION_ANY_RE.match(bare)
        if m:
            inner = m.group(1).strip()
            fm = _SECTION_FILE_RE.match(inner)
            if fm:
                if cur is not None:
                    files[cur] = _pack_member_bytes("".join(buf))
                cur = _clean_pack_member_name(fm.group(2))
                buf = []
                saw = True
                continue
            if (inner.startswith("END_FILE") or inner.startswith("FILE_END")
                    or inner.startswith("REFERENCE") or inner.startswith("TEST_RECEIPT")
                    or inner.startswith("END_CODEPACK") or inner.upper().startswith("END OF CODEPACK")):
                if cur is not None:
                    files[cur] = _pack_member_bytes("".join(buf))
                    cur = None
                    buf = []
                continue
        if cur is not None:
            buf.append(ln)
    if cur is not None:
        files[cur] = _pack_member_bytes("".join(buf))
    return files if saw else {}


def read_zip_safe(path):
    """ZIP을 메모리로 안전하게 읽는다 — 압축 내용 실행 0, 디스크에 직접 풀지 않음."""
    st = os.stat(path)
    if st.st_size <= 0:
        raise PackRejected("empty_zip")
    if st.st_size > MAX_ZIP:
        raise PackRejected("archive_budget")
    blob = Path(path).read_bytes()
    if len(blob) != st.st_size or len(blob) > MAX_ZIP:
        raise PackRejected("archive_budget")
    sha = hashlib.sha256(blob).hexdigest()
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except Exception:
        raise PackRejected("bad_zip")
    files = {}
    try:
        with zf as z:
            infos = z.infolist()
            if not (1 <= len(infos) <= MAX_ENTRIES):
                raise PackRejected("entry_limit")
            total = 0
            seen = set()
            for i in infos:
                n = i.filename
                if i.orig_filename != n or not valid_member(n) or i.is_dir():
                    raise PackRejected("member_path")
                fold = n.casefold()
                if fold in seen:
                    raise PackRejected("duplicate_member")
                seen.add(fold)
                kind = stat.S_IFMT(i.external_attr >> 16)
                if kind not in (0, stat.S_IFREG):
                    raise PackRejected("nonregular_member")
                if i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise PackRejected("unsupported_member")
                if i.file_size > MAX_MEMBER or i.file_size > max(1, i.compress_size) * MAX_RATIO:
                    raise PackRejected("member_budget")
                total += i.file_size
                if total > MAX_TOTAL:
                    raise PackRejected("total_budget")
                with z.open(i) as f:
                    data = bytearray()
                    while True:
                        part = f.read(65536)
                        if not part:
                            break
                        data.extend(part)
                        if len(data) > i.file_size or len(data) > MAX_MEMBER:
                            raise PackRejected("inflated_budget")
                if len(data) != i.file_size:
                    raise PackRejected("size_mismatch")
                files[n] = bytes(data)
    except PackRejected:
        raise
    except Exception:
        raise PackRejected("bad_zip")
    return files, sha, len(blob)


def verify_hashes(files):
    """해시 확인 — SHA256SUMS(.txt) 우선, 없으면 manifest.json files 해시."""
    mname = next((n for n in SUM_NAMES if n in files), None)
    if mname is not None:
        try:
            text = files[mname].decode("utf-8")
        except UnicodeDecodeError:
            raise PackRejected("bad_member_hash_manifest")
        expected = {}
        for ln in text.splitlines():
            ln = ln.rstrip("\r")
            if not ln.strip():
                continue
            m = SUM_LINE_RE.fullmatch(ln)
            if not m:
                raise PackRejected("bad_member_hash_manifest")
            name = _clean_pack_member_name(m.group(2).strip())
            if (not valid_member(name) or name in expected or name == mname
                    or name in SUM_NAMES):
                raise PackRejected("bad_member_hash_manifest")
            expected[name] = m.group(1).lower()
        if not expected:
            raise PackRejected("bad_member_hash_manifest")
        if set(expected) != set(files) - {mname}:
            raise PackRejected("member_hash_coverage")
        for n in sorted(expected):
            if hashlib.sha256(files[n]).hexdigest() != expected[n]:
                raise PackRejected("member_hash_mismatch:" + n)
        return "sha256sums_ok"
    if "manifest.json" in files:
        try:
            ob = json.loads(files["manifest.json"].decode("utf-8"))
        except Exception:
            raise PackRejected("json_parse:manifest.json")
        fdict = ob.get("files") if isinstance(ob, dict) else None
        if isinstance(fdict, dict) and fdict:
            for n, h in fdict.items():
                if (not isinstance(n, str) or not isinstance(h, str)
                        or not HEX64_RE.match(h.lower())):
                    raise PackRejected("bad_manifest_hash")
                if n not in files:
                    raise PackRejected("manifest_member_missing:" + n)
                if hashlib.sha256(files[n]).hexdigest() != h.lower():
                    raise PackRejected("manifest_hash_mismatch:" + n)
            return "manifest_hashes_ok"
    raise PackRejected("hash_manifest_missing")


def _node_bin():
    cand = os.environ.get("CONVEYOR_NODE", "").strip()
    if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
        return cand
    w = shutil.which("node")
    if w:
        return w
    for c in (Path.home() / ".local" / "bin" / "node", Path("/home/fred9303/.local/bin/node"),
              Path("/usr/local/bin/node"), Path("/usr/bin/node")):
        if c.is_file() and os.access(str(c), os.X_OK):
            return str(c)
    return ""


def _check_js(path, rel):
    node = _node_bin()
    if not node:
        return "skipped_no_node"
    try:
        r = subprocess.run([node, "--check", str(path)], capture_output=True, text=True, timeout=15)
    except Exception:
        raise PackRejected("js_syntax_error:" + rel)
    if r.returncode == 0:
        return "ok"
    if str(rel).lower().endswith(".js"):
        # ESM 문법(export/import)은 .mjs 로 한 번 더 본다
        try:
            alt = Path(str(path) + ".mjs")
            shutil.copyfile(path, alt)
            r2 = subprocess.run([node, "--check", str(alt)], capture_output=True, text=True, timeout=15)
            if r2.returncode == 0:
                return "ok_esm"
        except Exception:
            pass
    raise PackRejected("js_syntax:" + rel)


def write_extracted(files, root):
    rootp = Path(root)
    out = {}
    for rel, data in files.items():
        p = rootp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        out[rel] = p
    return out


def static_checks(files, paths):
    """정적 시험 — 실행 0. 반환 (카운트 dict, 경고 리스트). 실패 시 PackRejected."""
    counts = {"py": 0, "sh": 0, "json": 0, "js": 0}
    warnings = []
    for rel in sorted(files):
        low = rel.lower()
        data = files[rel]
        if low.endswith(".py"):
            counts["py"] += 1
            try:
                compile(data.decode("utf-8"), rel, "exec")
            except (SyntaxError, ValueError, UnicodeDecodeError):
                raise PackRejected("py_syntax:" + rel)
        elif low.endswith(".sh"):
            counts["sh"] += 1
            try:
                r = subprocess.run(["bash", "-n", str(paths[rel])],
                                   capture_output=True, text=True, timeout=15)
            except subprocess.TimeoutExpired:
                raise PackRejected("sh_syntax_timeout:" + rel)
            except Exception:
                raise PackRejected("sh_syntax_error:" + rel)
            if r.returncode != 0:
                raise PackRejected("sh_syntax:" + rel)
        elif low.endswith(".json"):
            counts["json"] += 1
            try:
                json.loads(data.decode("utf-8"))
            except Exception:
                raise PackRejected("json_parse:" + rel)
        elif low.endswith((".js", ".mjs")):
            counts["js"] += 1
            _check_js(paths[rel], rel)
        if low.endswith((".py", ".sh", ".js", ".mjs")):
            txt = data.decode("utf-8", "ignore")
            for tag, rx in WARN_PATTERNS:
                if len(warnings) < 12 and rx.search(txt):
                    warnings.append("%s:%s" % (rel, tag))
    return counts, warnings


def intake_probe(filename, blob, sha):
    """기존 정본 intake_contract.inspect_pack 얇은 호출 — 참고 기록용(판정엔 안 씀)."""
    try:
        import intake_contract as IC
    except Exception as e:
        return "SKIP(intake_contract %s)" % type(e).__name__
    try:
        dec = IC.inspect_pack(filename=filename, blob=blob, expected_sha256=sha,
                              scope=None, current_targets={}, queue_view=None,
                              enabled=True, budget_seconds=1.0)
        return _clean("%s(%s)" % (dec.status, str(dec.reason or "")[:60]), 120)
    except Exception as e:
        return "ERROR(%s)" % type(e).__name__


def evaluate(path, filename=None, box=""):
    """ZIP 1건 판정 → 결과 dict(verdict READY_TO_PLUG | REJECTED, reason 등)."""
    path = Path(path)
    filename = filename or path.name
    try:
        sha, size = fingerprint(path, filename)
    except OSError:
        sha, size = "", 0
    res = {
        "zip": filename, "box": box, "path": str(path), "verdict": VERDICT_REJECTED,
        "reason": "", "sha256": sha, "size": size,
        "req_id": make_req_id(filename, sha) if sha else "",
        "files": 0, "checked": {"py": 0, "sh": 0, "json": 0, "js": 0},
        "warnings": [], "hash_check": "", "intake": "", "checked_at": now_kst_iso(),
    }
    tmpdir = None
    try:
        if size <= 0:
            res["reason"] = "empty_zip"
            return res
        if size > MAX_ZIP:
            res["reason"] = "archive_budget"
            return res
        files, sha2, size2 = read_zip_safe(path)
        res["sha256"] = sha2
        res["size"] = size2
        res["files"] = len(files)
        res["req_id"] = make_req_id(filename, sha2)
        if review_only_guard_enabled():
            _ro_hits = detect_review_only(files, filename)
            if _ro_hits:
                res["verdict"] = VERDICT_REVIEW_ONLY
                res["review_only"] = True
                res["review_only_hits"] = _ro_hits
                res["reason"] = _clean("review_only:" + ",".join(_ro_hits), 120)
                return res
        blob = path.read_bytes()
        try:
            res["hash_check"] = verify_hashes(files)
            tmpdir = tempfile.mkdtemp(prefix="codepack_conveyor_")
            paths = write_extracted(files, tmpdir)
            counts, warnings = static_checks(files, paths)
            res["checked"] = counts
            res["warnings"] = warnings
        except PackRejected as e:
            res["reason"] = _clean(e.reason)
            res["intake"] = intake_probe(filename, blob, sha2)
            return res
        res["intake"] = intake_probe(filename, blob, sha2)
        res["verdict"] = VERDICT_READY
        res["reason"] = "ok"
        return res
    except PackRejected as e:
        res["reason"] = _clean(e.reason)
        return res
    except Exception as e:
        res["reason"] = "unexpected:%s" % type(e).__name__
        return res
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)


def _eval_txt_pack_into(res, text, raw_files, filename, box):
    """임베디드 .txt 코드팩 1건을 ZIP 과 같은 기준(해시·정적검사·REVIEW_ONLY)으로 판정해 res 를 채운다."""
    res["txt_pack"] = True
    res["verdict"] = VERDICT_REJECTED
    try:
        files = {}
        seen = set()
        total = 0
        if not (1 <= len(raw_files) <= MAX_ENTRIES):
            raise PackRejected("entry_limit")
        for n, data in raw_files.items():
            if not valid_member(n):
                raise PackRejected("member_path")
            fold = n.casefold()
            if fold in seen:
                raise PackRejected("duplicate_member")
            seen.add(fold)
            if len(data) > MAX_MEMBER:
                raise PackRejected("member_budget")
            total += len(data)
            if total > MAX_TOTAL:
                raise PackRejected("total_budget")
            files[n] = data
        res["files"] = len(files)
        if review_only_guard_enabled():
            hits = detect_review_only(files, filename)
            if not hits:
                m = re.search(r"REVIEW[\s_\-]*ONLY|DO[\s_\-]*NOT[\s_\-]*DEPLOY|검토\s*전용", text[:4096], re.I)
                if m:
                    hits = ["머리말:%s" % " ".join(m.group(0).split())]
            if hits:
                res["verdict"] = VERDICT_REVIEW_ONLY
                res["review_only"] = True
                res["review_only_hits"] = hits[:3]
                res["reason"] = _clean("review_only:" + ",".join(hits[:3]), 120)
                res["receipt_status"] = "WAIT"
                res["receipt_formatted"] = CER.format_status("WAIT", res["reason"])
                return
        res["hash_check"] = verify_hashes(files)
        tmpdir = tempfile.mkdtemp(prefix="codepack_txtpack_")
        try:
            paths = write_extracted(files, tmpdir)
            counts, warnings = static_checks(files, paths)
            xml_n = 0
            for rel in sorted(files):
                if rel.lower().endswith(".xml"):
                    try:
                        xml_etree.fromstring(files[rel].decode("utf-8"))
                        xml_n += 1
                    except Exception:
                        raise PackRejected("xml_syntax:" + rel)
            if xml_n:
                counts["xml"] = xml_n
            res["checked"] = counts
            res["warnings"] = warnings
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        res["verdict"] = VERDICT_READY
        res["reason"] = "ok"
        res["receipt_status"] = VERDICT_READY
        res["receipt_formatted"] = CER.format_status(VERDICT_READY)
    except PackRejected as e:
        res["verdict"] = VERDICT_REJECTED
        res["reason"] = _clean(e.reason)
        res["receipt_status"] = "REJECTED"
        res["receipt_formatted"] = CER.format_status("REJECTED", res["reason"])


def evaluate_txt(path, filename=None, box=""):
    """`.txt` 문서 1건 판정(내용 실행 0·파일 수정 0) → 결과 dict.

    두 갈래:
      1) 임베디드 코드팩(=== FILE: … === 섹션 + SHA256SUMS.txt): ZIP 과 같은 기준으로 해시·정적검사·REVIEW_ONLY 를
         확인해 READY_TO_PLUG / REVIEW_ONLY_HOLD / REJECTED 를 낸다. req_id 는 내용 주소(stem.sha8).
      2) 3줄 봉투 문서: 가짜 GO 금지 — BASE_SHA: UNVERIFIED(또는 [미확인] 자리표시자) → WAIT(base_sha_unverified),
         유효 hex base_sha → RECEIVED. 이 갈래는 READY_TO_PLUG/APPLIED 를 절대 쓰지 않는다.
    """
    path = Path(path)
    filename = filename or path.name
    try:
        sha, size = fingerprint(path, filename)
    except OSError:
        sha, size = "", 0
    res = {
        "txt": filename, "box": box, "path": str(path), "sha256": sha, "size": size,
        "req_id": "", "kind": "", "base_sha": "", "envelope_ok": False,
        "envelope_status": "REJECTED", "reason": "", "receipt_status": "",
        "receipt_formatted": "", "checked_at": now_kst_iso(),
    }
    if size <= 0:
        res["reason"] = "empty_txt"
        return res
    if size > MAX_TXT:
        res["reason"] = "txt_budget"
        return res
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        res["reason"] = "txt_not_utf8"
        return res
    except OSError:
        res["reason"] = "txt_unreadable"
        return res
    parse_text = normalize_txt_envelope_text(text)
    parsed = CER.parse_envelope(parse_text)
    res["req_id"] = str(parsed.get("req_id") or "")
    res["kind"] = str(parsed.get("kind") or "")
    res["base_sha"] = str(parsed.get("base_sha") or "")
    res["envelope_ok"] = bool(parsed.get("ok"))
    res["envelope_status"] = str(parsed.get("status") or "")
    res["reason"] = str(parsed.get("reason") or "")
    # 261230 STRUCT_AUDIT_10GAPS g08: 코드팩 봉투·BASE_SHA 표류 게이트(기본 OFF=0 → None → 기존과 100% 동일)
    #   ON(=1)일 때만 임베디드 코드팩(txt_pack)을 봉투 규칙(FILE 마커·SHA256SUMS·INSTALL/README·BOM/CRLF)과
    #   BASE_SHA 표류로 막고, live:name=sha8 맵 봉투(기존 parse_envelope 가 invalid_base_sha 로 조용히 건너뛰던 형식)를 통과시킨다.
    try:
        _g08 = _g08_envelope_gate(path.read_bytes()) if (is_g08_enabled() and parse_txt_pack(text)) else None
    except Exception:
        _g08 = None
    if _g08 is not None:
        res["g08"] = _g08
        _canon08 = filename[len(TXT_PACK_ENV_PREFIX):] if filename.startswith(TXT_PACK_ENV_PREFIX) else filename
        if _g08.get("blocked"):
            res["envelope_ok"] = True
            res["envelope_status"] = "REJECTED"
            res["kind"] = "CODEPACK"
            res["txt_pack"] = True
            res["verdict"] = _g08.get("verdict") or VERDICT_REJECTED
            res["reason"] = _g08.get("reason") or "g08:blocked"
            if sha:
                res["req_id"] = make_req_id(_canon08, sha)
            res["receipt_status"] = "REJECTED"
            res["receipt_formatted"] = CER.format_status("REJECTED", res["reason"])
            return res
        if (not res["envelope_ok"]) and _g08.get("ok") and str(_g08.get("base_sha_line") or "").startswith("live:"):
            res["envelope_ok"] = True
            res["envelope_status"] = "WAIT"
            res["reason"] = "base_sha_live_map"
            res["base_sha"] = str(_g08.get("base_sha_line") or "")
            res["kind"] = "CODEPACK"
    if not res["envelope_ok"]:
        return res
    if res["kind"] == "CODEPACK" and is_txt_pack_enabled():
        pack_files = parse_txt_pack(text)
        if pack_files:
            canon = filename[len(TXT_PACK_ENV_PREFIX):] if filename.startswith(TXT_PACK_ENV_PREFIX) else filename
            if os.getenv("ENV") != "0" and CER.REQ_ID_RE.fullmatch(res["req_id"]) and ".." not in res["req_id"]:
                res["task_id"] = res["req_id"]
            res["req_id"] = make_req_id(canon, sha) if sha else ""
            _eval_txt_pack_into(res, text, pack_files, filename, box)
            return res
    # 가짜 GO 차단: 봉투가 유효해도 컨베이어가 자동 READY_TO_PLUG 를 찍지 않는다.
    if res["envelope_status"] == "WAIT":
        res["receipt_status"] = "WAIT"
    else:
        res["receipt_status"] = "RECEIVED"
    res["receipt_formatted"] = CER.format_status(res["receipt_status"], res["reason"])
    return res


def _task_reason(res):
    reason = res["reason"]
    if os.getenv("ENV") != "0" and res.get("task_id"):
        sha = (res.get("apply_evidence") or {}).get("official_commit", "")
        return "%s task_id=%s installed_sha=%s" % (reason, res["task_id"], sha)
    return reason


def read_ledger(ledger_path):
    rows = {}
    try:
        text = Path(ledger_path).read_text(encoding="utf-8")
    except Exception:
        return rows
    for ln in text.splitlines():
        if not ln.strip():
            continue
        parts = ln.split("\t")
        if len(parts) >= 7:
            rows[parts[1]] = {"ts": parts[0], "req_id": parts[1], "kind": parts[2],
                              "base_sha": parts[3], "status": parts[4],
                              "source": parts[5], "reason": parts[6]}
    return rows


def already_stamped(rows, req_id, sha):
    r = rows.get(req_id)
    return bool(r) and r.get("base_sha") == sha


def format_line(res, dry_run=False):
    tag = "DRYRUN " if dry_run else ""
    c = res.get("checked") or {}
    head = "%s [CONVEYOR] %s" % (res.get("checked_at") or now_kst_iso(), tag)
    if res["verdict"] == VERDICT_REVIEW_ONLY:
        return ("%sREVIEW_ONLY_HOLD %s (sha8 %s · %d파일 · 검토전용 표시 %s — 자동 배포 안 함)"
                % (head, res["zip"], (res.get("sha256") or "")[:8], res.get("files", 0),
                   ",".join(res.get("review_only_hits") or []) or "marker"))
    if res["verdict"] == VERDICT_READY:
        extra = ""
        if res.get("warnings"):
            extra = " · 경고 %d" % len(res["warnings"])
        return ("%sREADY_TO_PLUG %s (sha8 %s · %d파일 · py%d sh%d json%d js%d · 해시 %s · intake %s%s)"
                % (head, res["zip"], res["sha256"][:8], res.get("files", 0),
                   c.get("py", 0), c.get("sh", 0), c.get("json", 0), c.get("js", 0),
                   res.get("hash_check") or "-", res.get("intake") or "-", extra))
    return ("%sREJECTED(%s) %s (sha8 %s · %d파일)"
            % (head, res["reason"], res["zip"], res["sha256"][:8], res.get("files", 0)))


def format_txt_pack_line(res, dry_run=False, action=""):
    tag = "DRYRUN " if dry_run else ""
    head = "%s [CONVEYOR] %sTXT_PACK " % (res.get("checked_at") or now_kst_iso(), tag)
    c = res.get("checked") or {}
    sha8 = (res.get("sha256") or "")[:8]
    _ap = res.get("apply")
    if _ap:
        _ast = str(_ap.get("status") or "")
        if _ast == "APPLIED":
            _ts = _ap.get("tests") or []
            return ("%sAPPLIED %s (sha8 %s · 대상 %s · new_sha %s · 시험 %d/%d · 백업 %s)"
                    % (head, res.get("txt", ""), sha8, _ap.get("target") or "-",
                       (_ap.get("new_sha") or "")[:8], sum(1 for t in _ts if t.get("ok")), len(_ts),
                       "yes" if _ap.get("backup") else "-"))
        return ("%sAPPLY_%s %s (sha8 %s · 사유 %s)"
                % (head, _ast or "HOLD", res.get("txt", ""), sha8, _ap.get("reason") or ""))
    if res.get("verdict") == VERDICT_REVIEW_ONLY:
        return ("%sREVIEW_ONLY_HOLD %s (sha8 %s · %d파일 · 검토전용 표시 %s — 자동 배포 안 함)"
                % (head, res.get("txt", ""), sha8, res.get("files", 0),
                   ",".join(res.get("review_only_hits") or []) or "marker"))
    if res.get("verdict") == VERDICT_READY:
        extra = (" · 경고 %d" % len(res["warnings"])) if res.get("warnings") else ""
        return ("%sREADY_TO_PLUG %s (sha8 %s · %d파일 · py%d sh%d json%d js%d · 해시 %s%s · 원장 %s)"
                % (head, res.get("txt", ""), sha8, res.get("files", 0),
                   c.get("py", 0), c.get("sh", 0), c.get("json", 0), c.get("js", 0),
                   res.get("hash_check") or "-", extra, action or "-"))
    return ("%sREJECTED(%s) %s (sha8 %s · %d파일 · 원장 %s)"
            % (head, res.get("reason") or "", res.get("txt", ""), sha8, res.get("files", 0), action or "-"))


def format_txt_line(res, dry_run=False, action=""):
    tag = "DRYRUN " if dry_run else ""
    head = "%s [CONVEYOR] %sTXT_ENVELOPE %s %s" % (
        res.get("checked_at") or now_kst_iso(), tag,
        res.get("receipt_formatted") or res.get("receipt_status") or "SKIP",
        res.get("txt"))
    return ("%s (req_id %s · sha8 %s · base_sha %s · kind %s · 원장 %s)"
            % (head, res.get("req_id") or "-", (res.get("sha256") or "")[:8] or "-",
               res.get("base_sha") or "-", res.get("kind") or "-", action or "-"))


# ───────────────── 261230 양방향(APPLY_+REPLY_) — 둘 다 기본 0=OFF ─────────────────
# CONVEYOR_SAFE_APPLY_V1=1: 이름이 APPLY_ 로 시작하는 임베디드 .txt 코드팩만,
#   BASE_SHA == 라이브 타깃 sha256 100% 일치 · SHA256SUMS/정적검사/REVIEW_ONLY 통과 · 허용 경로(~/.hermes/scripts/ 아래 .py/.md)
#   · 위험 동작(삭제·재시작·비밀 경로·NAS 경로) 0건 일 때만 백업 → (보호핵심이면 core_lock unlock) → 원자 적용
#   → py_compile + 동봉 시험 PASS → (relock 444). 하나라도 실패하면 즉시 백업 원복.
# CONVEYOR_REPLY_V1=1: 처리 결과를 REPLY_<req_id>.json 로컬 아웃박스에 쓰고(비밀 원문 0자·IP/토큰 마스킹),
#   --dispatch-replies 가 기존 드라이브 동기화(copyto jiwoo:<파일> --drive-root-folder-id) 규격으로 올린다.
SAFE_APPLY_FLAG_ENV = "CONVEYOR_SAFE_APPLY_V1"
REPLY_FLAG_ENV = "CONVEYOR_REPLY_V1"
APPLY_NAME_PREFIX = "APPLY_"
APPLY_ALLOWED_SUFFIXES = (".py", ".md")
APPLY_LOCK_WHO = "conveyor_apply"
APPLY_TEST_TIMEOUT = 30
APPLY_MAX_TESTS = 3
APPLY_DRIVE_FOLDER_DEFAULT = "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS"  # 드라이브 코덱스_함 (drive_box 와 같은 폴더)
APPLY_DANGER_PATTERNS = (
    ("delete_rm", re.compile(r"(?<![A-Za-z0-9_])rm\s+-[A-Za-z]*(?:r[A-Za-z]*f|f[A-Za-z]*r)[A-Za-z]*\b")),
    ("delete_find", re.compile(r"\bfind\b[^\n;|&]*\s-delete\b")),
    ("delete_rmtree", re.compile(r"\bshutil\.rmtree\s*\(")),
    ("delete_os_remove", re.compile(r"\bos\.(?:remove|unlink|rmdir|truncate)\s*\(")),
    ("delete_unlink", re.compile(r"\.unlink\s*\(")),
    ("systemctl_restart", re.compile(r"\bsystemctl\s+(?:restart|stop|reload|daemon-reload|enable|disable|mask|kill)\b")),
    ("systemctl_restart2", re.compile(r"\bsystemctl\b[^\n;|&]{0,80}\brestart\b")),
    ("systemctl_restart3", re.compile(r"(?i)systemctl[^\n]{0,40}\brestart\b")),
    ("service_restart", re.compile(r"\bservice\s+\S+\s+restart\b")),
    ("os_system", re.compile(r"\bos\.system\s*\(")),
    ("shell_true", re.compile(r"\bshell\s*=\s*True\b")),
    ("curl_pipe_sh", re.compile(r"(?:curl|wget)[^\n|]*\|\s*(?:ba)?sh")),
    ("chmod_777", re.compile(r"chmod\s+[0-7]?777")),
    ("secret_dotenv", re.compile(r"(?i)(?<![A-Za-z0-9_])\.env(?![A-Za-z0-9_])")),
    ("secret_keyfile", re.compile(r"(?i)\b(?:auth\.json|bridge_agent_keys\.json|bridge_keys|protected_core_hashes\.json)\b")),
    ("secret_dir", re.compile(r"(?i)(?:\.hermes/(?:secrets|private(?:_vault)?|vault|bridge_keys)\b|/(?:secrets|private_vault|vault)/)")),
    ("nas_path", re.compile(r"/mnt/nas_10tb(?:/|\b)")),
)
_MASK_PATTERNS = (
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer <token>"),
    (re.compile(r"\b(?:pk|sk|rk)_[A-Za-z0-9_-]{8,}\b"), "<token>"),
    (re.compile(r"\bghp_[A-Za-z0-9]{16,}\b"), "<token>"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b"), "<token>"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{8,}\b"), "<token>"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{16,}\b"), "<token>"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b"), "<jwt>"),
    (re.compile(r"(?i)\b([A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|API_KEY|APIKEY)[A-Z0-9_]*)\s*[=:]\s*([^\s\"']{4,})"), r"\1=<redacted>"),
)


def safe_apply_enabled():
    """롤백 스위치: CONVEYOR_SAFE_APPLY_V1 기본 "0"(OFF). =1 일 때만 APPLY_ 팩 안전 적용 게이트를 돈다."""
    return os.environ.get(SAFE_APPLY_FLAG_ENV, "0").strip() == "1"


def reply_enabled():
    """롤백 스위치: CONVEYOR_REPLY_V1 기본 "0"(OFF). =1 일 때만 REPLY_<req_id>.json 회신을 쓴다."""
    return os.environ.get(REPLY_FLAG_ENV, "0").strip() == "1"


def is_apply_pack_name(filename):
    """정본 이름(CODEPACK_ENV_ 별칭 접두어 제거)이 APPLY_ 로 시작하는지."""
    nm = str(filename or "")
    if nm.startswith(TXT_PACK_ENV_PREFIX):
        nm = nm[len(TXT_PACK_ENV_PREFIX):]
    return nm.upper().startswith(APPLY_NAME_PREFIX)


def _apply_root():
    return Path(os.environ.get("CONVEYOR_APPLY_ROOT", str(Path.home() / ".hermes" / "scripts")))


def _apply_backup_root():
    return Path(os.environ.get("CONVEYOR_APPLY_BACKUP_DIR",
                               str(Path.home() / ".hermes" / "backups" / "conveyor_safe_apply")))


def _apply_protected_path():
    return Path(os.environ.get("CONVEYOR_APPLY_PROTECTED_JSON",
                               str(Path.home() / ".hermes" / "protected_core_hashes.json")))


def _core_lock_path():
    return Path(os.environ.get("CONVEYOR_APPLY_CORE_LOCK", str(HERE / "core_lock.py")))


def _reply_outbox_root():
    return Path(os.environ.get("CONVEYOR_REPLY_OUTBOX",
                               str(Path.home() / ".hermes" / "state" / "conveyor_reply_outbox")))


def _norm_path_str(p):
    try:
        return str(Path(str(p)).resolve())
    except Exception:
        return str(p)


def _mask_secrets(value):
    """REPLY_ JSON 에 비밀 원문 0자 — IP·토큰·키 할당을 가린다(sha256 64hex 는 건드리지 않는다)."""
    out = str(value)
    for rx, rep in _MASK_PATTERNS:
        out = rx.sub(rep, out)
    return out


def _mask_obj(obj):
    if isinstance(obj, str):
        return _mask_secrets(obj)
    if isinstance(obj, dict):
        return {k: _mask_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask_obj(v) for v in obj]
    return obj


def _secret_scan(text):
    """마스킹 후에도 남은 비밀처럼 보이는 문자열(IP·토큰) 태그 — dispatch 직전 마지막 관문."""
    hits = []
    for i, (rx, _rep) in enumerate(_MASK_PATTERNS[:8]):
        if rx.search(str(text or "")):
            hits.append("pattern%d" % i)
    return hits


def _is_bundled_test(name):
    base = str(name).rsplit("/", 1)[-1]
    return base.startswith("test_") and base.endswith(".py")


def _apply_target_error(rel):
    if not isinstance(rel, str) or not rel or len(rel) > 160 or "\\" in rel or ":" in rel:
        return "target_invalid"
    if rel.startswith("/") or ".." in PurePosixPath(rel).parts:
        return "target_path_escape"
    if not valid_member(rel):
        return "target_invalid"
    if PurePosixPath(rel).suffix.lower() not in APPLY_ALLOWED_SUFFIXES:
        return "target_suffix_not_allowed"
    low = rel.lower()
    for tok in ("secret", ".env", "protected_core", "bridge_key", "auth.json"):
        if tok in low:
            return "target_secret_path"
    return ""


def _apply_danger_hits(pack_files, target_rel=""):
    hits = []
    for name in sorted(pack_files):
        if name in SUM_NAMES:
            continue
        data = pack_files[name]
        txt = data.decode("utf-8", "ignore") if isinstance(data, (bytes, bytearray)) else str(data)
        for tag, rx in APPLY_DANGER_PATTERNS:
            if rx.search(txt) and tag not in hits:
                hits.append(tag)
    for tag, rx in APPLY_DANGER_PATTERNS:
        if rx.search(str(target_rel or "")) and tag not in hits:
            hits.append(tag)
    return hits


def _read_protected_map():
    try:
        d = json.loads(_apply_protected_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _core_lock_call(args, timeout=30):
    cl = _core_lock_path()
    if not cl.is_file():
        return {"ok": False, "error": "core_lock_missing", "_rc": -1}
    try:
        r = subprocess.run([sys.executable, str(cl)] + list(args),
                           capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        return {"ok": False, "error": type(e).__name__, "_rc": -1}
    out = {}
    try:
        lines = [x for x in (r.stdout or "").strip().splitlines() if x.strip()]
        out = json.loads(lines[-1]) if lines else {}
    except Exception:
        out = {}
    if not isinstance(out, dict):
        out = {}
    out["_rc"] = r.returncode
    return out


def _core_lock_busy(target):
    """core_lock 상태 조회 — 누가 열거나 점유 중이면 True, 확인 불가면 None."""
    st = _core_lock_call(["status", "--json"])
    if st.get("_rc") != 0:
        return None
    want = _norm_path_str(target)
    for key in ("open", "reservations"):
        for item in st.get(key) or []:
            if isinstance(item, dict) and _norm_path_str(item.get("file") or "") == want:
                return True
    return False


def _atomic_write_bytes(path, data, mode=None):
    path = Path(path)
    tmp = path.with_name(".%s.conveyor_tmp.%d" % (path.name, os.getpid()))
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    if mode is not None:
        os.chmod(tmp, mode)
    os.replace(tmp, path)


def _run_bundled_tests(pack_files, test_names, target):
    results = []
    if not test_names:
        return results
    with tempfile.TemporaryDirectory(prefix="conveyor_apply_test_") as td:
        tdp = Path(td)
        for n, data in pack_files.items():
            if n in SUM_NAMES:
                continue
            p = tdp / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["APPLY_TARGET"] = str(target)
        _pp = [str(tdp), str(_apply_root())]
        if env.get("PYTHONPATH"):
            _pp.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(_pp)
        for tn in test_names:
            try:
                r = subprocess.run([sys.executable, str(tdp / tn)], cwd=str(tdp), env=env,
                                   capture_output=True, text=True, timeout=APPLY_TEST_TIMEOUT)
                lines = (r.stderr or r.stdout or "").strip().splitlines()
                results.append({"name": tn, "rc": r.returncode, "ok": r.returncode == 0,
                                "detail": _mask_secrets(lines[-1][:160]) if lines else ""})
            except subprocess.TimeoutExpired:
                results.append({"name": tn, "rc": -9, "ok": False, "detail": "timeout"})
            except Exception as e:
                results.append({"name": tn, "rc": -1, "ok": False, "detail": type(e).__name__})
    return results


def _restore_target(target, live_bytes, mode, need_lock, safe_rid):
    """실패 시 즉시 백업 원복 → (잠금 대상이면) core_lock relock."""
    ok = False
    try:
        _atomic_write_bytes(target, live_bytes, mode)
        ok = hashlib.sha256(Path(target).read_bytes()).hexdigest() == hashlib.sha256(live_bytes).hexdigest()
    except Exception:
        ok = False
    if need_lock:
        rl = _core_lock_call(["relock", str(target), "--who", APPLY_LOCK_WHO,
                              "--why", "safe_apply rollback %s" % safe_rid])
        ok = ok and bool(rl.get("ok")) and rl.get("_rc") == 0
    return ok


def _safe_apply_txt_pack(res, text, pack_files, filename=""):
    """APPLY_ 임베디드 .txt 코드팩 안전 적용 게이트. 반환: res['apply'] dict."""
    out = {"status": "HOLD", "reason": "", "target": "", "base_sha": str(res.get("base_sha") or ""),
           "new_sha": "", "tests": [], "backup": "", "rollback_cmd": "", "locked": False}

    def done(status, reason, **kw):
        out["status"] = status
        out["reason"] = _clean(reason, 160)
        out.update(kw)
        res["apply"] = out
        if status == "APPLIED":
            res["reason"] = "ok"
            res["receipt_status"] = CER.TERMINAL_APPLIED
            res["receipt_formatted"] = CER.format_status(CER.TERMINAL_APPLIED)
            res["apply_evidence"] = {
                "req_id": str(res.get("req_id") or ""), "payload_sha": str(res.get("sha256") or ""),
                "official_commit": str(out.get("new_sha") or ""),
                "generation": "conveyor_safe_apply_v1:%s" % str(res.get("checked_at") or now_kst_iso())[:60]}
        else:
            full = _clean("apply:" + out["reason"], 120)
            res["reason"] = full
            res["receipt_status"] = "REJECTED" if status == "REJECTED" else "WAIT"
            res["receipt_formatted"] = CER.format_status(res["receipt_status"], full)
        return out

    # 0) 표준 검사(해시·정적문법·REVIEW_ONLY) 결과를 그대로 따른다 — 통과(READY)일 때만 다음 단계.
    if res.get("verdict") == VERDICT_REVIEW_ONLY:
        return done("HOLD", "review_only_hold")
    if res.get("verdict") != VERDICT_READY:
        return done("REJECTED", str(res.get("reason") or "pack_rejected"))

    try:
        parsed = CER.parse_envelope(normalize_txt_envelope_text(text or ""))
    except Exception:
        parsed = {}
    target_rel = str(parsed.get("target") or "").strip()
    out["target"] = target_rel

    # 1) TARGET 헤더·허용 경로(~/.hermes/scripts/ 아래 .py/.md)
    if not target_rel:
        return done("REJECTED", "target_missing")
    err = _apply_target_error(target_rel)
    if err:
        return done("REJECTED", err)
    root = _apply_root()
    target = root / target_rel
    try:
        Path(str(target)).resolve().relative_to(root.resolve())
    except Exception:
        return done("REJECTED", "target_path_escape")
    if os.path.islink(str(target)):
        return done("REJECTED", "target_symlink")
    if not Path(target).is_file():
        return done("HOLD", "target_missing_live")

    # 2) BASE_SHA == 현재 라이브 파일 sha256 100% 일치
    base_sha = str(res.get("base_sha") or "").strip().lower()
    if base_sha in ("", "unverified"):
        return done("HOLD", "base_sha_unverified")
    if not HEX64_RE.match(base_sha):
        return done("HOLD", "base_sha_not_full_sha256")
    if os.getenv("ASTRA_REPLY_GUARD", "1") != "0" and os.getenv("ENV") != "0":
        if str(parsed.get("base_sha") or "").strip().lower() != base_sha:
            return done("HOLD", "base_sha_envelope_drift")
    try:
        live_bytes = Path(target).read_bytes()
    except OSError:
        return done("HOLD", "target_unreadable")
    live_sha = hashlib.sha256(live_bytes).hexdigest()
    if live_sha != base_sha:
        return done("HOLD", "base_sha_mismatch", live_sha8=live_sha[:8])

    # 3) 팩 구성 — 대상 1개 + 동봉 시험(선택/필수) + SHA256SUMS.txt 만 허용
    if target_rel not in pack_files:
        return done("REJECTED", "target_file_missing_in_pack")
    test_names = []
    for n in sorted(pack_files):
        if n in SUM_NAMES or n == target_rel:
            continue
        if _is_bundled_test(n):
            test_names.append(n)
            continue
        return done("REJECTED", "unexpected_member:" + n)
    if len(test_names) > APPLY_MAX_TESTS:
        return done("REJECTED", "too_many_tests")
    if target_rel.lower().endswith(".py") and not test_names:
        return done("HOLD", "tests_required_for_py")

    # 4) 위험 동작 0건 — 삭제·재시작·비밀 경로·NAS 경로 등
    hits = _apply_danger_hits(pack_files, target_rel)
    if hits:
        return done("REJECTED", "danger:" + ",".join(hits[:4]))

    # 5) core_lock 점유 확인 — 누가 열거나 점유 중이면 HOLD
    busy = _core_lock_busy(target)
    if busy is None:
        return done("HOLD", "core_lock_status_error")
    if busy:
        return done("HOLD", "core_lock_busy")

    protected_keys = {_norm_path_str(k) for k in _read_protected_map()}
    tracked = _norm_path_str(target) in protected_keys
    mode_now = stat.S_IMODE(os.stat(target).st_mode)
    need_lock = bool(tracked or not (mode_now & 0o200))

    # 6) 백업 (원본 보존 · 삭제 0)
    ts = dt.datetime.now(KST).strftime("%Y%m%d_%H%M%S")
    safe_rid = re.sub(r"[^A-Za-z0-9._-]", "_", str(res.get("req_id") or "apply"))[:60] or "apply"
    bdir = _apply_backup_root() / ("%s_%s" % (ts, safe_rid))
    try:
        bdir.mkdir(parents=True, exist_ok=True)
        backup_p = bdir / (PurePosixPath(target_rel).name + ".orig")
        backup_p.write_bytes(live_bytes)
        os.chmod(backup_p, 0o600)
    except OSError:
        return done("HOLD", "backup_failed")
    rollback_cmd = "cp -p %s %s" % (shlex.quote(str(backup_p)), shlex.quote(str(target)))
    if need_lock:
        rollback_cmd += " && python3 %s relock %s --who manual" % (
            shlex.quote(str(_core_lock_path())), shlex.quote(str(target)))
    out["backup"] = str(backup_p)
    out["rollback_cmd"] = rollback_cmd

    # 7) 보호 핵심이면 core_lock unlock
    if need_lock:
        if not _core_lock_path().is_file():
            return done("HOLD", "core_lock_missing")
        un = _core_lock_call(["unlock", str(target), "--who", APPLY_LOCK_WHO,
                              "--why", "conveyor safe_apply %s" % safe_rid, "--minutes", "10"])
        if not (un.get("ok") and un.get("_rc") == 0):
            return done("HOLD", "core_lock_unlock_failed")
        out["locked"] = True

    # 8) 원자 적용 → 9) py_compile → 10) 동봉 시험 → 11) relock (실패 시 즉시 원복)
    write_mode = stat.S_IMODE(os.stat(target).st_mode)
    try:
        new_bytes = pack_files[target_rel]
        new_sha = hashlib.sha256(new_bytes).hexdigest()
        out["new_sha"] = new_sha
        _atomic_write_bytes(target, new_bytes, write_mode)
        ok_compile = True
        try:
            if str(target_rel).lower().endswith(".py"):
                with tempfile.NamedTemporaryFile(suffix=".pyc", delete=True) as tf:
                    py_compile.compile(str(target), cfile=tf.name, doraise=True)
        except Exception:
            ok_compile = False
        try:
            sha_ok = hashlib.sha256(Path(target).read_bytes()).hexdigest() == new_sha
        except OSError:
            sha_ok = False
        if not ok_compile or not sha_ok:
            _restore_target(target, live_bytes, write_mode, need_lock, safe_rid)
            out["rolled_back"] = True
            return done("REJECTED", "py_compile_failed" if not ok_compile else "verify_sha_failed")
        tests_res = _run_bundled_tests(pack_files, test_names, target)
        out["tests"] = tests_res
        failed = [t for t in tests_res if not t.get("ok")]
        if failed:
            _restore_target(target, live_bytes, write_mode, need_lock, safe_rid)
            out["rolled_back"] = True
            return done("REJECTED", "test_failed:" + str(failed[0].get("name", "")).rsplit("/", 1)[-1])
        if need_lock:
            rl = _core_lock_call(["relock", str(target), "--who", APPLY_LOCK_WHO,
                                  "--why", "safe_apply %s" % safe_rid])
            if not (rl.get("ok") and rl.get("_rc") == 0):
                _restore_target(target, live_bytes, write_mode, need_lock, safe_rid)
                out["rolled_back"] = True
                return done("REJECTED", "relock_failed")
        return done("APPLIED", "ok")
    except Exception as _e:
        _restore_target(target, live_bytes, write_mode, need_lock, safe_rid)
        out["rolled_back"] = True
        return done("REJECTED", "internal_error:%s" % type(_e).__name__)


def _failure_kind(reason):
    reason = str(reason or "").removeprefix("apply:")
    if reason.split(":", 1)[0] in ("base_sha_not_full_sha256", "target_missing",
            "target_file_missing_in_pack", "hash_manifest_missing", "bad_member_hash_manifest",
            "member_hash_mismatch", "unexpected_member"):
        return "format_fail"
    if reason in ("base_sha_mismatch", "base_sha_envelope_drift", "base_sha_unverified"):
        return "base_sha_hold"
    if reason in ("py_compile_failed", "verify_sha_failed", "relock_failed") or reason.startswith("test_failed:"):
        return "work_fail"
    return ""


def _confirmed_format_repeat(row, rid, digest):
    # Only immutable format errors, confirmed by receipt and local reply.
    if not (row and row.get("kind") == "CODEPACK" and row.get("req_id") == rid
            and row.get("base_sha") == digest and HEX64_RE.fullmatch(digest)
            and str(row.get("status")).split("(")[0] == "REJECTED"
            and _failure_kind(row.get("reason")) == "format_fail"
            and CER.REQ_ID_RE.fullmatch(rid) and ".." not in rid):
        return False
    box = _reply_outbox_root()
    name = "REPLY_" + rid + ".json"
    try:
        for fp in [box / name, *(box / "sent").glob("*/" + name)]:
            if fp.is_symlink() or not fp.is_file() or fp.stat().st_size > 65536:
                continue
            r = json.loads(fp.read_text(encoding="utf-8"))
            if (isinstance(r, dict) and r.get("schema") == "conveyor_reply.v1"
                    and r.get("req_id") == rid and r.get("pack_sha256") == digest
                    and r.get("status") == "REJECTED" and r.get("failure_class") == "format_fail"
                    and r.get("reason") == row["reason"].removeprefix("apply:")):
                return True
    except (OSError, ValueError):
        pass
    return False


def build_reply(res):
    """REPLY_<req_id>.json 본문 — status/base_sha/new_sha/tests/reason/rollback_cmd (+ IP·토큰 마스킹)."""
    ap = res.get("apply") or {}
    if ap:
        status = ap.get("status") or "HOLD"
        reason = ap.get("reason") or res.get("reason") or ""
        new_sha = ap.get("new_sha") or ""
        tests = ap.get("tests") or []
        rollback_cmd = ap.get("rollback_cmd") or ""
        target = ap.get("target") or ""
    else:
        v = res.get("verdict")
        status = "HOLD" if v == VERDICT_REVIEW_ONLY else ("READY_TO_PLUG" if v == VERDICT_READY else "REJECTED")
        reason = res.get("reason") or ""
        new_sha, tests, rollback_cmd, target = "", [], "", ""
    body = {
        "schema": "conveyor_reply.v1",
        "req_id": str(res.get("req_id") or ""),
        "status": status,
        "base_sha": str(res.get("base_sha") or ""),
        "new_sha": new_sha,
        "tests": tests if isinstance(tests, list) else [],
        "reason": reason,
        "rollback_cmd": rollback_cmd,
        "target": target,
        "pack_sha256": str(res.get("sha256") or ""),
        "generated_at": now_kst_iso(),
        "masked": True,
    }
    if os.getenv("ENV") != "0" and res.get("task_id"):
        body["task_id"] = res["task_id"]
    if ap and os.getenv("ASTRA_REPLY_GUARD", "1") != "0" and os.getenv("ENV") != "0":
        kind = _failure_kind(reason)
        if kind:
            body["failure_class"] = kind
        body["failure_counts"] = {k: int(k == kind) for k in ("format_fail", "work_fail")}
    return _mask_obj(body)


def write_reply(res, outbox=None):
    """REPLY_<req_id>.json 로컬 아웃박스 기록(원자적 쓰기 · 비밀 원문 0자 · IP/토큰 마스킹)."""
    if not reply_enabled():
        return ""
    rid = str(res.get("req_id") or "")
    if not rid or ".." in rid or not CER.REQ_ID_RE.match(rid):
        return ""
    box = Path(outbox) if outbox else _reply_outbox_root()
    try:
        box.mkdir(parents=True, exist_ok=True)
        fp = box / ("REPLY_%s.json" % rid)
        data = (json.dumps(build_reply(res), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        tmp = fp.with_name("." + fp.name + ".tmp.%d" % os.getpid())
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, fp)
        res["reply_file"] = str(fp)
        return str(fp)
    except Exception:
        return ""


def _reply_rclone_bin():
    cand = os.environ.get("CONVEYOR_REPLY_RCLONE", "").strip()
    if cand:
        return cand
    for c in ("/home/fred9303/.local/bin/rclone",):
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return shutil.which("rclone") or ""


def dispatch_replies(outbox=None, dry_run=False, out=print):
    """REPLY_*.json 로컬 아웃박스 → 드라이브 코덱스함 (drive_box_0token_sync.sh 의 rclone copyto 규격 그대로).
    CONVEYOR_REPLY_V1=1 일 때만 동작 · 성공 시 sent/YYYY-MM-DD/ 로 이동(삭제 0) · 비밀 흔적 있으면 blocked/ 로 격리."""
    if not reply_enabled():
        out("%s [CONVEYOR] REPLY_DISABLED %s=0" % (now_kst_iso(), REPLY_FLAG_ENV))
        return {"sent": 0, "pending": 0, "disabled": True}
    box = Path(outbox) if outbox else _reply_outbox_root()
    if not box.is_dir():
        return {"sent": 0, "pending": 0}
    files = sorted(p for p in box.glob("REPLY_*.json") if p.is_file())
    if not files:
        return {"sent": 0, "pending": 0}
    rc_bin = _reply_rclone_bin()
    remote = os.environ.get("CONVEYOR_REPLY_REMOTE", "jiwoo:").strip() or "jiwoo:"
    folder = os.environ.get("CONVEYOR_REPLY_DRIVE_FOLDER_ID", APPLY_DRIVE_FOLDER_DEFAULT).strip()
    sent, pending = 0, 0
    for fp in files:
        try:
            txt = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hits = _secret_scan(txt)
        if hits:
            bdir = box / "blocked"
            try:
                bdir.mkdir(parents=True, exist_ok=True)
                os.replace(str(fp), str(bdir / fp.name))
            except OSError:
                pass
            out("%s [CONVEYOR] REPLY_BLOCKED %s (secret_like=%s — 업로드 0)"
                % (now_kst_iso(), fp.name, ",".join(hits[:3])))
            continue
        if dry_run:
            out("%s [CONVEYOR] REPLY_DRYRUN %s -> %s%s (folder %s)"
                % (now_kst_iso(), fp.name, remote, fp.name, folder[:8]))
            pending += 1
            continue
        if not rc_bin:
            pending += 1
            continue
        try:
            r = subprocess.run([rc_bin, "copyto", str(fp), remote + fp.name,
                                "--drive-root-folder-id", folder, "--timeout", "60s"],
                               capture_output=True, text=True, timeout=75)
            ok = r.returncode == 0
            tail = (r.stderr or "").strip().splitlines()
            detail = tail[-1][:120] if (not ok and tail) else ""
        except Exception as e:
            ok, detail = False, type(e).__name__
        if ok:
            sdir = box / "sent" / dt.date.today().isoformat()
            try:
                sdir.mkdir(parents=True, exist_ok=True)
                os.replace(str(fp), str(sdir / fp.name))
            except OSError:
                pass
            sent += 1
            out("%s [CONVEYOR] REPLY_SENT %s" % (now_kst_iso(), fp.name))
        else:
            pending += 1
            out("%s [CONVEYOR] REPLY_HOLD %s (%s)" % (now_kst_iso(), fp.name, detail or "rclone_rc"))
    return {"sent": sent, "pending": pending}


def scan(boxes, ledger_path, limit=MAX_PER_RUN, dry_run=False, out=print):
    """상자 폴더들을 훑어 새 후보 ZIP을 검사·도장한다. 반환: 요약 dict."""
    if not is_enabled():
        out("%s [CONVEYOR] DISABLED %s=0" % (now_kst_iso(), CONVEYOR_FLAG_ENV))
        return {"processed": 0, "skipped": 0, "skipped_non_codepack": 0, "skipped_seen": 0,
                "disabled": True, "results": []}
    ledger_path = Path(ledger_path)
    lock_path = ledger_path.with_name(ledger_path.name + ".conveyor.lock")
    lock_fh = None
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fh = open(lock_path, "a+", encoding="utf-8")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        out("%s [CONVEYOR] BUSY (다른 실행 중) — 이번 회차 건너뜀" % now_kst_iso())
        try:
            if lock_fh is not None:
                lock_fh.close()
        except Exception:
            pass
        return {"processed": 0, "skipped": 0, "skipped_non_codepack": 0, "skipped_seen": 0,
                "busy": True, "results": []}

    processed = 0
    attempted_apply = set()
    skipped = 0
    skipped_non_codepack = 0  # 코드팩 후보가 아니어서 건너뛴 파일(상자 안 일반 zip·txt 등)
    skipped_seen = 0         # 이미 본/도장된 코드팩이라 건너뛴 파일(중복·종결·무변경)
    results = []
    deferred = False
    try:
        rows = read_ledger(ledger_path)
        for box_name, box_dir in boxes:
            bd = Path(box_dir)
            if not bd.is_dir():
                continue
            entries = [p for p in bd.iterdir() if p.is_file()]
            zips = sorted((p for p in entries if p.suffix.lower() == ".zip"),
                          key=lambda p: (p.stat().st_mtime_ns, p.name))
            for zp in zips:
                name = zp.name
                sig = candidate_signal(name, peek_names(zp))
                if not sig:
                    skipped += 1
                    skipped_non_codepack += 1
                    continue
                try:
                    sha, _size = fingerprint(zp, name)
                except OSError:
                    skipped += 1
                    skipped_seen += 1
                    continue
                rid = make_req_id(name, sha)
                if already_stamped(rows, rid, sha):
                    skipped += 1
                    skipped_seen += 1
                    continue
                if processed >= limit:
                    deferred = True
                    out("%s [CONVEYOR] DEFER (회당 상한 %d) %s" % (now_kst_iso(), limit, name))
                    break
                res = evaluate(zp, filename=name, box=box_name)
                res["candidate"] = sig
                processed += 1
                if not dry_run:
                    # 261228 REVIEW_ONLY 가드는 원장에 READY_TO_PLUG 대신 보류 WAIT(review_only:…)로만 도장한다.
                    _rcpt_st = "WAIT" if res["verdict"] == VERDICT_REVIEW_ONLY else res["verdict"]
                    rec = CER.upsert_receipt(ledger_path=ledger_path, req_id=res["req_id"],
                                             kind="CODEPACK", base_sha=res["sha256"],
                                             status=_rcpt_st, source="NAS:" + box_name,
                                             reason=res["reason"])
                    res["receipt_action"] = rec.get("action")
                results.append(res)
                out(format_line(res, dry_run=dry_run))
                rows = read_ledger(ledger_path)
            # ── .txt 3줄 봉투 문서 수거 (CONVEYOR_TXT_ENVELOPE_V1=0 으로만 끔) ──
            if not deferred and is_txt_envelope_enabled():
                txts = sorted((p for p in entries if p.suffix.lower() == ".txt"), key=lambda p: p.name)
                for tp in txts:
                    name = tp.name
                    sig = txt_envelope_signal(name, tp)
                    if not sig:
                        skipped += 1
                        skipped_non_codepack += 1
                        continue
                    res = evaluate_txt(tp, filename=name, box=box_name)
                    if not res["envelope_ok"]:
                        skipped += 1
                        skipped_non_codepack += 1
                        out("%s [CONVEYOR] TXT_SKIP(%s) %s (원장 미기록)"
                            % (now_kst_iso(), res["reason"] or "invalid_envelope", name))
                        continue
                    if res["kind"] != "CODEPACK":
                        skipped += 1
                        skipped_non_codepack += 1
                        continue
                    if res.get("txt_pack"):
                        # 261229 CONVEYOR_TXT_PACK_V1: 임베디드 .txt 코드팩 — ZIP 과 같은 내용 주소·영수증 규칙
                        rid = res["req_id"]
                        bsha = res["sha256"]
                        existing = rows.get(rid)
                        if existing and (
                                existing.get("status") == CER.TERMINAL_APPLIED
                                or (str(existing.get("base_sha", "")).lower() == bsha.lower()
                                    and existing.get("status") == res["receipt_formatted"])):
                            skipped += 1
                            skipped_seen += 1
                            continue
                        if processed >= limit:
                            deferred = True
                            out("%s [CONVEYOR] DEFER (회당 상한 %d) %s" % (now_kst_iso(), limit, name))
                            break
                        res["candidate"] = sig
                        action = "DRYRUN" if dry_run else ""
                        # 261230 CONVEYOR_SAFE_APPLY_V1(기본 0=OFF): APPLY_ 팩만 안전 적용 게이트(백업→원자적용→시험→원복/잠금)
                        if not dry_run and safe_apply_enabled() and is_apply_pack_name(name):
                            # Avoid repeating an identical attempt across boxes in this scan only.
                            if bsha and os.getenv("ASTRA_APPLY_DEDUP", "1") != "0" and os.getenv("ENV") != "0":
                                key = (rid, bsha, name)
                                if key in attempted_apply or _confirmed_format_repeat(existing, rid, bsha):
                                    skipped += 1
                                    skipped_seen += 1
                                    continue
                                attempted_apply.add(key)
                            try:
                                _atext = tp.read_text(encoding="utf-8")
                                _apack = parse_txt_pack(_atext) or {}
                                _safe_apply_txt_pack(res, _atext, _apack, name)
                            except Exception as _ae:
                                res["apply"] = {"status": "HOLD", "reason": "internal_error:%s" % type(_ae).__name__,
                                                "target": "", "base_sha": str(res.get("base_sha") or ""),
                                                "new_sha": "", "tests": [], "backup": "", "rollback_cmd": ""}
                                res["reason"] = "apply:internal_error"
                                res["receipt_status"] = "WAIT"
                                res["receipt_formatted"] = CER.format_status("WAIT", "apply:internal_error")
                        if not dry_run:
                            _apst = (res.get("apply") or {}).get("status") or ""
                            if _apst == "APPLIED":
                                _pk_st = CER.TERMINAL_APPLIED
                            elif _apst == "REJECTED":
                                _pk_st = "REJECTED"
                            elif _apst == "HOLD":
                                _pk_st = "WAIT"
                            else:
                                _pk_st = ("WAIT" if res["verdict"] == VERDICT_REVIEW_ONLY
                                          else (VERDICT_READY if res["verdict"] == VERDICT_READY else "REJECTED"))
                            rec = CER.upsert_receipt(
                                ledger_path=ledger_path, req_id=rid, kind="CODEPACK",
                                base_sha=bsha, status=_pk_st, source="NAS:" + box_name,
                                reason=_task_reason(res),
                                evidence=res.get("apply_evidence") if _apst == "APPLIED" else None)
                            action = rec.get("action") or ""
                            res["receipt_action"] = action
                            if action in ("NOOP_DUPLICATE", "NOOP_KEEP_APPLIED"):
                                skipped += 1
                                skipped_seen += 1
                                rows = read_ledger(ledger_path)
                                continue
                        processed += 1
                        results.append(res)
                        out(format_txt_pack_line(res, dry_run=dry_run, action=action))
                        if not dry_run:
                            rows = read_ledger(ledger_path)
                            # 261230 CONVEYOR_REPLY_V1(기본 0=OFF): REPLY_<req_id>.json 로컬 아웃박스 회신
                            if reply_enabled():
                                write_reply(res)
                        continue
                    rid = res["req_id"]
                    bsha = res["base_sha"]
                    existing = rows.get(rid)
                    if existing and (
                            existing.get("status") == CER.TERMINAL_APPLIED
                            or (str(existing.get("base_sha", "")).lower() == bsha.lower()
                                and existing.get("status") == res["receipt_formatted"])):
                        skipped += 1
                        skipped_seen += 1
                        continue
                    if processed >= limit:
                        deferred = True
                        out("%s [CONVEYOR] DEFER (회당 상한 %d) %s" % (now_kst_iso(), limit, name))
                        break
                    res["candidate"] = sig
                    action = "DRYRUN" if dry_run else ""
                    if not dry_run:
                        rec = CER.upsert_receipt(
                            ledger_path=ledger_path, req_id=rid, kind=res["kind"],
                            base_sha=bsha, status=res["receipt_status"],
                            source="%s:%s" % (CER.resolve_inbox_source(box_name), box_name),
                            reason=res["reason"])
                        action = rec.get("action") or ""
                        res["receipt_action"] = action
                        if action in ("NOOP_DUPLICATE", "NOOP_KEEP_APPLIED"):
                            skipped += 1
                            skipped_seen += 1
                            rows = read_ledger(ledger_path)
                            continue
                    processed += 1
                    results.append(res)
                    out(format_txt_line(res, dry_run=dry_run, action=action))
                    if not dry_run:
                        rows = read_ledger(ledger_path)
            if deferred:
                break
        return {"processed": processed, "skipped": skipped,
                "skipped_non_codepack": skipped_non_codepack, "skipped_seen": skipped_seen,
                "deferred": deferred, "results": results}
    finally:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            lock_fh.close()
        except Exception:
            pass


def status_report(ledger_path):
    rows = read_ledger(ledger_path)
    cp = [r for r in rows.values() if r.get("kind") == "CODEPACK"]
    ready = [r for r in cp if r.get("status") == VERDICT_READY]
    rej = [r for r in cp if str(r.get("status", "")).startswith("REJECTED")]
    lines = ["CONVEYOR_STATUS codepack_rows=%d ready=%d rejected=%d" % (len(cp), len(ready), len(rej))]
    if os.getenv("ASTRA_REPLY_GUARD", "1") != "0" and os.getenv("ENV") != "0":
        kinds = [_failure_kind(r.get("reason")) for r in cp
                 if str(r.get("status")).split("(")[0] in ("REJECTED", "WAIT")]
        lines.append("format_fail=%d work_fail=%d" % (kinds.count("format_fail"), kinds.count("work_fail")))
    for r in sorted(cp, key=lambda x: x.get("ts", ""))[-12:]:
        lines.append("  %s  %s  %s  %s" % (r.get("ts", ""), r.get("status", ""), r.get("req_id", ""), r.get("source", "")))
    return "\n".join(lines)


# ────────────────────────────── selftest ──────────────────────────────

def _zip_bytes(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in members.items():
            z.writestr(n, b)
    return buf.getvalue()


def _sums(members, blank=True):
    out = []
    for n, b in sorted(members.items()):
        if n in SUM_NAMES or not blank:
            continue
        out.append("%s  %s" % (hashlib.sha256(b).hexdigest(), n))
    return ("\n".join(out) + "\n").encode("utf-8")


def _pack_with_sums(members, extra_sums=None):
    m = dict(members)
    m["SHA256SUMS.txt"] = extra_sums if extra_sums is not None else _sums(m)
    return _zip_bytes(m)


def run_selftest():
    passed = 0
    failed = 0

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("[PASS] " + name)
        else:
            failed += 1
            print("[FAIL] %s :: %s" % (name, str(detail)[:300]))

    old_env = {k: os.environ.get(k) for k in (CONVEYOR_FLAG_ENV, TXT_FLAG_ENV, "CLOUD_ENVELOPE_V1",
                                               SKIP_SPLIT_FLAG_ENV)}
    try:
        os.environ.pop(CONVEYOR_FLAG_ENV, None)
        os.environ.pop(TXT_FLAG_ENV, None)
        os.environ.pop("CLOUD_ENVELOPE_V1", None)

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            good_members = {"GUIDE.md": b"# guide\n", "mod.py": b"def f():\n    return 1\n", "data.json": b'{"a": 1}\n'}
            good_zip = tdp / "CODEPACK_TEST_GOOD_v1.zip"
            good_zip.write_bytes(_pack_with_sums(good_members))
            r = evaluate(good_zip, box="테스트")
            check("pos_good_pack_ready", r["verdict"] == VERDICT_READY and r["reason"] == "ok"
                  and r["hash_check"] == "sha256sums_ok" and r["checked"]["py"] == 1
                  and r["checked"]["json"] == 1, r)
            check("pos_req_id_shape", bool(CER.REQ_ID_RE.match(r["req_id"])), r["req_id"])

            # 해시 없음
            no_hash = tdp / "CODEPACK_TEST_NOHASH_v1.zip"
            no_hash.write_bytes(_zip_bytes({"mod.py": b"x = 1\n"}))
            r = evaluate(no_hash)
            check("neg_missing_hash_manifest", r["verdict"] == VERDICT_REJECTED and r["reason"] == "hash_manifest_missing", r)

            # 해시 불일치
            bad_members = {"GUIDE.md": b"# guide\n", "mod.py": b"x = 1\n"}
            bad_sums = ("%s  GUIDE.md\n%s  mod.py\n" % (hashlib.sha256(b"# guide\n").hexdigest(), "0" * 64)).encode()
            bad_hash = tdp / "CODEPACK_TEST_BADHASH_v1.zip"
            bad_hash.write_bytes(_pack_with_sums(bad_members, extra_sums=bad_sums))
            r = evaluate(bad_hash)
            check("neg_member_hash_mismatch", r["verdict"] == VERDICT_REJECTED and r["reason"].startswith("member_hash_mismatch"), r)

            # 커버리지 누락
            cov_sums = _sums({"GUIDE.md": b"# guide\n"})
            cov = tdp / "CODEPACK_TEST_COVERAGE_v1.zip"
            cov.write_bytes(_pack_with_sums(bad_members, extra_sums=cov_sums))
            r = evaluate(cov)
            check("neg_member_hash_coverage", r["verdict"] == VERDICT_REJECTED and r["reason"] == "member_hash_coverage", r)

            # py 문법 실패
            pybad = tdp / "CODEPACK_TEST_PYSYNTAX_v1.zip"
            pybad.write_bytes(_pack_with_sums({"mod.py": b"def f(:\n    pass\n"}))
            r = evaluate(pybad)
            check("neg_py_syntax", r["verdict"] == VERDICT_REJECTED and r["reason"] == "py_syntax:mod.py", r)

            # sh 문법 실패
            shbad = tdp / "CODEPACK_TEST_SHSYNTAX_v1.zip"
            shbad.write_bytes(_pack_with_sums({"run.sh": b"if [ 1 ; then\n  echo hi\n"}))
            r = evaluate(shbad)
            check("neg_sh_syntax", r["verdict"] == VERDICT_REJECTED and r["reason"] == "sh_syntax:run.sh", r)

            # json 깨짐
            jbad = tdp / "CODEPACK_TEST_JSON_v1.zip"
            jbad.write_bytes(_pack_with_sums({"data.json": b"{not json"}))
            r = evaluate(jbad)
            check("neg_json_parse", r["verdict"] == VERDICT_REJECTED and r["reason"] == "json_parse:data.json", r)

            # js 문법 실패 (node 있을 때만)
            if _node_bin():
                jsbad = tdp / "CODEPACK_TEST_JS_v1.zip"
                jsbad.write_bytes(_pack_with_sums({"app.js": b"function ( { bad syntax\n"}))
                r = evaluate(jsbad)
                check("neg_js_syntax", r["verdict"] == VERDICT_REJECTED and r["reason"] == "js_syntax:app.js", r)

            # 경로 이탈
            zpath = tdp / "CODEPACK_TEST_TRAVERSAL_v1.zip"
            zpath.write_bytes(_pack_with_sums({"../evil.py": b"x=1\n"}))
            r = evaluate(zpath)
            check("neg_member_path", r["verdict"] == VERDICT_REJECTED and r["reason"] in ("member_path", "bad_zip"), r)

            # manifest.json 해시만 있는 팩(SUM 파일 없음)
            mm = {"a.py": b"print(1)\n"}
            man = json.dumps({"files": {"a.py": hashlib.sha256(b"print(1)\n").hexdigest()}}).encode()
            monly = tdp / "CODEPACK_TEST_MANIFEST_v1.zip"
            monly.write_bytes(_zip_bytes({"a.py": b"print(1)\n", "manifest.json": man}))
            r = evaluate(monly)
            check("pos_manifest_hash_only", r["verdict"] == VERDICT_READY and r["hash_check"] == "manifest_hashes_ok", r)

            # SHA256SUMS (확장자 없음) 도 인정
            m2 = {"a.py": b"print(2)\n"}
            m2["SHA256SUMS"] = _sums(m2)
            s2 = tdp / "CODEPACK_TEST_SUMSNOEXT_v1.zip"
            s2.write_bytes(_zip_bytes(m2))
            r = evaluate(s2)
            check("pos_sums_no_extension", r["verdict"] == VERDICT_READY and r["hash_check"] == "sha256sums_ok", r)

            # 용량 초과(member ratio) → REJECTED
            big = tdp / "CODEPACK_TEST_BIG_v1.zip"
            big.write_bytes(_pack_with_sums({"big.txt": b"\x00" * (600 * 1024)}))
            r = evaluate(big)
            check("neg_member_budget", r["verdict"] == VERDICT_REJECTED and r["reason"] in
                  ("member_budget", "total_budget", "inflated_budget"), r)

            # 깨진 ZIP
            bz = tdp / "CODEPACK_TEST_BADZIP_v1.zip"
            bz.write_bytes(b"not a zip at all")
            r = evaluate(bz)
            check("neg_bad_zip", r["verdict"] == VERDICT_REJECTED and r["reason"] == "bad_zip", r)

            # 경고 표시(판정은 통과)
            wm = {"mod.py": b"import os\nos.system('echo hi')\n"}
            wzip = tdp / "CODEPACK_TEST_WARN_v1.zip"
            wzip.write_bytes(_pack_with_sums(wm))
            r = evaluate(wzip)
            check("pos_warning_kept_ready", r["verdict"] == VERDICT_READY and any("os_system" in w for w in r["warnings"]), r)

            # ── scan: 후보 아님 스킵 / 도장 / 재실행 noop ──
            box = tdp / "제미나이_함"
            box.mkdir()
            (box / "OTHER_ASSETS.zip").write_bytes(_zip_bytes({"design.svg": b"<svg/>"}))
            (box / "CODEPACK_SCAN_GOOD_v1.zip").write_bytes(_pack_with_sums(good_members))
            ledger = tdp / "state" / "cloud_comm_receipts.tsv"
            s1 = scan([("제미나이_함", box)], ledger, out=lambda *a: None)
            txt = ledger.read_text(encoding="utf-8") if ledger.exists() else ""
            lines = [l for l in txt.splitlines() if l.strip()]
            check("scan_ready_stamped", s1["processed"] == 1 and s1["skipped"] >= 1 and len(lines) == 1
                  and "READY_TO_PLUG" in lines[0] and "NAS:제미나이_함" in lines[0], (s1, lines))
            s2run = scan([("제미나이_함", box)], ledger, out=lambda *a: None)
            lines2 = [l for l in ledger.read_text(encoding="utf-8").splitlines() if l.strip()]
            check("scan_idempotent_noop", s2run["processed"] == 0 and len(lines2) == len(lines), (s2run, lines2))
            check("skip_split_scan_non_codepack_vs_seen",
                  s1["skipped_non_codepack"] == 1 and s1["skipped_seen"] == 0
                  and s2run["skipped_non_codepack"] == 1 and s2run["skipped_seen"] == 1
                  and s2run["skipped"] == s2run["skipped_non_codepack"] + s2run["skipped_seen"], (s1, s2run))
            os.environ[SKIP_SPLIT_FLAG_ENV] = "0"
            part_off = format_skip_part({"skipped_non_codepack": 3, "skipped_seen": 2})
            split_off = skip_split_enabled()
            os.environ.pop(SKIP_SPLIT_FLAG_ENV, None)
            check("skip_split_rollback_flag",
                  part_off == "" and split_off is False
                  and format_skip_part({"skipped_non_codepack": 3, "skipped_seen": 2})
                  == " skipped_non_codepack=3 skipped_seen=2", part_off)

            # dry-run 은 원장을 만들지 않는다
            ledger_dry = tdp / "state2" / "cloud_comm_receipts.tsv"
            box2 = tdp / "box2"
            box2.mkdir()
            (box2 / "CODEPACK_DRY_v1.zip").write_bytes(_pack_with_sums(good_members))
            sd = scan([("box2", box2)], ledger_dry, dry_run=True, out=lambda *a: None)
            check("scan_dry_run_no_write", sd["processed"] == 1 and not ledger_dry.exists(), sd)

            # 롤백 스위치 CODEPACK_CONVEYOR_V1=0
            os.environ[CONVEYOR_FLAG_ENV] = "0"
            sr = scan([("box2", box2)], ledger_dry, out=lambda *a: None)
            off = is_enabled()
            os.environ.pop(CONVEYOR_FLAG_ENV, None)
            check("rollback_flag_off", sr.get("disabled") is True and sr["processed"] == 0 and not ledger_dry.exists() and not off, sr)

            # CLOUD_ENVELOPE_V1=0 → 원장 쓰기 0
            os.environ["CLOUD_ENVELOPE_V1"] = "0"
            se = scan([("box2", box2)], ledger_dry, out=lambda *a: None)
            os.environ.pop("CLOUD_ENVELOPE_V1", None)
            check("envelope_flag_off_no_ledger", se["processed"] == 1 and not ledger_dry.exists(), se)

            # REJECTED 팩도 원장에 남고 재실행 noop
            box3 = tdp / "box3"
            box3.mkdir()
            (box3 / "CODEPACK_BAD_v1.zip").write_bytes(_zip_bytes({"mod.py": b"x=1\n"}))
            ledger3 = tdp / "state3" / "cloud_comm_receipts.tsv"
            sb = scan([("box3", box3)], ledger3, out=lambda *a: None)
            l3 = [l for l in ledger3.read_text(encoding="utf-8").splitlines() if l.strip()]
            sb2 = scan([("box3", box3)], ledger3, out=lambda *a: None)
            check("scan_rejected_receipt_once", sb["processed"] == 1 and len(l3) == 1
                  and "REJECTED(hash_manifest_missing)" in l3[0] and sb2["processed"] == 0, (l3, sb2))

            # req_id 정제 (한글·괄호 파일명)
            weird = make_req_id("코드팩 (최종) v2!.zip", "ab" * 32)
            check("req_id_sanitized", bool(CER.REQ_ID_RE.match(weird)) and ".." not in weird, weird)

            # 같은 이름 새 내용 → 새 줄 (내용 주소)
            box4 = tdp / "box4"
            box4.mkdir()
            ledger4 = tdp / "state4" / "cloud_comm_receipts.tsv"
            (box4 / "CODEPACK_REUSE_v1.zip").write_bytes(_pack_with_sums({"a.py": b"print(1)\n"}))
            scan([("box4", box4)], ledger4, out=lambda *a: None)
            (box4 / "CODEPACK_REUSE_v1.zip").write_bytes(_pack_with_sums({"a.py": b"print(2)\n"}))
            sr4 = scan([("box4", box4)], ledger4, out=lambda *a: None)
            l4 = [l for l in ledger4.read_text(encoding="utf-8").splitlines() if l.strip()]
            check("content_addressed_new_row", sr4["processed"] == 1 and len(l4) == 2, l4)

            # ── .txt 3줄 봉투 자동 수거 (CONVEYOR_TXT_ENVELOPE_V1) ──
            def _txt_env(req_id, base_sha, kind="CODEPACK", body="# doc\n"):
                return "\ufeffREQ_ID: %s\nBASE_SHA: %s\nKIND: %s\n\n%s" % (req_id, base_sha, kind, body)

            box5 = tdp / "총괄_함"
            box5.mkdir()
            ledger5 = tdp / "state5" / "cloud_comm_receipts.tsv"
            (box5 / "CODEPACK_TXT_WAIT_v1.txt").write_text(
                _txt_env("REQ_TXT_WAIT_20261228", "UNVERIFIED"), encoding="utf-8")
            (box5 / "CODEPACK_TXT_GO_v1.txt").write_text(
                _txt_env("REQ_TXT_GO_20261228", "ab" * 32), encoding="utf-8")
            (box5 / "CODEPACK_TXT_BROKEN_v1.txt").write_text(
                "REQ_ID: bad id!!\nBASE_SHA: UNVERIFIED\nKIND: CODEPACK\n", encoding="utf-8")
            (box5 / "CODEPACK_TXT_NOHDR_v1.txt").write_text(
                "CODEPACK_5MAPS-like doc without envelope\n", encoding="utf-8")
            (box5 / "CODEPACK_TXT_ASK_v1.txt").write_text(
                _txt_env("REQ_TXT_ASK_20261228", "UNVERIFIED", kind="ASK"), encoding="utf-8")
            (box5 / "PLAIN_NOTES.txt").write_text("just notes\n", encoding="utf-8")
            st5 = scan([("총괄_함", box5)], ledger5, out=lambda *a: None)
            l5 = [l for l in ledger5.read_text(encoding="utf-8").splitlines() if l.strip()] if ledger5.exists() else []
            wait_rows = [l for l in l5 if "REQ_TXT_WAIT_20261228" in l]
            go_rows = [l for l in l5 if "REQ_TXT_GO_20261228" in l]
            check("txt_envelope_wait_recorded",
                  st5["processed"] == 2 and len(l5) == 2 and len(wait_rows) == 1
                  and "\tUNVERIFIED\tWAIT(base_sha_unverified)\t" in wait_rows[0]
                  and "READY_TO_PLUG" not in wait_rows[0], (st5, l5))
            check("txt_envelope_fake_go_blocked",
                  len(go_rows) == 1 and "\tRECEIVED\t" in go_rows[0]
                  and "READY_TO_PLUG" not in go_rows[0] and "APPLIED" not in go_rows[0], go_rows)
            check("txt_envelope_invalid_not_recorded",
                  not any("bad id" in l or "NOHDR" in l or "ASK" in l or "PLAIN" in l for l in l5), l5)
            check("txt_envelope_ledger_source",
                  "UNKNOWN:총괄_함" in wait_rows[0] and "UNKNOWN:총괄_함" in go_rows[0], (wait_rows, go_rows))

            # 같은 문서 재스캔 → 중복 skip(원장 그대로)
            st5b = scan([("총괄_함", box5)], ledger5, out=lambda *a: None)
            l5b = [l for l in ledger5.read_text(encoding="utf-8").splitlines() if l.strip()]
            check("txt_envelope_duplicate_skipped",
                  st5b["processed"] == 0 and l5b == l5, (st5b, l5b))
            check("skip_split_txt_non_codepack_vs_seen",
                  st5["skipped_non_codepack"] == 4 and st5["skipped_seen"] == 0
                  and st5b["skipped_non_codepack"] == 4 and st5b["skipped_seen"] == 2
                  and st5["skipped"] == st5["skipped_non_codepack"] + st5["skipped_seen"], (st5, st5b))

            # 롤백 CONVEYOR_TXT_ENVELOPE_V1=0 → .txt 봉투만 끄고 ZIP 은 계속 동작
            box6 = tdp / "box6"
            box6.mkdir()
            ledger6 = tdp / "state6" / "cloud_comm_receipts.tsv"
            (box6 / "CODEPACK_TXT_OFF_v1.txt").write_text(
                _txt_env("REQ_TXT_OFF_20261228", "UNVERIFIED"), encoding="utf-8")
            (box6 / "CODEPACK_ZIP_ON_v1.zip").write_bytes(_pack_with_sums(good_members))
            os.environ[TXT_FLAG_ENV] = "0"
            s6 = scan([("box6", box6)], ledger6, out=lambda *a: None)
            off_txt = is_txt_envelope_enabled()
            os.environ.pop(TXT_FLAG_ENV, None)
            l6 = [l for l in ledger6.read_text(encoding="utf-8").splitlines() if l.strip()] if ledger6.exists() else []
            check("txt_envelope_rollback_flag_off",
                  off_txt is False and s6["processed"] == 1 and len(l6) == 1
                  and "CODEPACK_ZIP_ON_v1" in l6[0] and "REQ_TXT_OFF_20261228" not in l6[0]
                  and "READY_TO_PLUG" in l6[0], (l6, s6))
            s6b = scan([("box6", box6)], ledger6, out=lambda *a: None)
            l6b = [l for l in ledger6.read_text(encoding="utf-8").splitlines() if l.strip()]
            check("txt_envelope_reenable_records",
                  s6b["processed"] == 1 and len(l6b) == 2
                  and any("REQ_TXT_OFF_20261228" in l and "WAIT(base_sha_unverified)" in l for l in l6b)
                  and not any("READY_TO_PLUG" in l and "REQ_TXT_OFF_20261228" in l for l in l6b), l6b)

            # dry-run 은 .txt 도 원장을 만들지 않는다
            box7 = tdp / "box7"
            box7.mkdir()
            ledger7 = tdp / "state7" / "cloud_comm_receipts.tsv"
            (box7 / "CODEPACK_TXT_DRY_v1.txt").write_text(
                _txt_env("REQ_TXT_DRY_20261228", "UNVERIFIED"), encoding="utf-8")
            s7 = scan([("box7", box7)], ledger7, dry_run=True, out=lambda *a: None)
            check("txt_envelope_dry_run_no_write", s7["processed"] == 1 and not ledger7.exists(), s7)

            # CLOUD_ENVELOPE_V1=0 → .txt 원장 쓰기 0
            os.environ["CLOUD_ENVELOPE_V1"] = "0"
            s8 = scan([("box7", box7)], ledger7, out=lambda *a: None)
            os.environ.pop("CLOUD_ENVELOPE_V1", None)
            check("txt_envelope_cloud_flag_off_no_ledger", s8["processed"] == 1 and not ledger7.exists(), s8)

        print("\nSELFTEST_SUMMARY: pass=%d fail=%d rc=%d" % (passed, failed, 0 if failed == 0 else 1))
        return 0 if failed == 0 else 1
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def main(argv=None):
    ap = argparse.ArgumentParser(description="코드팩 무인 컨베이어 벨트 (0토큰 컨베이어)")
    ap.add_argument("--run", action="store_true", help="상자 폴더 스캔 → 검사 → 도장/영수증")
    ap.add_argument("--dry-run", action="store_true", help="원장 쓰지 않고 판정만 출력")
    ap.add_argument("--zip", type=str, help="ZIP 1건만 검사(원장 쓰기 없음)")
    ap.add_argument("--txt", type=str, help=".txt 3줄 봉투 문서 1건만 판정(원장 쓰기 없음)")
    ap.add_argument("--box", action="append", default=[], help="추가 상자 폴더 (name=path 또는 path)")
    ap.add_argument("--ledger", type=str, default=str(DEFAULT_LEDGER))
    ap.add_argument("--limit", type=int, default=MAX_PER_RUN)
    ap.add_argument("--status", action="store_true", help="원장의 CODEPACK 도장 현황")
    ap.add_argument("--dispatch-replies", action="store_true",
                    help="REPLY_*.json 로컬 아웃박스 → 드라이브 코덱스함 copyto (CONVEYOR_REPLY_V1=1 일 때만)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--neon-promote-check", type=str,
                    help="Neon R3 단일 승격 컨베이어 판정(PROMOTED|REJECTED_WITH_EVIDENCE|HOLD_GENUINE)")
    args = ap.parse_args(argv)

    if args.selftest:
        return run_selftest()
    if getattr(args, "neon_promote_check", None):
        _nres = evaluate_txt(args.neon_promote_check)
        _ntxt = Path(args.neon_promote_check).read_text(encoding="utf-8", errors="ignore")
        _npk = parse_txt_pack(_ntxt) or {}
        _ndec = neon_promote_or_reject(_nres, _ntxt, _npk, Path(args.neon_promote_check).name)
        print(json.dumps(_ndec, ensure_ascii=False))
        return 0 if _ndec.get("decision") == "PROMOTED" else (2 if _ndec.get("decision") == "HOLD_GENUINE" else 1)
    if args.dispatch_replies:
        dispatch_replies()
        return 0
    if args.status:
        print(status_report(args.ledger))
        return 0
    if args.zip:
        res = evaluate(args.zip)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["verdict"] == VERDICT_READY else 1
    if args.txt:
        res = evaluate_txt(args.txt)
        print(json.dumps(res, ensure_ascii=False))
        ok_txt = res["envelope_ok"] and res["kind"] == "CODEPACK"
        if res.get("txt_pack") and res.get("verdict") != VERDICT_READY:
            ok_txt = False
        return 0 if ok_txt else 1
    if args.run:
        boxes = []
        if args.box:
            for b in args.box:
                if "=" in b:
                    n, p = b.split("=", 1)
                else:
                    n, p = Path(b).name, b
                boxes.append((n, Path(p)))
        else:
            boxes = default_boxes()
        summary = scan(boxes, args.ledger, limit=args.limit, dry_run=args.dry_run)
        if (summary.get("processed", 0) == 0 and not summary.get("disabled")
                and not summary.get("busy")):
            # 무인 회차 관측용 1줄 심박(new 0) — drive_box 로그에서 훅이 돈 것을 확인할 수 있게
            print("%s [CONVEYOR] OK new=0 skipped=%d%s" % (now_kst_iso(), summary.get("skipped", 0),
                                                          format_skip_part(summary)))
        elif (summary.get("processed", 0) > 0 and not summary.get("disabled")
                and not summary.get("busy") and skip_split_enabled()):
            print("%s [CONVEYOR] DONE new=%d skipped=%d%s" % (now_kst_iso(), summary.get("processed", 0),
                                                             summary.get("skipped", 0), format_skip_part(summary)))
        return 0
    ap.print_help()
    return 0




# ══════════════════ 261231 GEMINI NEON ARCH R3: 단일 승격 컨베이어 ══════════════════
#   검토 보관 56.6%(82/145) 병목 해체:
#   실행 -> SHA/계약/오답 자동 검증 -> PROMOTED(직결 승격) | REJECTED_WITH_EVIDENCE(근거 포함 정직 반려) | HOLD_GENUINE(진짜 검토 보관)
#   1초 롤백: NEON_ARCH_R3=0 또는 NEON_R3_CONVEYOR=0 또는 ENV=0 (delete=0).
NEON_NO_TOUCH_FILES = frozenset({
    "core_lock.py",
    "control_plane_v1.py",
    "llm_pipeline_v1.py",
    "llm_proxy.py",
    "v02_usage_context.py",
    "qa_ratchet_guards.py",
})


def neon_conveyor_enabled():
    """롤백 스위치: NEON_ARCH_R3=0 또는 NEON_R3_CONVEYOR=0 또는 ENV=0 이면 기존 경로로 즉시 복귀."""
    if os.environ.get("ENV", "").strip() == "0":
        return False
    if os.environ.get("NEON_ARCH_R3", "1").strip() == "0":
        return False
    if os.environ.get("NEON_R3_CONVEYOR", "1").strip() == "0":
        return False
    return True


def _neon_is_no_touch(rel_path):
    base = Path(str(rel_path or "")).name
    return base in NEON_NO_TOUCH_FILES


def _neon_syntax_check_py(code_bytes):
    try:
        compile(code_bytes.decode("utf-8"), "<neon_conveyor_check>", "exec")
        return True, ""
    except Exception as exc:
        return False, "%s: %s" % (type(exc).__name__, str(exc)[:120])


def neon_promote_or_reject(res, text="", pack_files=None, filename="", live_root=None):
    """단일 승격 컨베이어 판정기(PROMOTED | REJECTED_WITH_EVIDENCE | HOLD_GENUINE).

    기존 HOLD 남발(SHA 미일치·문법 오류·위험 패턴·무접촉 침범을 모두 검토 보관으로 적체)을 해체해
    확정 결함은 구조화 근거(evidence)와 함께 즉시 정직 반려하고,
    SHA·계약·문법·안전 경계를 모두 통과한 팩은 직결 승격(PROMOTED)한다.
    """
    pack_files = dict(pack_files or {})
    if not neon_conveyor_enabled():
        return {"decision": "LEGACY_BYPASS", "rollback": True, "evidence": {"reason": "NEON_R3_CONVEYOR=0"}}

    def _mk(decision, rule_id, detail, expected="", actual="", remediation=""):
        return {
            "decision": decision,
            "rule_id": rule_id,
            "detail": _clean(detail, 160),
            "evidence": {
                "rule_id": rule_id,
                "expected": str(expected)[:120],
                "actual": str(actual)[:120],
                "remediation": str(remediation)[:160],
                "filename": str(filename or ""),
                "req_id": str((res or {}).get("req_id") or ""),
            },
        }

    # 1) 진짜 검토 보관(HOLD_GENUINE): 명시적 REVIEW_ONLY 표시 또는 core_lock 점유 중
    if (res or {}).get("verdict") == VERDICT_REVIEW_ONLY:
        return _mk("HOLD_GENUINE", "explicit_review_only",
                   "명시적 REVIEW_ONLY/검토전용 표시 팩 — 사람 승인 대기",
                   expected="DEPLOYABLE", actual="REVIEW_ONLY_HOLD",
                   remediation="승인 후 REVIEW_ONLY 표식을 제거해 재제출")

    if (res or {}).get("verdict") not in (VERDICT_READY, "READY_TO_PLUG"):
        return _mk("REJECTED_WITH_EVIDENCE", "envelope_or_hash_invalid",
                   str((res or {}).get("reason") or "pack_rejected"),
                   expected="READY_TO_PLUG", actual=str((res or {}).get("verdict") or "REJECTED"),
                   remediation="3줄 봉투(REQ_ID/BASE_SHA/KIND)와 SHA256SUMS.txt 정합성 수정")

    # 2) 무접촉 구역(아스트라 담당) 침범 검사 -> 즉시 정직 반려
    target_rel = str((res or {}).get("target") or "").strip()
    if not target_rel and text:
        m_t = re.search(r"^TARGET:\s*(\S+)", text, re.M)
        if m_t:
            target_rel = m_t.group(1).strip()
    all_touched = list(pack_files.keys()) + ([target_rel] if target_rel else [])
    for tp in all_touched:
        if _neon_is_no_touch(tp):
            return _mk("REJECTED_WITH_EVIDENCE", "no_touch_zone",
                       "무접촉 구역(아스트라 담당) 수정 시도 차단: %s" % tp,
                       expected="outside_no_touch_zone", actual=tp,
                       remediation="무접촉 파일을 패치 대상에서 제외")

    # 3) BASE_SHA 라이브 정합성 확인 (live_root 가 주어지면 실제 파일 대조)
    base_sha = str((res or {}).get("base_sha") or "").strip().lower()
    if not base_sha or base_sha in ("unverified", "[미확인]") or _PLACEHOLDER_BASE_SHA_RE.match(base_sha):
        return _mk("REJECTED_WITH_EVIDENCE", "base_sha_missing",
                   "BASE_SHA 미기재 또는 플레이스홀더",
                   expected="live_sha256_prefix_or_full", actual=base_sha or "empty",
                   remediation="라이브 파일 sha256을 확인해 BASE_SHA에 기입")

    if live_root and target_rel:
        live_path = Path(live_root) / target_rel
        if not live_path.is_file():
            return _mk("REJECTED_WITH_EVIDENCE", "target_missing_live",
                       "라이브 대상 파일 없음: %s" % target_rel,
                       expected="existing_file", actual=str(live_path),
                       remediation="대상 경로 확인 후 재제출")
        live_sha = hashlib.sha256(live_path.read_bytes()).hexdigest()
        if not live_sha.startswith(base_sha):
            return _mk("REJECTED_WITH_EVIDENCE", "base_sha_mismatch",
                       "BASE_SHA 불일치(드리프트)",
                       expected=live_sha[:16], actual=base_sha[:16],
                       remediation="최신 라이브 파일 기준으로 리베이스 후 재제출")

    # 4) 위험 패턴 및 파이썬 정적 문법(오답 자동 검증)
    for member, raw in sorted(pack_files.items()):
        if member in SUM_NAMES:
            continue
        raw_bytes = raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode("utf-8")
        if member.endswith(".py"):
            ok_syn, syn_err = _neon_syntax_check_py(raw_bytes)
            if not ok_syn:
                return _mk("REJECTED_WITH_EVIDENCE", "syntax_error",
                           "%s 문법 오류: %s" % (member, syn_err),
                           expected="valid_python_ast", actual=syn_err,
                           remediation="py_compile 통과 후 재제출")
    if target_rel and target_rel in pack_files:
        hits = _apply_danger_hits(pack_files, target_rel)
        if hits:
            return _mk("REJECTED_WITH_EVIDENCE", "danger_pattern",
                       "위험 명령 감지: %s" % ",".join(hits[:4]),
                       expected="zero_danger_hits", actual=",".join(hits[:4]),
                       remediation="삭제(rm/unlink)·시크릿 접근 코드 제거(delete=0)")

    # 5) core_lock 점유 확인(실제 라이브 경로가 주어지고 잠금 점유 중일 때만 진짜 HOLD)
    if live_root and target_rel:
        busy = _core_lock_busy(Path(live_root) / target_rel)
        if busy is True:
            return _mk("HOLD_GENUINE", "core_lock_busy",
                       "core_lock 점유 중 — 해제 후 자동 재시도",
                       expected="unlocked", actual="locked",
                       remediation="점유 해제 뒤 다음 컨베이어 회차에서 자동 승격")

    # 6) 모든 자동 검증 통과 -> 직결 승격(PROMOTED)
    return _mk("PROMOTED", "all_gates_passed",
               "SHA·무접촉·문법·위험패턴 자동 검증 통과 -> 직결 승격",
               expected="PROMOTED", actual="PROMOTED", remediation="")


if __name__ == "__main__":
    sys.exit(main())
