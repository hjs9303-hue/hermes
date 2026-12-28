#!/usr/bin/env python3
"""mobile_before_after_qa.py — 배포 전 휴대폰(390×844) '고치기 전/후' 사진 2장 자동 눈검수 (261228-IDEA4).

무엇 (얇은 헬퍼 — 새 검사 논리를 만들지 않고 기존 부품을 그대로 쓴다)
  · 4대 결함 = 기존 `ui_dynamic_gate` 기준 그대로
      ① 가로스크롤 : JS_CHECK.hScroll (scrollWidth > innerWidth + 2)
      ② 버튼 가림   : JS_CHECK.coveredBtns (elementFromPoint 가 다른 요소)
      ③ 빈 영역     : JS_CHECK.blankScreen (본문 30자 미만 빈 화면)
                      + 스샷의 빈 하단 비율(참고값 · 기준보다 15%p 이상 늘고 45% 초과면 결함)
      ④ 무반응     : ui_dynamic_gate.test_clickable_buttons 의 dead_clicks / click_errors
  · 사진 2장 비교: pre_deploy_ui_gate 가 이미 남기는 mobile_390_before.png / mobile_390_after.png 를
    PIL 로 픽셀 차이 점수(0=같음, 100=완전 다름)·바뀐 픽셀%·8칸 띠 + 나란히 붙인 사진(고치기 전 | 지금)으로 만든다.
  · 회귀 차단: 직전 기준(mobile_qa.json)보다 새로 생기거나 심해진 4대 결함이 있으면 mobile_390.ok=False → 배포 전 차단.
    처음 보는 화면(기준 없음)은 기준만 저장하고 통과(첫 실행으로 기존 앱을 막지 않는다).

롤백(1초): UI_BEFORE_AFTER_SNAP_V1=0 → pre_deploy_ui_gate 훅과 이 명령 모두 건너뛴다(종전 그대로).

명령 예
  python3 mobile_before_after_qa.py --app shift                        # 라이브 390×844 1회 촬영 + 기준 사진 비교
  python3 mobile_before_after_qa.py --url http://127.0.0.1:8082/shift --name shift --before B.png
  python3 mobile_before_after_qa.py --pair B.png A.png --name shift   # 브라우저 없이 사진 2장만 비교
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ENV_FLAG = "UI_BEFORE_AFTER_SNAP_V1"
DEFECT_ORDER = ["가로스크롤", "버튼가림", "빈영역", "무반응"]
DEFECT_LABELS = {
    "가로스크롤": "가로 스크롤",
    "버튼가림": "버튼 가림",
    "빈영역": "빈 영역",
    "무반응": "무반응 버튼",
}
VIEWPORT = {"width": 390, "height": 844}
VIEWPORT_NAME = "mobile_390"
STATE_DIR = Path.home() / ".hermes" / "state"
SNAP_DIR = Path(os.environ.get("UI_BEFORE_AFTER_SNAP_DIR", str(STATE_DIR / "mobile_before_after")))
SAMPLE_ROOT = SNAP_DIR / "samples"
GATE_OUT_DIR = STATE_DIR / "pre_deploy_gate"
SIDECAR_NAME = "mobile_qa.json"
SIDE_BY_SIDE_NAME = "mobile_390_side_by_side.png"
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf",
    "/usr/share/fonts/truetype/nanum/NanumBarunGothicBold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
)
# 빈 하단(스샷) 결함 기준 — 기준 대비 이만큼 늘고 이만큼 비면 결함으로 본다.
EMPTY_BOTTOM_GROW_PCT = 15.0
EMPTY_BOTTOM_MIN_PCT = 45.0


def enabled() -> bool:
    """롤백 스위치. UI_BEFORE_AFTER_SNAP_V1=0 이면 꺼짐."""
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _fmt_mtime(p) -> str:
    try:
        return datetime.fromtimestamp(Path(p).stat().st_mtime).strftime("%m-%d %H:%M")
    except Exception:
        return "-"


def _num(v, default=0):
    try:
        return float(v)
    except Exception:
        return default


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_json(path, data) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


# ═══════════════════ 1) UI 4대 결함 — 기존 지표를 그대로 모아 이름만 붙인다 ═══════════════════
def summarize_defects(js: dict, extra: dict, dead_clicks, click_errors) -> dict:
    """ui_dynamic_gate.JS_CHECK 결과(js) + 보조값(extra) + 클릭 프로브 → 4대 결함 요약(브라우저 없이 시험 가능)."""
    js = js or {}
    extra = extra or {}
    covered = list(js.get("coveredBtns") or [])
    cov_samples = []
    for c in covered[:3]:
        if isinstance(c, dict):
            cov_samples.append(f"{(c.get('btn') or '버튼')}<-{(c.get('by') or '가림')}")
        else:
            cov_samples.append(str(c)[:40])
    dead = [str(x) for x in (dead_clicks or [])] + [str(x) for x in (click_errors or [])]
    overflow = int(_num(extra.get("overflow_px"), 0))
    body_chars = int(_num(extra.get("body_chars"), 0))
    h_scroll = bool(js.get("hScroll")) or overflow > 2
    blank = bool(js.get("blankScreen"))
    defects = {
        "가로스크롤": {"hit": h_scroll, "overflow_px": overflow},
        "버튼가림": {"hit": len(covered) > 0, "count": len(covered), "sample": cov_samples},
        "빈영역": {"hit": blank, "blank_screen": blank, "body_chars": body_chars},
        "무반응": {"hit": len(dead) > 0, "count": len(dead), "sample": dead[:3]},
    }
    keys = [k for k in DEFECT_ORDER if defects[k]["hit"]]
    counts = {
        "가로스크롤": overflow if overflow > 2 else (1 if js.get("hScroll") else 0),
        "버튼가림": len(covered),
        "빈영역": 1 if blank else 0,
        "무반응": len(dead),
    }
    return {
        "ok": True,
        "viewport": f"{VIEWPORT['width']}x{VIEWPORT['height']}",
        "ts": _now_iso(),
        "defects": defects,
        "defect_keys": keys,
        "defect_counts": counts,
        "defect_count": len(keys),
        "raw": {
            "h_scroll": bool(js.get("hScroll")),
            "covered_btns": len(covered),
            "blank_screen": blank,
            "dead_clicks": [str(x) for x in (dead_clicks or [])][:8],
            "click_errors": [str(x) for x in (click_errors or [])][:8],
            "body_chars": body_chars,
        },
    }


def regression_defects(prev_probe, after_probe) -> dict:
    """직전 기준(prev_probe) 대비 새로 생기거나 심해진 4대 결함. 기준이 없으면 통과(기준만 저장)."""
    after_probe = after_probe or {}
    after_keys = [k for k in DEFECT_ORDER if k in set(after_probe.get("defect_keys") or [])]
    after_counts = after_probe.get("defect_counts") or {}
    if not isinstance(prev_probe, dict) or "defect_keys" not in prev_probe:
        return {"has_baseline": False, "new": [], "worse": [], "fixed": [],
                "ongoing": after_keys, "blockers": [], "ok": True}
    prev_keys = [k for k in DEFECT_ORDER if k in set(prev_probe.get("defect_keys") or [])]
    prev_counts = prev_probe.get("defect_counts") or {}
    new = [k for k in after_keys if k not in prev_keys]
    worse = [k for k in after_keys if k in prev_keys and _num(after_counts.get(k)) > _num(prev_counts.get(k))]
    fixed = [k for k in prev_keys if k not in after_keys]
    ongoing = [k for k in after_keys if k in prev_keys]
    blockers = [k for k in DEFECT_ORDER if k in set(new) or k in set(worse)]
    return {"has_baseline": True, "new": new, "worse": worse, "fixed": fixed,
            "ongoing": ongoing, "blockers": blockers, "ok": len(blockers) == 0}


def probe_page(page) -> dict:
    """이미 열려 있는 390×844 페이지에서 UI 4대 결함을 잰다(크롬을 새로 띄우지 않는다).
    기존 부품 그대로: ui_dynamic_gate.JS_CHECK + test_clickable_buttons."""
    import ui_dynamic_gate as _udg
    js = page.evaluate(
        _udg.JS_CHECK,
        [_udg.FORBIDDEN_DEBUG, _udg.PRIV_WORDS, False, _udg.WEIRD_SCREEN_WORDS, False, False],
    )
    extra = page.evaluate(
        "() => ({overflow_px: Math.max(0, document.documentElement.scrollWidth - window.innerWidth), "
        "body_chars: ((document.body && document.body.innerText) || '').trim().length})"
    ) or {}
    click_errs, dead = _udg.test_clickable_buttons(page, probe20=True)
    return summarize_defects(js or {}, extra, dead, click_errs)


# ═══════════════════ 2) 사진 2장 비교 — 픽셀 차이 점수 + 나란히 사진(PIL) ═══════════════════
def _load_rgb(path):
    from PIL import Image
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def _empty_bottom_pct(im) -> float:
    """스샷 아래쪽에 '내용 없는 바탕'이 몇 % 인지(가장 흔한 바탕색과 다른 픽셀이 0.4% 미만인 줄을 빈 줄로 본다)."""
    import numpy as np
    a = np.asarray(im, dtype=np.int16)
    h, _w = a.shape[:2]
    samp = a[::6, ::6].reshape(-1, 3)
    key = samp[:, 0].astype(np.int32) * 65536 + samp[:, 1].astype(np.int32) * 256 + samp[:, 2].astype(np.int32)
    vals, cnts = np.unique(key, return_counts=True)
    top_k = int(vals[int(np.argmax(cnts))])
    top_c = int(cnts.max())
    # 맨 아래줄 색이 전체 최빈색과 비슷한 빈도(동률 포함)면 그 색을 바탕색으로 본다(흰 바탕 vs 검은 상자 동률 대비).
    brow = a[-1, ::6]
    bkey = brow[:, 0].astype(np.int32) * 65536 + brow[:, 1].astype(np.int32) * 256 + brow[:, 2].astype(np.int32)
    bvals, bcnts = np.unique(bkey, return_counts=True)
    bk = int(bvals[int(np.argmax(bcnts))])
    k = bk if int((key == bk).sum()) >= 0.85 * top_c else top_k
    bg = np.array([(k >> 16) & 255, (k >> 8) & 255, k & 255], dtype=np.int16)
    diff = np.abs(a - bg).max(axis=2) > 24
    row_frac = diff.mean(axis=1)
    content = np.where(row_frac > 0.004)[0]
    if len(content) == 0:
        return 100.0
    bottom = int(content[-1]) + 1
    return round(100.0 * (1.0 - bottom / float(h)), 1)


def _load_font(size: int):
    from PIL import ImageFont
    for fp in FONT_CANDIDATES:
        try:
            if Path(fp).is_file():
                return ImageFont.truetype(fp, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def build_side_by_side(before_path, after_path, out_path, *, left_title="고치기 전(기준)",
                       right_title="지금(고친 뒤)", footer="") -> str:
    """고치기 전 | 지금 사진 2장을 나란히 붙인다(퓨어 화이트 모노 · 한글 폰트). 브라우저 없이 만든다."""
    from PIL import Image, ImageDraw
    after_im = _load_rgb(after_path)
    before_im = _load_rgb(before_path) if (before_path and Path(before_path).is_file()) else None
    w, h = after_im.size
    if before_im is not None and before_im.size != (w, h):
        before_im = before_im.resize((w, h), Image.LANCZOS)
    margin = max(20, int(w * 0.036))
    gap = margin
    header = max(64, int(h * 0.05))
    footer_h = max(56, int(h * 0.04)) if footer else 0
    canvas_w = margin * 2 + w * 2 + gap
    canvas_h = margin + header + h + footer_h + margin
    canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    f_title = _load_font(max(24, int(w * 0.04)))
    f_foot = _load_font(max(18, int(w * 0.03)))
    f_big = _load_font(max(20, int(w * 0.036)))
    ink = (17, 24, 39)
    sub = (107, 114, 128)
    line = (229, 231, 235)
    soft = (243, 244, 246)
    x_l = margin
    x_r = margin + w + gap
    y_img = margin + header
    y_text = margin + max(0, (header - int(w * 0.04) * 2) // 2)
    draw.text((x_l, y_text), left_title, font=f_title, fill=ink)
    draw.text((x_r, y_text), right_title, font=f_title, fill=ink)
    if before_im is not None:
        canvas.paste(before_im, (x_l, y_img))
    else:
        draw.rectangle([x_l, y_img, x_l + w, y_img + h], fill=soft)
        draw.multiline_text((x_l + w // 2, y_img + h // 2),
                            "기준 사진 없음\n이번이 첫 기준 촬영입니다", font=f_big, fill=sub,
                            anchor="mm", align="center", spacing=10)
    canvas.paste(after_im, (x_r, y_img))
    draw.rectangle([x_l, y_img, x_l + w, y_img + h], outline=line, width=2)
    draw.rectangle([x_r, y_img, x_r + w, y_img + h], outline=line, width=2)
    if footer:
        fy = y_img + h + int(footer_h * 0.32)
        draw.line([(margin, fy - int(footer_h * 0.22)), (canvas_w - margin, fy - int(footer_h * 0.22))], fill=line, width=2)
        draw.text((margin, fy), footer, font=f_foot, fill=(55, 65, 81))
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, format="PNG", optimize=True)
    return str(out)


def compare_png(before_path, after_path, side_by_side_path=None, *, app=None) -> dict:
    """사진 2장(390×844)의 픽셀 차이 점수(0=같음, 100=완전 다름)와 나란히 사진을 만든다."""
    import numpy as np
    from PIL import Image
    bp = Path(before_path)
    ap = Path(after_path)
    if not bp.is_file() or not ap.is_file():
        return {"ok": False, "error": "사진 파일이 없습니다"}
    before_im = _load_rgb(bp)
    after_im = _load_rgb(ap)
    size_match = before_im.size == after_im.size
    after_cmp = after_im if size_match else after_im.resize(before_im.size, Image.LANCZOS)
    a = np.asarray(before_im, dtype=np.int16)
    b = np.asarray(after_cmp, dtype=np.int16)
    d = np.abs(a - b)
    mean_abs = float(d.mean())
    diff_score = round(100.0 * mean_abs / 255.0, 2)
    pix = d.max(axis=2) > 24
    changed_pct = round(100.0 * float(pix.mean()), 2)
    h = int(pix.shape[0])
    bands = []
    for i in range(8):
        y0 = i * h // 8
        y1 = (i + 1) * h // 8
        bands.append(round(100.0 * float(pix[y0:y1].mean()), 1))
    hot_idx = max(range(8), key=lambda i: bands[i])
    out = {
        "ok": True,
        "before": {"path": str(bp), "size": list(before_im.size), "mtime": _fmt_mtime(bp)},
        "after": {"path": str(ap), "size": list(after_im.size), "mtime": _fmt_mtime(ap)},
        "size_match": size_match,
        "diff_score": diff_score,
        "changed_pct": changed_pct,
        "mean_abs_diff": round(mean_abs, 2),
        "band_changed_pct": bands,
        "hotspot": {"band": hot_idx + 1, "pct": bands[hot_idx]},
        "empty_bottom_before_pct": _empty_bottom_pct(before_im),
        "empty_bottom_after_pct": _empty_bottom_pct(after_im),
    }
    if side_by_side_path:
        footer = (f"픽셀 차이 {diff_score} / 100  ·  바뀐 픽셀 {changed_pct}%  ·  "
                  f"가장 많이 바뀐 곳: 위에서 {hot_idx + 1}/8칸 ({bands[hot_idx]}%)")
        build_side_by_side(bp, ap, side_by_side_path,
                           left_title=f"고치기 전(기준) · {_fmt_mtime(bp)}",
                           right_title=f"지금(고친 뒤) · {_fmt_mtime(ap)}",
                           footer=footer)
        out["side_by_side"] = str(side_by_side_path)
    return out


# ═══════════════════ 3) pre_deploy_ui_gate 훅 — 결과에 전/후 비교를 붙이고 회귀를 차단 ═══════════════════
def attach_mobile_before_after(app, app_out, ui_result) -> dict:
    """pre_deploy_ui_gate.run_playwright_checks 결과에 휴대폰 전/후 사진 비교·4대 결함 회귀 차단을 붙인다.
    새 결함(회귀)이면 mobile_390.ok 와 ui_result['ok'] 를 False 로 내려 배포를 막는다."""
    app_out = Path(app_out)
    viewports = (ui_result or {}).get("viewports") or {}
    mvp = viewports.get(VIEWPORT_NAME)
    if not isinstance(mvp, dict):
        return {"ok": True, "skipped": True, "why": "mobile_390 결과 없음"}
    probe = mvp.get("mobile_probe")
    if not isinstance(probe, dict) or not probe.get("ok"):
        return {"ok": True, "skipped": True, "why": "mobile_probe 없음"}
    before_png = app_out / f"{VIEWPORT_NAME}_before.png"
    after_png = app_out / f"{VIEWPORT_NAME}_after.png"
    sbs_png = app_out / SIDE_BY_SIDE_NAME
    sidecar = app_out / SIDECAR_NAME
    prev = _read_json(sidecar)
    prev_probe = prev.get("probe") if isinstance(prev, dict) else None
    reg = regression_defects(prev_probe, probe)
    diff = None
    if before_png.is_file() and after_png.is_file():
        try:
            diff = compare_png(before_png, after_png, sbs_png, app=app)
        except Exception as exc:  # 사진 비교 실패로 기존 게이트를 막지 않는다
            diff = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    blockers = list(reg.get("blockers") or [])
    if isinstance(diff, dict) and diff.get("ok"):
        # 빈 영역(스샷): 기준보다 빈 하단이 15%p 이상 늘고 45% 를 넘으면 새 결함으로 본다.
        if prev_probe is not None:
            eb_b = _num(diff.get("empty_bottom_before_pct"), 0.0)
            eb_a = _num(diff.get("empty_bottom_after_pct"), 0.0)
            if eb_a - eb_b >= EMPTY_BOTTOM_GROW_PCT and eb_a >= EMPTY_BOTTOM_MIN_PCT:
                if "빈영역" not in blockers:
                    blockers.append("빈영역")
                if "빈영역" not in reg["new"]:
                    reg["new"].append("빈영역")
    ok = len(blockers) == 0
    mqa = {
        "ok": ok,
        "baseline": bool(reg.get("has_baseline")),
        "new_defects": reg.get("new") or [],
        "worse_defects": reg.get("worse") or [],
        "fixed_defects": reg.get("fixed") or [],
        "ongoing_defects": reg.get("ongoing") or [],
        "blockers": blockers,
        "defect_count": probe.get("defect_count", 0),
        "defect_keys": probe.get("defect_keys") or [],
        "defects": probe.get("defects") or {},
        "diff": diff,
        "side_by_side": str(sbs_png) if isinstance(diff, dict) and diff.get("ok") else None,
        "rollback_env": ENV_FLAG + "=0",
    }
    mvp["mobile_qa"] = mqa
    if not ok:
        mvp["ok"] = False
        ui_result["ok"] = False
    try:
        _write_json(sidecar, {"ts": _now_iso(), "app": app, "probe": probe,
                              "screenshot": after_png.name if after_png.is_file() else None})
    except Exception:
        pass
    return mqa


# ═══════════════════ 4) 라이브 1회 촬영 + 명령줄 ═══════════════════
def _app_info(app: str) -> dict:
    try:
        import pre_deploy_ui_gate as _pdg
        cfg = dict((_pdg.APPS or {}).get(app) or {})
        return {
            "label": cfg.get("label", app),
            "url": cfg.get("live_url") or cfg.get("staging_url"),
            "gate_dir": Path(_pdg.GATE_OUT_DIR) / app,
        }
    except Exception:
        return {"label": app, "url": None, "gate_dir": GATE_OUT_DIR / app}


def _gate_lock_cm():
    try:
        from zr_modules import ui_gate_share as _ugs
        return _ugs.gate_lock(timeout=30)
    except Exception:
        return contextlib.nullcontext()


def _capture_once(url: str, after_path: Path, wait_ms: int = 1200) -> dict:
    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and Path("/home/fred9303/.cache/ms-playwright").exists():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"
    # 261228: 브라우저 세션은 정본 진입점(app_deep_qa._pw_session) 한 곳에서만 연다 — 직접 기동(FW-001·DYN-004) 금지.
    from app_deep_qa import _pw_session
    with _pw_session() as p:
        browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(viewport=dict(VIEWPORT), device_scale_factor=2,
                                      is_mobile=True, has_touch=True)
            try:
                import pre_deploy_ui_gate as _pdg
                _pdg._add_unlock_cookie(ctx)  # 잠금 앱은 서버 서명 쿠키(기존 부품 그대로)
            except Exception:
                pass
            page = ctx.new_page()
            resp = page.goto(url, wait_until="domcontentloaded", timeout=15000)
            try:
                page.wait_for_load_state("networkidle", timeout=4000)
            except Exception:
                pass
            page.wait_for_timeout(wait_ms)
            after_path.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(after_path), full_page=False)
            probe = probe_page(page)
            probe["http"] = resp.status if resp else 0
            ctx.close()
            return probe
        finally:
            browser.close()


def _capture_live(url: str, after_path: Path, wait_ms: int = 1200) -> dict:
    """공용 크롬 락(ui_dynamic_gate 와 같은 파일) 아래에서 크롬 1번만 띄운다 — 잠금 대기 30초 × 최대 2회."""
    last = None
    for _attempt in range(2):
        try:
            with _gate_lock_cm():
                return _capture_once(url, after_path, wait_ms=wait_ms)
        except TimeoutError as exc:
            last = exc
    raise TimeoutError(str(last) if last else "chromium lock busy")


def _print_summary(res: dict) -> None:
    d = res.get("defects") or {}
    diff = res.get("diff") or {}
    keys = res.get("defect_keys") or []
    diff_txt = (f"고치기 전/후 차이 {diff.get('diff_score')}/100 · 바뀐 픽셀 {diff.get('changed_pct')}%"
                if isinstance(diff, dict) and diff.get("ok") else "기준 사진 없음(첫 기준)")
    print(f"결론: {res.get('label') or res.get('name')} 휴대폰 390×844 눈검수 완료 — "
          f"4대 결함 {res.get('defect_count', 0)}건({', '.join(DEFECT_LABELS.get(k, k) for k in keys) or '없음'}) · {diff_txt}")
    parts = []
    if "가로스크롤" in d:
        parts.append(f"가로스크롤 {d['가로스크롤'].get('overflow_px', 0)}px")
    if "버튼가림" in d:
        parts.append(f"버튼가림 {d['버튼가림'].get('count', 0)}개")
    if "빈영역" in d:
        parts.append(f"빈영역 {'예' if d['빈영역'].get('hit') else '아니오'}({d['빈영역'].get('body_chars', 0)}자)")
    if "무반응" in d:
        parts.append(f"무반응 {d['무반응'].get('count', 0)}건")
    if isinstance(diff, dict) and diff.get("ok"):
        parts.append(f"빈 하단 {diff.get('empty_bottom_before_pct')}%→{diff.get('empty_bottom_after_pct')}%")
    print("실측: " + " · ".join(parts))
    files = res.get("files") or {}
    print(f"파일: 나란히 {res.get('side_by_side') or files.get('side_by_side') or '-'} · "
          f"지금 {files.get('after', '-')} · 기준 {files.get('before', '-')}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="휴대폰(390×844) 고치기 전/후 사진 2장 자동 눈검수 (261228-IDEA4)")
    ap.add_argument("--app", help="pre_deploy_ui_gate 앱 이름(예: shift, music, study, invest)")
    ap.add_argument("--url", help="읽기 전용으로 촬영할 주소")
    ap.add_argument("--name", help="샘플 이름(기본: app 이름)")
    ap.add_argument("--before", help="기준(고치기 전) 사진 경로")
    ap.add_argument("--pair", nargs=2, metavar=("BEFORE", "AFTER"), help="브라우저 없이 사진 2장만 비교")
    ap.add_argument("--out", help="샘플 저장 폴더(기본: state/mobile_before_after/samples/<시각>_<이름>)")
    ap.add_argument("--wait", type=int, default=1200, help="페이지 로딩 뒤 대기(ms)")
    ap.add_argument("--strict", action="store_true", help="기존 결함이 1건이라도 있으면 rc=1")
    ap.add_argument("--json", action="store_true", help="결과 JSON 출력")
    args = ap.parse_args(argv)

    if not enabled():
        print(f"[꺼짐] {ENV_FLAG}=0 — 휴대폰 전/후 눈검수를 건너뜁니다. (롤백 스위치)")
        return 0

    if args.pair:
        before_p, after_p = Path(args.pair[0]), Path(args.pair[1])
        name = args.name or after_p.stem
        out_dir = Path(args.out) if args.out else SAMPLE_ROOT / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{name}"
        out_dir.mkdir(parents=True, exist_ok=True)
        sbs = out_dir / "side_by_side.png"
        diff = compare_png(before_p, after_p, sbs)
        res = {"ok": bool(diff.get("ok")), "mode": "pair", "name": name, "ts": _now_iso(),
               "diff": diff, "side_by_side": str(sbs) if diff.get("ok") else None,
               "files": {"before": str(before_p), "after": str(after_p)}}
        _write_json(out_dir / "result.json", res)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            _print_summary(res)
        return 0 if res["ok"] else 1

    url = args.url
    label = args.name
    gate_dir = None
    if args.app:
        info = _app_info(args.app)
        url = url or info.get("url")
        label = label or info.get("label") or args.app
        gate_dir = info.get("gate_dir")
    if not url:
        ap.error("--app 또는 --url 중 하나가 필요합니다")
    name = args.name or args.app or "screen"
    out_dir = Path(args.out) if args.out else SAMPLE_ROOT / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{name}"
    out_dir.mkdir(parents=True, exist_ok=True)
    after_png = out_dir / "after.png"
    try:
        probe = _capture_live(url, after_png, wait_ms=args.wait)
    except TimeoutError as exc:
        print(f"[대기] 다른 크롬 검수가 실행 중이라 30초×2 안에 못 들어갔어요: {exc}")
        return 4

    before_src = Path(args.before) if args.before else (Path(gate_dir) / f"{VIEWPORT_NAME}_after.png" if gate_dir else None)
    before_copy = None
    diff = None
    sbs_png = out_dir / "side_by_side.png"
    if before_src and before_src.is_file():
        import shutil
        before_copy = out_dir / "before.png"
        if before_src.resolve() != before_copy.resolve():
            shutil.copy2(before_src, before_copy)
        else:
            before_src = before_copy
        diff = compare_png(before_copy, after_png, sbs_png)
    else:
        build_side_by_side(None, after_png, sbs_png,
                           left_title="고치기 전(기준)",
                           right_title=f"지금(고친 뒤) · {_fmt_mtime(after_png)}",
                           footer="기준 사진 없음 — 이번 사진을 첫 기준으로 저장하면 다음 판부터 차이를 잽니다")
        diff = {"ok": False, "skipped": True, "why": "기준 사진 없음(첫 기준)"}

    res = {
        "ok": bool(probe.get("ok")),
        "mode": "live",
        "name": name,
        "label": label or name,
        "app": args.app,
        "url": url,
        "ts": _now_iso(),
        "viewport": "390x844",
        "defect_count": probe.get("defect_count", 0),
        "defect_keys": probe.get("defect_keys") or [],
        "defects": probe.get("defects") or {},
        "probe": probe,
        "before_source": str(before_src) if before_src and before_src.is_file() else None,
        "diff": diff,
        "side_by_side": str(sbs_png),
        "files": {"after": str(after_png), "before": str(before_copy) if before_copy else None,
                  "side_by_side": str(sbs_png)},
    }
    _write_json(out_dir / "result.json", res)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        _print_summary(res)
    if not res["ok"]:
        return 1
    if args.strict and res["defect_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
