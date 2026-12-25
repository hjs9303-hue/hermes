#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deploy.py — 84탄-C 원자적 배포 (파일 단위 SHA-256 검증 · Auto-Revert · ENV=0 롤백)

safe_deploy(src_path, dst_path, lock_after=True, tag=None) -> dict

동작 순서
 1. 원본 존재 확인 + policy_gate 검사(레거시 문구 · 공부방 코레일 문구)
 2. NAS 경로면 마운트 확인 — 끊겼으면 배포 중단(Read-Only Fail-Safe · 84탄 24번)
 3. 직전 파일 백업: <dst>.bak_deploy  (+ tag 가 있으면 <dst>.bak_<tag>_<ts>)
 4. 임시 파일에 쓰고 fsync → os.replace 로 원자적 교체
 5. 쓴 파일 SHA-256 == 원본 SHA-256 검증. 어긋나면 단일 파일 Auto-Revert
    (Auto-Revert 는 '지금 파일 해시 == 작업 직후 해시' 일 때만 실행 · 84탄 21번)
 6. HTML 이면 그 앱 서비스워커 캐시 이름에 내용 해시를 주입(84탄 4번)
 7. lock_after 면 chmod 444

환경변수 롤백(1초)
  DEPLOY_ATOMIC_V1=0      → 예전 방식(shutil.copy2)으로 동작
  ENABLE_DEPLOY_SW_HASH=0 → SW 캐시 해시 주입 끄기
  DEPLOY_NAS_GUARD=0      → NAS 마운트 차단 끄기

261225-P1-IMMUNITY-3PARTS · 5초 자동롤백 결속
  1. 쓰기 후 DEPLOY_VERIFY_SECONDS(기본 5초) 동안 파일을 관찰한다.
  2. 관찰 끝에 해시 유지 · 내용 불변식(빈 파일·py 문법·html 뼈대·json) · 선택 post_verify 프로브를 검사한다.
  3. 실패하면 auto_revert 로 직전 백업(코드+설정 Atomic Release Bundle 동반)을 되돌리고
     <dst>.rollback_lock 을 남겨 같은 내용의 무한 재배포 루프를 막는다(기본 600초).
  롤백(1초): DEPLOY_AUTO_ROLLBACK_V1=0 → 관찰·자동롤백 없이 기존 동작.
             DEPLOY_VERIFY_SECONDS=0 → 기다리지 않고 즉시 불변식만 검사.
             rollback_unlock(dst) 또는 CLI --rollback-unlock <dst> 로 잠금 해제.
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import time

_HASH_SUFFIX = re.compile(r"-h[0-9a-f]{8}$")


def _sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _policy_check(txt, dst):
    import policy_gate
    if not policy_gate.check_no_legacy_ref(txt):
        raise ValueError(f"POLICY_GATE_BLOCKED: legacy ref in {dst.name}")
    if "study" in dst.name and not policy_gate.check_study_text(txt):
        raise ValueError(f"POLICY_GATE_BLOCKED: korail text in {dst.name}")
    # 261225-P0-DROPIN-MODULE-ISOLATION: 공용 허브 파일은 File Lease 없이 배포 차단
    try:
        _ok_hub, _why_hub = policy_gate.hub_edit_allowed(dst)
        if not _ok_hub:
            raise ValueError(_why_hub)
    except AttributeError:
        pass


def _asset_integrity_guard(data, dst):
    """261224-ASSET-HARDGATE: 배포 직전 정상본(dst 현재 파일) 대비 20%↓ · 필수 셀렉터 누락 · 숨김 모달 노출 · 문법 차단.

    롤백(1초): ASSET_GATE_ENFORCE=0. 라이브 대시보드(dashboard/) HTML 에만 적용한다(임시 경로 selftest 영향 0).
    정상 축소가 확인되면 `python3 policy_gate.py --asset-baseline-accept <파일명>` 후 재배포.
    """
    import os
    if str(os.environ.get("ASSET_GATE_ENFORCE", "1")).strip().lower() in ("0", "false", "no", "off"):
        return None
    import policy_gate
    dst = pathlib.Path(dst)
    if dst.suffix.lower() != ".html" or dst.parent.resolve() != policy_gate.DASHBOARD_DIR.resolve():
        return None
    prev = dst.read_bytes() if dst.exists() else None
    res = policy_gate.asset_integrity_check_bytes(data, dst.name, prev_bytes=prev)
    if not res.get("ok", True):
        raise ValueError("ASSET_GATE_BLOCKED: " + "; ".join(res.get("failures", [])[:6]))
    return res


def _nas_guard(dst):
    """84탄 24번: NAS 경로인데 마운트가 끊겨 있으면 배포하지 않는다(Read-Only Fail-Safe)."""
    if os.environ.get("DEPLOY_NAS_GUARD", "1") == "0":
        return
    p = str(dst)
    for mnt in ("/mnt/nas_10tb",):
        if p == mnt or p.startswith(mnt + "/"):
            if not os.path.ismount(mnt):
                raise RuntimeError(f"DEPLOY_BLOCKED_NAS_OFFLINE: {mnt} not mounted -> {dst}")


def _atomic_write_bytes(dst, data, mode=None):
    dst = pathlib.Path(dst)
    fd, tmp = tempfile.mkstemp(prefix=".deploy_tmp_", dir=str(dst.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _sw_path_for(dst):
    stem = dst.stem
    names = [f"{stem}-sw.js", f"sw-{stem}.js"]
    if stem in ("index", "home"):
        names = ["sw.js"]
    for n in names:
        p = dst.parent / n
        if p.is_file():
            return p
    return None


def sync_sw_cache_hash(dst_path, written_sha=None):
    """84탄 4번: HTML 내용 해시(8자)를 그 앱 SW 캐시 이름에 붙여 폰이 새 셸을 받게 한다.

    예) cache: 'study-shell-v13-polish-261224' -> 'study-shell-v13-polish-261224-h1a2b3c4d'
    같은 해시면 아무것도 쓰지 않는다. 파일이 없으면 조용히 건너뛴다.
    """
    if os.environ.get("ENABLE_DEPLOY_SW_HASH", "1") == "0":
        return None
    dst = pathlib.Path(dst_path)
    if dst.suffix != ".html":
        return None
    sw = _sw_path_for(dst)
    if not sw:
        return None
    h = (written_sha or _sha256_file(dst))[:8]
    try:
        txt = sw.read_text(encoding="utf-8")
    except Exception:
        return None
    m = re.search(r"cache:\s*'([^']+)'", txt)
    if not m:
        return None
    base = m.group(1)
    new = _HASH_SUFFIX.sub("", base) + "-h" + h
    if new == base:
        return None
    txt = txt.replace(base, new)
    mode = os.stat(sw).st_mode & 0o777
    _atomic_write_bytes(sw, txt.encode("utf-8"), mode)
    return f"{sw.name}: {base} -> {new}"


def auto_revert(dst_path, after_sha, backup_path):
    """Auto-Revert: 지금 파일 SHA-256 == 작업 직후 SHA-256 일 때만 백업으로 되돌린다.

    조건이 다르면(다른 프로세스가 덮었으면) 되돌리지 않고 manual_review 를 남긴다.
    실패 결과물은 delete=0 원칙으로 `<dst>.failed_<ts>` 에 보존한다.
    """
    dst = pathlib.Path(dst_path)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    if not dst.exists():
        return {"reverted": False, "why": "dst_missing", "manual_review": True}
    cur = _sha256_file(dst)
    if cur != after_sha:
        return {"reverted": False, "why": "concurrent_change", "manual_review": True,
                "cur": cur[:12], "after": after_sha[:12]}
    if not backup_path or not pathlib.Path(backup_path).exists():
        return {"reverted": False, "why": "no_backup", "manual_review": True}
    failed = dst.with_name(dst.name + ".failed_" + ts)
    shutil.copy2(dst, failed)
    _atomic_write_bytes(dst, pathlib.Path(backup_path).read_bytes(), 0o644)
    return {"reverted": True, "failed_copy": str(failed), "restored_from": str(backup_path)}


def _auto_rollback_enabled():
    return str(os.environ.get("DEPLOY_AUTO_ROLLBACK_V1", "1")).strip().lower() not in ("0", "false", "no", "off")


def _verify_seconds():
    try:
        v = float(os.environ.get("DEPLOY_VERIFY_SECONDS", "5"))
    except ValueError:
        v = 5.0
    return max(0.0, v)


def _rollback_lock_path(dst):
    return pathlib.Path(str(dst) + ".rollback_lock")


def rollback_unlock(dst_path):
    """rollback_lock 해제(관리자 명시 조치). 잠금 파일을 지웠으면 True."""
    p = _rollback_lock_path(dst_path)
    try:
        if p.exists():
            p.unlink()
            return True
    except OSError:
        pass
    return False


def _rollback_lock_guard(dst, src_sha):
    """같은 내용(src_sha)의 재배포를 잠금 유효시간 동안 차단한다(롤백 무한 루프 방지)."""
    p = _rollback_lock_path(dst)
    if not p.exists():
        return None
    try:
        lock = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        lock = {}
    until = float(lock.get("until") or 0)
    if time.time() >= until:
        try:
            p.unlink()
        except OSError:
            pass
        return None
    if str(lock.get("src_sha") or "") == src_sha:
        raise RuntimeError(
            "DEPLOY_BLOCKED_ROLLBACK_LOCK: %s 같은 내용 재배포 차단(사유=%s, 해제=%s) "
            "— rollback_unlock() 또는 내용 수정 후 재시도" % (dst.name, lock.get("reason"), lock.get("until_iso")))
    return lock


def _rollback_lock_write(dst, src_sha, reason, failed_sha=""):
    try:
        lock_sec = float(os.environ.get("DEPLOY_ROLLBACK_LOCK_SEC", "600") or 600)
    except ValueError:
        lock_sec = 600.0
    p = _rollback_lock_path(dst)
    prev = 0
    try:
        if p.exists():
            prev = int(json.loads(p.read_text(encoding="utf-8")).get("rollback_count") or 0)
    except Exception:
        prev = 0
    now = time.time()
    data = {
        "schema": "deploy_rollback_lock/v1", "dst": str(dst), "src_sha": src_sha,
        "failed_sha": failed_sha, "reason": str(reason)[:300], "rollback_count": prev + 1,
        "locked_at_iso": datetime.datetime.now().isoformat(timespec="seconds"),
        "until": now + lock_sec,
        "until_iso": datetime.datetime.fromtimestamp(now + lock_sec).isoformat(timespec="seconds"),
    }
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def _content_invariant_check(data, dst):
    """내용 불변식: 빈 파일 금지 · 파이썬 컴파일 성공 · HTML 뼈대 유지 · JSON 파싱."""
    dst = pathlib.Path(dst)
    if not data:
        return False, "empty_file"
    suf = dst.suffix.lower()
    txt = data.decode("utf-8", "ignore")
    if suf == ".py":
        try:
            compile(txt, str(dst), "exec")
        except SyntaxError as exc:
            return False, "py_syntax:%s line %s" % (exc.msg, exc.lineno)
    elif suf == ".html":
        low = txt.lower()
        if "<html" in low and "</html>" not in low:
            return False, "html_truncated"
    elif suf == ".json":
        try:
            json.loads(txt)
        except ValueError as exc:
            return False, "json_parse:%s" % str(exc)[:80]
    elif suf == ".js":
        if not txt.strip():
            return False, "js_empty"
    return True, "ok"


def _post_deploy_verify(dst, src_sha, post_verify=None):
    """배포 후 5초(기본) 관찰 → 해시 유지 · 내용 불변식 · 선택 post_verify 프로브."""
    wait_s = _verify_seconds()
    if wait_s > 0:
        time.sleep(wait_s)
    dst = pathlib.Path(dst)
    if not dst.exists():
        return False, "dst_missing_after_write"
    cur = _sha256_file(dst)
    if cur != src_sha:
        return False, "sha_changed(cur=%s want=%s)" % (cur[:12], src_sha[:12])
    ok, why = _content_invariant_check(dst.read_bytes(), dst)
    if not ok:
        return False, "invariant:" + why
    if post_verify is not None:
        try:
            r = post_verify(dst)
        except Exception as exc:  # noqa: BLE001
            return False, "post_verify_exc:%s" % type(exc).__name__
        if isinstance(r, tuple):
            if not r[0]:
                return False, "post_verify:" + str(r[1] if len(r) > 1 else "fail")
        elif not r:
            return False, "post_verify:failed"
    return True, "ok"


def _restore_bundle(bundle_items):
    """Atomic Release Bundle 동반 복원: [(dst, bak)] 각각을 백업으로 되돌린다."""
    restored = []
    for bdst, bbak in bundle_items:
        try:
            if pathlib.Path(bdst).exists() and bbak and pathlib.Path(bbak).exists():
                _atomic_write_bytes(bdst, pathlib.Path(bbak).read_bytes(), 0o644)
                restored.append(str(bdst))
        except OSError:
            pass
    return restored


def safe_deploy(src_path, dst_path, lock_after=True, tag=None, bundle=None, post_verify=None):
    src = pathlib.Path(src_path)
    dst = pathlib.Path(dst_path)
    if not src.exists():
        raise FileNotFoundError(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    _nas_guard(dst)
    data = src.read_bytes()
    txt = data.decode("utf-8", "ignore")
    _policy_check(txt, dst)
    _asset_integrity_guard(data, dst)
    src_sha = _sha256_bytes(data)
    _rollback_lock_guard(dst, src_sha)
    atomic = os.environ.get("DEPLOY_ATOMIC_V1", "1") != "0"
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    bak = None
    bak_tag = None
    if dst.exists():
        os.chmod(dst, 0o644)
        bak = dst.with_name(dst.name + ".bak_deploy")
        shutil.copy2(dst, bak)
        if tag:
            bak_tag = dst.with_name(f"{dst.name}.bak_{tag}_{ts}")
            shutil.copy2(dst, bak_tag)

    # Atomic Release Bundle: 코드와 함께 내려가는 설정 파일도 같은 시점에 백업한다.
    bundle_items = []
    bundle_entries = []
    if bundle:
        for item in bundle:
            bsrc, bdst = item
            bsrc = pathlib.Path(bsrc)
            bdst = pathlib.Path(bdst)
            if not bsrc.exists():
                raise FileNotFoundError(bsrc)
            bdata = bsrc.read_bytes()
            _policy_check(bdata.decode("utf-8", "ignore"), bdst)
            bdst.parent.mkdir(parents=True, exist_ok=True)
            bbak = None
            if bdst.exists():
                os.chmod(bdst, 0o644)
                bbak = bdst.with_name(bdst.name + ".bak_deploy")
                shutil.copy2(bdst, bbak)
            bundle_items.append((bdst, bbak))
            bundle_entries.append((bsrc, bdst, bdata))

    if atomic:
        _atomic_write_bytes(dst, data, 0o644)
    else:
        shutil.copy2(src, dst)

    after_sha = _sha256_file(dst)
    if after_sha != src_sha:
        # Auto-Revert 는 '지금 파일 해시 == 작업 직후 해시' 조건일 때만 (자동 검사 1회)
        rv = auto_revert(dst, after_sha, bak)
        _restore_bundle(bundle_items)
        raise RuntimeError(
            f"DEPLOY_SHA_MISMATCH: {dst.name} src={src_sha[:12]} after={after_sha[:12]} revert={rv}")

    for bsrc, bdst, bdata in bundle_entries:
        if atomic:
            _atomic_write_bytes(bdst, bdata, 0o644)
        else:
            shutil.copy2(bsrc, bdst)
        bsha = _sha256_file(bdst)
        if bsha != _sha256_bytes(bdata):
            rv_b = auto_revert(bdst, bsha, dict(bundle_items).get(bdst))
            auto_revert(dst, src_sha, bak)
            _restore_bundle([(x, y) for x, y in bundle_items if x != bdst])
            raise RuntimeError(
                f"DEPLOY_SHA_MISMATCH: bundle {bdst.name} revert={rv_b}")

    # 5초 자동롤백 결속: 관찰 → 불변식 → 실패 시 백업(코드+설정) 동반 복원 + rollback_lock
    verify_msg = None
    if _auto_rollback_enabled():
        v_ok, v_why = _post_deploy_verify(dst, src_sha, post_verify=post_verify)
        if not v_ok:
            cur_sha = _sha256_file(dst) if dst.exists() else ""
            if cur_sha == src_sha:
                rv = auto_revert(dst, cur_sha, bak)
            else:
                rv = {"reverted": False, "why": "concurrent_change", "manual_review": True}
            bundle_restored = _restore_bundle(bundle_items)
            lock = None
            if cur_sha == src_sha:
                lock = _rollback_lock_write(dst, src_sha, v_why, failed_sha=cur_sha)
            raise RuntimeError(
                "DEPLOY_POST_VERIFY_FAILED: %s %s revert=%s bundle_restored=%d lock=%s"
                % (dst.name, v_why, rv.get("reverted"), len(bundle_restored), bool(lock)))
        verify_msg = "ok(%.2fs)" % _verify_seconds()

    sw_msg = sync_sw_cache_hash(dst, src_sha) if dst.suffix == ".html" else None
    if lock_after:
        os.chmod(dst, 0o444)
    out = {
        "ok": True,
        "dst": str(dst),
        "sha256": src_sha,
        "backup": str(bak) if bak else None,
        "backup_tag": str(bak_tag) if bak_tag else None,
        "atomic": atomic,
        "locked": bool(lock_after),
        "sw_hash": sw_msg,
        "verify": verify_msg,
        "bundle": [str(b) for b, _ in bundle_items],
    }
    print(f"DEPLOY_OK: {dst.name} locked={lock_after} sha256={src_sha[:12]}"
          + (f" sw[{sw_msg}]" if sw_msg else "")
          + (f" verify[{verify_msg}]" if verify_msg else ""))
    return out


def selftest():
    """임시 폴더에서 원자적 교체·백업·SHA 검증·Auto-Revert·SW 해시·5초 자동롤백 모의를 검사한다."""
    import subprocess
    old_verify = os.environ.get("DEPLOY_VERIFY_SECONDS")
    old_lock = os.environ.get("DEPLOY_ROLLBACK_LOCK_SEC")
    os.environ["DEPLOY_VERIFY_SECONDS"] = "0.05"
    os.environ.setdefault("DEPLOY_ROLLBACK_LOCK_SEC", "600")
    td = pathlib.Path(tempfile.mkdtemp(prefix="deploy_selftest_"))
    ok = True
    checks = []

    def chk(name, cond):
        nonlocal ok
        checks.append((name, bool(cond)))
        ok = ok and bool(cond)

    try:
        src = td / "src.html"
        dst = td / "aptech.html"
        src.write_text("<html>v1</html>", encoding="utf-8")
        dst.write_text("<html>v0</html>", encoding="utf-8")
        r1 = safe_deploy(src, dst, lock_after=False, tag="84c")
        chk("atomic_deploy_sha", r1["sha256"] == _sha256_file(dst))
        chk("backup_kept", (td / "aptech.html.bak_deploy").read_text(encoding="utf-8") == "<html>v0</html>")
        chk("backup_tagged", any(n.startswith("aptech.html.bak_84c_") for n in os.listdir(td)))

        # Auto-Revert: 작업 직후 해시와 같은 상태 → 백업으로 복원
        src.write_text("<html>v2</html>", encoding="utf-8")
        r2 = safe_deploy(src, dst, lock_after=False)
        after = _sha256_file(dst)
        dst.write_text("<html>broken</html>", encoding="utf-8")  # 쓰기 뒤 깨진 상황 모사
        dst.write_text("<html>broken-same-after</html>", encoding="utf-8")
        chk("revert_skips_when_concurrent", auto_revert(dst, after, td / "aptech.html.bak_deploy")["reverted"] is False)
        # 정상 조건: 현재 해시 == after_sha 인데 내용이 원본과 다른 상태를 직접 만든다
        bak_before = (td / "aptech.html.bak_deploy").read_text(encoding="utf-8")
        tmp_after = td / "same_after.html"
        tmp_after.write_text("<html>wrong</html>", encoding="utf-8")
        sha_after = _sha256_file(tmp_after)
        dst.write_text("<html>wrong</html>", encoding="utf-8")
        rv = auto_revert(dst, sha_after, td / "aptech.html.bak_deploy")
        chk("auto_revert_restores", rv["reverted"] is True and dst.read_text(encoding="utf-8") == bak_before)
        chk("failed_copy_kept", any(n.startswith("aptech.html.failed_") for n in os.listdir(td)))

        # SW 캐시 해시 주입
        sw = td / "study-sw.js"
        sw.write_text("self.PWA_CONFIG = { cache: 'study-shell-v13-261224' };\nvar CACHE = C.cache || 'study-shell-v13-261224';\n", encoding="utf-8")
        html = td / "study.html"
        html.write_text("<html>study</html>", encoding="utf-8")
        msg = sync_sw_cache_hash(html)
        sw_txt = sw.read_text(encoding="utf-8")
        chk("sw_hash_injected", msg is not None and f"-h{_sha256_file(html)[:8]}" in sw_txt)
        msg2 = sync_sw_cache_hash(html)
        chk("sw_hash_idempotent", msg2 is None)

        # 5초 자동롤백 모의: post_verify 실패 → 백업 복원 + rollback_lock + 같은 내용 재배포 차단
        before_v = dst.read_text(encoding="utf-8")
        src.write_text("<html>v-bad</html>", encoding="utf-8")
        raised = ""
        try:
            safe_deploy(src, dst, lock_after=False, post_verify=lambda p: (False, "mock_probe_fail"))
        except RuntimeError as e:
            raised = str(e)
        chk("post_verify_rollback", "DEPLOY_POST_VERIFY_FAILED" in raised
            and dst.read_text(encoding="utf-8") == before_v)
        chk("rollback_lock_written", (td / "aptech.html.rollback_lock").exists())
        blocked = ""
        try:
            safe_deploy(src, dst, lock_after=False, post_verify=lambda p: True)
        except RuntimeError as e:
            blocked = str(e)
        chk("rollback_lock_blocks_repeat", "DEPLOY_BLOCKED_ROLLBACK_LOCK" in blocked)
        chk("rollback_unlock_clears", rollback_unlock(dst) and not (td / "aptech.html.rollback_lock").exists())
        rv_ok = safe_deploy(src, dst, lock_after=False, post_verify=lambda p: True)
        chk("post_verify_pass_deploys", rv_ok.get("ok") and dst.read_text(encoding="utf-8") == "<html>v-bad</html>")

        # Atomic Release Bundle: 코드+설정을 함께 배포하다 실패하면 둘 다 되돌린다
        cfg_old = td / "cfg.json"
        cfg_old.write_text('{"v": 1}', encoding="utf-8")
        cfg_src = td / "cfg_new.json"
        cfg_src.write_text('{"v": 2}', encoding="utf-8")
        src.write_text("<html>v-bundle</html>", encoding="utf-8")
        before_b = dst.read_text(encoding="utf-8")
        raised_b = ""
        try:
            safe_deploy(src, dst, lock_after=False, bundle=[(cfg_src, cfg_old)],
                        post_verify=lambda p: (False, "mock_bundle_fail"))
        except RuntimeError as e:
            raised_b = str(e)
        chk("bundle_rollback_restores_config", "DEPLOY_POST_VERIFY_FAILED" in raised_b
            and dst.read_text(encoding="utf-8") == before_b
            and cfg_old.read_text(encoding="utf-8") == '{"v": 1}')
        rollback_unlock(dst)

        # ENV=0 롤백(비원자 경로) · 자동롤백 1초 스위치
        env = dict(os.environ, DEPLOY_ATOMIC_V1="0", DEPLOY_AUTO_ROLLBACK_V1="0")
        p = subprocess.run([sys.executable, __file__, str(src), str(dst), "--nolock"],
                           env=env, capture_output=True, text=True)
        chk("env0_rollback_path", p.returncode == 0 and "DEPLOY_OK" in p.stdout and _sha256_file(dst) == _sha256_file(src))
    except Exception as e:  # noqa: BLE001
        checks.append(("exception", False))
        print("SELFTEST_EXC:", repr(e))
        ok = False
    finally:
        shutil.rmtree(td, ignore_errors=True)
        if old_verify is None:
            os.environ.pop("DEPLOY_VERIFY_SECONDS", None)
        else:
            os.environ["DEPLOY_VERIFY_SECONDS"] = old_verify
        if old_lock is None:
            os.environ.pop("DEPLOY_ROLLBACK_LOCK_SEC", None)
        else:
            os.environ["DEPLOY_ROLLBACK_LOCK_SEC"] = old_lock
    for n, c in checks:
        print(("PASS " if c else "FAIL ") + n)
    print("DEPLOY_SELFTEST_" + ("OK" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    if "--rollback-unlock" in sys.argv:
        _idx = sys.argv.index("--rollback-unlock")
        if _idx + 1 < len(sys.argv):
            _cleared = rollback_unlock(sys.argv[_idx + 1])
            print("ROLLBACK_UNLOCK:", "cleared" if _cleared else "no_lock", sys.argv[_idx + 1])
            sys.exit(0)
    if len(sys.argv) < 3:
        if "--selftest" in sys.argv:
            sys.exit(selftest())
        print("DEPLOY_READY_SELFTEST_OK")
        sys.exit(0)
    tag = None
    if "--tag" in sys.argv:
        tag = sys.argv[sys.argv.index("--tag") + 1]
    safe_deploy(sys.argv[1], sys.argv[2], "--nolock" not in sys.argv, tag=tag)
