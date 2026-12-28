"""Offline CODEPACK intake. Does not extract, execute, enqueue, or approve.
Only the caller's authoritative, independently acquired policy inputs count.
"""
import hashlib
import io
import math
import json
import re
import stat
import time
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Mapping
import os
import sys

# ══════════════════ 261228-5MAPS 슬롯4: 코드지도(map2) 얇은 연결 ══════════════════
#  수거/접수(inspect_pack) 시 팩(압축) SHA · 멤버(후보) SHA · 라이브 소스 SHA 3중 분리를 대조한다.
#  - 부품(zr_modules.five_maps_guard) import 실패 또는 MAP5_PACK_V1=0 → None → 기존 동작 그대로(fallback).
MAP5_PACK_ENV = "MAP5_PACK_V1"


def _map5_guard():
    """five_maps_guard 부품 지연 import. 롤백(MAP5_PACK_V1=0)/실패 → None(기존 동작 유지)."""
    if str(os.environ.get(MAP5_PACK_ENV, "1")).strip() == "0":
        return None
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        from zr_modules import five_maps_guard as _g
        return _g if _g.is_enabled() else None
    except Exception:
        return None


def map2_code_lineage(module_id, pack_sha, member_sha, live_source_sha, state="CANDIDATE"):
    """map2_code_verify_lineage 얇은 래퍼 — 부품 불가(롤백/실패)면 None(기존 동작 유지)."""
    g = _map5_guard()
    if g is None:
        return None
    try:
        return g.map2_code_verify_lineage(module_id, pack_sha, member_sha, live_source_sha, state)
    except Exception:
        return None


# ══════════════════ 261228 WIRE-2FIX 슬롯1: trusted_scope_gate 얇은 연결 ══════════════════
#  inspect_pack 의 WAIT(trusted_scope_missing) 지점에서, scope 없이(scope=None) 들어온 자동수거 호출에
#  한해 trusted_scope_gate.evaluate_scope() 가 모든 대상에 GO 를 줄 때만 review_only_low_risk Scope 를
#  구성한다. 레지스트리 기본 경로: ~/.hermes/state/trusted_scope_registry.json (없으면 evaluate_scope 가 WAIT).
#  - 롤백: TRUSTED_SCOPE_REGISTRY_V1=0 → evaluate_scope 가 flag_off_rollback → None → 기존 WAIT(trusted_scope_missing)
#  - 부품 import 실패·예외 → None (기존 동작 그대로 fallback)
TSCOPE_FLAG_ENV = "TRUSTED_SCOPE_REGISTRY_V1"


def _trusted_scope_from_gate(parsed, targets, dig):
    """scope 없는 자동수거 호출용: 신뢰 Scope 레지스트리가 전 대상 GO 일 때만 Scope 를 돌려준다(아니면 None)."""
    if str(os.environ.get(TSCOPE_FLAG_ENV, "1")).strip() == "0":
        return None
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import trusted_scope_gate as _tsg
        from pathlib import Path
    except Exception:
        return None
    try:
        hermes_home = Path.home() / ".hermes"
        registry = hermes_home / "state" / "trusted_scope_registry.json"
        if not registry.exists():
            return None
        policy = {}
        for p in targets:
            row = parsed.get(p)
            cand = row[2] if isinstance(row, tuple) and len(row) > 2 else None
            if not _hex64(cand):
                return None
            ev = _tsg.evaluate_scope(target_relpath=p, candidate_sha=cand,
                                     live_path=hermes_home / p, registry_path=registry)
            if not isinstance(ev, dict) or ev.get("decision") != "GO":
                return None
            base_sha = str(ev.get("base_sha") or "")
            if not _hex64(base_sha):
                return None
            # 로컬 검증자 ID 는 아카이브(manifest id)가 아니라 대상 경로에서 결정적으로 만든다.
            verifier = "tscope_" + hashlib.sha256(p.encode("utf-8")).hexdigest()[:12]
            policy[p] = (base_sha, cand, verifier)
        if not policy:
            return None
        rev = "trusted_scope_registry/v1:" + hashlib.sha256(registry.read_bytes()).hexdigest()[:12]
        return Scope(archive_sha256=dig, target_policy=policy, allow_queue_candidate=True,
                     risk_class="review_only_low_risk", policy_revision=rev)
    except Exception:
        return None

MAX_ZIP = 2 * 1024 * 1024
MAX_MEMBER = 512 * 1024
MAX_TOTAL = 8 * 1024 * 1024
MAX_ENTRIES = 96
MAX_RATIO = 200
HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
PACKNAME = re.compile(r"^CODEPACK_[A-Za-z0-9_-]{1,150}\.zip$")
SAFE_TARGET = re.compile(r"^(?:scripts|services)/[A-Za-z0-9_./-]+\.(?:py|sh|html|json|js|mjs|css|part)$")
VERIFY_ID = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")
# Risk classifier belongs to trusted policy, never to the archive.
@dataclass(frozen=True)
class Target:
    sha256: str
    git_blob: str | None = None

@dataclass(frozen=True)
class Scope:
    # target-> (trusted base SHA256, trusted candidate SHA256, LOCAL verifier ID).
    # The digest, policy revision, risk class and issue intent are authoritative.
    archive_sha256: str
    target_policy: Mapping[str, tuple[str, str, str]]
    allow_queue_candidate: bool
    risk_class: str
    policy_revision: str

@dataclass(frozen=True)
class QueueView:
    available: bool
    revision: str
    active_targets: frozenset[str]
    # Successfully submitted idempotency keys from canonical queue, NOT filenames.
    known_keys: frozenset[str]
    # Durable independent proof from existing receipt authority, not prior DONE labels.
    applied: Mapping[str, str]

@dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    idempotency_key: str = ""
    targets: tuple[str, ...] = ()
    queue_revision: str = ""
    # Only reviewed, local verifier IDs (no shell literals from the ZIP).
    local_verifiers: tuple[str, ...] = ()
    elapsed_ms: float = 0.0

def _valid_member(name):
    if not isinstance(name, str) or len(name) > 240 or not name or "\\" in name or ":" in name:
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        return False
    p = PurePosixPath(name)
    return not p.is_absolute() and str(p) == name and all(s not in ("", ".", "..") for s in p.parts)

def _target_ok(p):
    return _valid_member(p) and SAFE_TARGET.fullmatch(p) is not None

def _hex64(x): return isinstance(x, str) and HEX64.fullmatch(x) is not None
def _hex40(x): return isinstance(x, str) and HEX40.fullmatch(x) is not None
def _digest(b): return hashlib.sha256(b).hexdigest()

class InvalidPack(ValueError): pass
class BudgetExceeded(TimeoutError): pass

def _parse_json(data):
    def pairs(ps):
        d = {}
        for k,v in ps:
            if k in d: raise InvalidPack("duplicate_json_key")
            d[k] = v
        return d
    return json.loads(data.decode("utf-8"), object_pairs_hook=pairs)

def _read_zip(blob, check):
    files = {}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        infos = z.infolist()
        if not (1 <= len(infos) <= MAX_ENTRIES): raise InvalidPack("entry_limit")
        total = 0
        seen = set()
        for i in infos:
            check()
            # orig_filename retains a pre-NUL name that zipfile.filename truncates.
            n = i.filename
            if i.orig_filename != n or not _valid_member(n) or i.is_dir(): raise InvalidPack("member_path")
            fold = n.casefold()
            if fold in seen: raise InvalidPack("duplicate_member")
            seen.add(fold)
            kind = stat.S_IFMT(i.external_attr >> 16)
            if kind not in (0, stat.S_IFREG): raise InvalidPack("nonregular_member")
            if i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise InvalidPack("unsupported_member")
            if i.file_size > MAX_MEMBER or i.file_size > max(1, i.compress_size) * MAX_RATIO:
                raise InvalidPack("member_budget")
            total += i.file_size
            if total > MAX_TOTAL: raise InvalidPack("total_budget")
            with z.open(i) as f:
                data = bytearray()
                while True:
                    check()
                    part = f.read(65536)
                    if not part: break
                    data.extend(part)
                    if len(data) > i.file_size or len(data) > MAX_MEMBER: raise InvalidPack("inflated_budget")
            if len(data) != i.file_size: raise InvalidPack("size_mismatch")
            files[n] = bytes(data)
    return files

def _sums(files):
    if "SHA256SUMS.txt" not in files: return False
    expected = {}
    for ln in files["SHA256SUMS.txt"].decode("utf-8").splitlines():
        # sha256sum format (two spaces or single '*' marker).
        m = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", ln)
        if not m or not _valid_member(m[2]) or m[2] in expected or m[2] == "SHA256SUMS.txt":
            raise InvalidPack("bad_member_hash_manifest")
        expected[m[2]] = m[1]
    if set(expected) != set(files) - {"SHA256SUMS.txt"}: raise InvalidPack("member_hash_coverage")
    if any(_digest(files[n]) != d for n,d in expected.items()): raise InvalidPack("member_hash_mismatch")
    return True

def inspect_pack(*, filename, blob, expected_sha256, scope, current_targets, queue_view,
                 enabled=False, budget_seconds=1.0, clock=time.monotonic):
    start = clock()
    def check():
        if clock() - start >= budget_seconds: raise BudgetExceeded
    def result(status, why, key="", targets=(), rev="", verifiers=()):
        return Decision(status, why, key, tuple(targets), rev, tuple(verifiers), round(max(0, clock()-start)*1000, 3))
    if type(budget_seconds) not in (int,float) or not math.isfinite(budget_seconds) or not 0 < budget_seconds <= 1.0: return result("WAIT", "invalid_budget")
    if enabled is not True: return result("WAIT", "intake_disabled")
    if not isinstance(filename, str) or PACKNAME.fullmatch(filename) is None:
        return result("WAIT", "name_not_codepack")
    if not isinstance(blob, bytes) or not (0 < len(blob) <= MAX_ZIP):
        return result("WAIT", "archive_budget")
    if not _hex64(expected_sha256):
        return result("WAIT", "independent_digest_missing")
    dig = _digest(blob)
    if dig != expected_sha256: return result("WAIT", "archive_hash_mismatch")
    try:
        check()
        files = _read_zip(blob, check)
        sums_ok = _sums(files)
        manifests = [n for n in ("manifest.json", "patch_manifest.json") if n in files]
        if len(manifests) != 1: return result("WAIT", "one_manifest_required")
        rows = _parse_json(files[manifests[0]])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 30: return result("WAIT", "manifest_shape")
        parsed = {}
        ids = set()
        for row in rows:
            check()
            if not isinstance(row, dict): return result("WAIT", "row_shape")
            p, name = row.get("path"), row.get("id")
            if (not isinstance(p, str) or not _target_ok(p) or p.casefold() in {x.casefold() for x in parsed}
                or not isinstance(name,str) or not VERIFY_ID.fullmatch(name) or name in ids):
                return result("WAIT", "target_or_id_invalid")
            ids.add(name)
            # Legacy app manifest declares only git_blob/replacements: review-only.
            base, candidate = row.get("base_sha256"), row.get("candidate_sha256")
            git = row.get("git_blob")
            patch = row.get("patch")
            if not _hex64(base) and not _hex40(git): return result("WAIT", "source_pin_missing")
            if patch is not None and (not isinstance(patch,str) or not _valid_member(patch) or not patch.startswith("patches/") or patch not in files):
                return result("WAIT", "patch_member_missing")
            # A normal legacy 'review' or 'hold' cannot turn into GO via a hash.
            parsed[p] = (base, git, candidate, row.get("level"), patch)
        targets = tuple(sorted(parsed))
        if not sums_ok: return result("WAIT", "member_hash_manifest_missing", targets=targets)
        check()
        if not isinstance(scope, Scope) or not isinstance(scope.target_policy, Mapping) or scope.archive_sha256 != dig or scope.allow_queue_candidate is not True:
            # 261228 WIRE-2FIX 슬롯1: scope=None 자동수거 호출은 trusted_scope_gate GO 일 때만 Scope 구성.
            if scope is None:
                scope = _trusted_scope_from_gate(parsed, targets, dig)
            if not isinstance(scope, Scope) or not isinstance(scope.target_policy, Mapping) or scope.archive_sha256 != dig or scope.allow_queue_candidate is not True:
                return result("WAIT", "trusted_scope_missing", targets=targets)
        if scope.risk_class != "review_only_low_risk" or not scope.policy_revision:
            return result("WAIT", "high_or_unknown_risk", targets=targets)
        if set(scope.target_policy) != set(targets):
            return result("WAIT", "approval_scope_mismatch", targets=targets)
        if not isinstance(queue_view, QueueView) or queue_view.available is not True or not queue_view.revision or not isinstance(current_targets, Mapping) or not isinstance(queue_view.applied, Mapping) or not isinstance(queue_view.active_targets, frozenset) or not isinstance(queue_view.known_keys, frozenset):
            return result("WAIT", "queue_view_unavailable", targets=targets)
        verifiers = []
        for p in targets:
            check()
            base, git, cand, level, patch = parsed[p]
            if level != "approved_candidate" or not _hex64(base) or not _hex64(cand) or patch is None:
                return result("WAIT", "legacy_or_review_only", targets=targets)
            if not isinstance(scope.target_policy[p], tuple) or len(scope.target_policy[p]) != 3:
                return result("WAIT", "approval_policy_shape", targets=targets)
            a_base, a_cand, verifier = scope.target_policy[p]
            if (base, cand) != (a_base, a_cand) or not isinstance(verifier,str) or not VERIFY_ID.fullmatch(verifier):
                return result("WAIT", "trusted_verifier_or_pin_mismatch", targets=targets)
            t = current_targets.get(p)
            if not isinstance(t, Target) or not _hex64(t.sha256):
                return result("WAIT", "current_target_unavailable", targets=targets)
            # Current candidate equality alone is insufficient proof.
            if t.sha256 == cand:
                if queue_view.applied.get(p) != cand:
                    return result("WAIT", "current_candidate_unverified", targets=targets)
            elif t.sha256 != base or (_hex40(git) and t.git_blob != git):
                return result("WAIT", "current_target_drift", targets=targets)
            # 261228-5MAPS 코드지도(map2): 팩 SHA · 멤버(후보) SHA · 라이브 SHA 3중 분리 대조.
            #   부품 불가/롤백이면 None → 기존 동작 유지. HOLD·WAIT_LIVE_SHA·BLOCKED 만 WAIT 로 차단한다.
            lin = map2_code_lineage(p, dig, cand, t.sha256, "CANDIDATE")
            if isinstance(lin, dict) and lin.get("status") in ("HOLD", "WAIT_LIVE_SHA", "BLOCKED"):
                return result("WAIT", "map2_lineage_" + str(lin.get("status")).lower() + ":" + str(lin.get("reason") or ""), targets=targets)
            verifiers.append(verifier)
        # Identity ignores ZIP repack or rename: exact reviewed semantic edit set.
        key = "CODEPACK:" + _digest(json.dumps([(p,parsed[p][0],parsed[p][2]) for p in targets],separators=(",",":")).encode())
        if key in queue_view.known_keys:
            return result("WAIT", "already_queued", key, targets, queue_view.revision)
        if all(current_targets[p].sha256 == parsed[p][2] and queue_view.applied.get(p) == parsed[p][2] for p in targets):
            return result("WAIT", "already_applied_verified", key, targets, queue_view.revision)
        if any(current_targets[p].sha256 == parsed[p][2] for p in targets):
            return result("WAIT", "partial_applied_rebase", key, targets, queue_view.revision)
        if set(targets) & queue_view.active_targets:
            return result("WAIT", "active_target_overlap", key, targets, queue_view.revision)
        check()
        return result("GO", "review_candidate_only", key, targets, queue_view.revision, verifiers)
    except BudgetExceeded:
        return result("WAIT", "time_budget")
    except (InvalidPack, ValueError, TypeError, KeyError, UnicodeError, RuntimeError, NotImplementedError, OSError, EOFError, zipfile.BadZipFile, OverflowError, RecursionError) as exc:
        return result("WAIT", "invalid_pack_or_policy:" + type(exc).__name__)
