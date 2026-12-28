#!/usr/bin/env python3
"""270 단일 관문(외부 스크립트용): 이동+즉시 미러. 직접 mv 금지, 이걸 경유."""
import os, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
import queue_db

def _rel(p):
    p = Path(p).resolve()
    try:
        return p.relative_to(queue_db.DEFAULT_ROOT.resolve()).as_posix()
    except Exception:
        return None

def mirror_path(p):
    rel = _rel(p)
    if not rel or not Path(p).exists():
        return False
    folder, holder = queue_db._rel_folder_holder(rel)
    return queue_db.mirror(rel, queue_db.parse_meta(Path(p)), folder=folder, holder=holder)

def move_and_mirror(src, dst):
    src, dst = Path(src), Path(dst)
    # 2026-12-22 보류 폐지 가드 + 2026-12-24 구조개선1: 보류 하위폴더(선행대기·입구우회 등)
    # 행 이동까지 대기/로 돌리고 ready=false+막힘 사유를 강제한다(하위폴더 우회 차단).
    if "보류" in dst.parts:
        _i = len(dst.parts) - 1 - dst.parts[::-1].index("보류")
        dst = Path(*dst.parts[:_i]) / "대기" / dst.name
        try:
            import re as _re
            _t = src.read_text(encoding="utf-8", errors="ignore")
            _t2 = _t
            for _k, _v in (("status", "대기"), ("ready", "false")):
                if _re.search(rf"(?m)^{_k}:", _t2[:3000]):
                    _t2 = _re.sub(rf"(?m)^{_k}:.*$", f'{_k}: "{_v}"', _t2, count=1)
                elif _t2.startswith("---\n"):
                    _t2 = _t2.replace("---\n", f'---\n{_k}: "{_v}"\n', 1)
            if not _re.search(r'(?m)^blocked_reason:\s*"?[^"\s]', _t2[:3000]):
                _t2 = _t2.replace("---\n", '---\nblocked_reason: "보류 폐지 정책으로 대기 전환(2026-12-24 구조개선1)"\n', 1)
            if _t2 != _t:
                src.write_text(_t2, encoding="utf-8")
        except Exception:
            pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    if not mirror_path(dst):
        rel = _rel(src)
        if rel:
            queue_db.remove(rel)
    # 261228-QB-RELEASE-CLOSE(슬롯2): 외부 스크립트 회수도 대기/보조로 옮긴 뒤 표시 즉시 갱신
    try:
        if str(os.environ.get("QB_RELEASE_REFRESH_V1", "1")).strip().lower() not in ("0", "false", "off", "no"):
            _dp = Path(dst)
            _wl = None
            for _i, _seg in enumerate(_dp.parts):
                if _seg in ("대기", "보조") and _i > 0:
                    _wl = Path(*_dp.parts[:_i])
                    break
            if _wl is not None:
                import queue_board as _qb_rd
                _rdfn = getattr(_qb_rd, "refresh_wait_display", None)
                if callable(_rdfn):
                    _rdfn(_wl, _dp)
    except Exception:
        pass
    return dst
