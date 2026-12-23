#!/usr/bin/env python3
"""yt_ocr_diagram_gate.py — 0토큰 2단 OCR/도식/수식 판별기 + dHash 중복 필터.

설계 정본: REPLY_ASK_2026-12-21_5년유지보수_유튜브파이프라인_무혼선설계_심층자문.md §3-1
롤백: YT_PIPE_V2=0 또는 YT_OCR_GATE_V2=0 이면 기존 단순 tesseract 모드로 폴백
      (이미지 이동·정제 큐 적재 없음).

의존성: PIL + numpy + tesseract CLI(kor+eng). cv2/pytesseract 가 있으면
        Hough 검출에 활용하고, 없으면 numpy 투영 기반 직선 추정으로 폴백한다.
        (N100 실측 2026-12-21: cv2/pytesseract 없음, tesseract 5.5 kor+eng 있음)
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from PIL import Image

MATH_VTT_KW = re.compile(
    r"(공식|미분|적분|비례|반비례|선도|그래프|회로|단면|응력|변형률|엔트로피|효율|법칙|방정식|지지선|저항선|추세선|이평선|FVG|오더블록)"
)
MATH_ARTIFACT_RE = re.compile(r"([=±×÷≠≤≥∑∫√Δηστμπ]|(?:\b[a-zA-Z]\s*/\s*[a-zA-Z]\b)|(?:\^[0-9\-]))")
REFINE_QUEUE = Path(os.getenv("YT_REFINE_QUEUE", str(Path.home() / ".hermes/state/ocr_refine_queue.jsonl")))
TRASH_STAGING = Path(os.getenv("YT_TRASH_STAGING", str(Path.home() / ".hermes/state/yt_trash_staging")))

# 설계 §3-1 임계치
EDGE_DENSITY_MIN = 0.018
HOUGH_SHAPES_MIN = 4
PURE_MEAN_CONF_MIN = 72.0
MATH_RISK_MIN = 0.25
LOW_CONF = 68.0
DHASH_DUP_MAX_DIST = 6


def env_enabled() -> bool:
    return os.getenv("YT_PIPE_V2", "1") != "0" and os.getenv("YT_OCR_GATE_V2", "1") != "0"


@dataclass
class SlideVerdict:
    classification: str  # PURE_TEXT_SLIDE | MATH_SLIDE_REFINE | DIAGRAM_OR_CHART | DUPLICATE_SKIP
    mean_ocr_conf: float
    text_box_cov: float
    non_text_edge_density: float
    hough_shapes: int
    ink_ratio: float
    math_risk_score: float
    ocr_text: str
    dhash_hex: str

    def to_dict(self) -> dict:
        return asdict(self)


def compute_dhash(gray, hash_size: int = 8) -> int:
    """gray: 2D numpy 배열 또는 PIL 이미지. 64bit dHash."""
    if isinstance(gray, Image.Image):
        img = gray.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
        arr = np.asarray(img, dtype=np.float32)
    else:
        img = Image.fromarray(np.asarray(gray).astype(np.uint8)).resize(
            (hash_size + 1, hash_size), Image.Resampling.LANCZOS
        )
        arr = np.asarray(img, dtype=np.float32)
    diff = arr[:, 1:] > arr[:, :-1]
    val = 0
    for bit in diff.flatten():
        val = (val << 1) | int(bit)
    return val


def hamming_dist(h1: int, h2: int) -> int:
    return (int(h1) ^ int(h2)).bit_count()


def parse_tsv(tsv_text: str) -> list[dict]:
    """tesseract TSV 출력 → [{text, conf, left, top, width, height}]"""
    rows = []
    if not tsv_text.strip():
        return rows
    reader = csv.DictReader(io.StringIO(tsv_text), delimiter="\t", quoting=csv.QUOTE_NONE)
    for r in reader:
        try:
            txt = (r.get("text") or "").strip()
            conf = float(r.get("conf") or -1)
            if not txt or conf < 0:
                continue
            rows.append(
                {
                    "text": txt,
                    "conf": conf,
                    "left": int(float(r.get("left") or 0)),
                    "top": int(float(r.get("top") or 0)),
                    "width": int(float(r.get("width") or 0)),
                    "height": int(float(r.get("height") or 0)),
                }
            )
        except (ValueError, TypeError):
            continue
    return rows


def run_tesseract_tsv(img_path: Path, lang: str = "kor+eng", timeout: int = 20) -> list[dict]:
    exe = shutil.which("tesseract")
    if not exe:
        return []
    try:
        proc = subprocess.run(
            [exe, str(img_path), "stdout", "-l", lang, "--psm", "6", "tsv"],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return []
    if proc.returncode != 0:
        return []
    return parse_tsv(proc.stdout)


def _edge_map(gray: np.ndarray) -> np.ndarray:
    """Sobel 근사 그래디언트 엣지 (bool). cv2 Canny 폴백."""
    g = gray.astype(np.float32)
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = g[:, 2:] - g[:, :-2]
    gy[1:-1, :] = g[2:, :] - g[:-2, :]
    mag = np.hypot(gx, gy)
    return mag > 90.0


def _count_long_straight_runs(edges: np.ndarray) -> int:
    """cv2 없을 때: 행/열 투영에서 긴 직선 구간 수를 센다 (Hough 근사)."""
    h, w = edges.shape
    min_len = max(24, int(min(w, h) * 0.08))
    count = 0
    # 가로선: 한 행에서 연속 엣지 런이 min_len 이상
    for axis_edges, limit in ((edges, w), (edges.T, h)):
        for line in axis_edges:
            run = 0
            best = 0
            for v in line:
                run = run + 1 if v else 0
                if run > best:
                    best = run
            if best >= min_len:
                count += 1
    # 인접 행/열의 같은 선이 중복 집계되므로 대략 절반으로 정규화하되 최소 보존
    return count


def _hough_shapes(gray: np.ndarray, non_text_edges: np.ndarray) -> int:
    try:
        import cv2  # type: ignore

        h, w = gray.shape
        edge_u8 = (non_text_edges.astype(np.uint8)) * 255
        lines = cv2.HoughLinesP(
            edge_u8, 1, np.pi / 180, threshold=70,
            minLineLength=int(min(w, h) * 0.08), maxLineGap=10,
        )
        n_lines = 0 if lines is None else len(lines)
        circles = cv2.HoughCircles(
            cv2.GaussianBlur(gray, (5, 5), 0), cv2.HOUGH_GRADIENT, dp=1.2,
            minDist=max(20, min(w, h) // 10), param1=120, param2=40,
            minRadius=12, maxRadius=max(13, min(w, h) // 3),
        )
        n_circles = 0 if circles is None else circles.shape[1]
        return int(n_lines + n_circles * 2)
    except Exception:
        # 폴백: 두꺼운 선은 2~3행에 걸쳐 잡히므로 3으로 나눠 선 개수로 근사
        raw = _count_long_straight_runs(non_text_edges)
        return int(round(raw / 3.0))


def classify_slide_stage1(
    img_path: Path,
    vtt_context: str = "",
    prev_dhash: int | None = None,
    tsv_rows: list[dict] | None = None,
) -> tuple[SlideVerdict, int]:
    img_path = Path(img_path)
    if not img_path.exists():
        raise RuntimeError(f"IMAGE_READ_FAIL:{img_path}")
    with Image.open(img_path) as im:
        gray_img = im.convert("L")
    gray = np.asarray(gray_img)
    h, w = gray.shape[:2]
    area = float(max(1, h * w))

    cur_dhash = compute_dhash(gray)
    if prev_dhash is not None and hamming_dist(cur_dhash, prev_dhash) <= DHASH_DUP_MAX_DIST:
        return SlideVerdict(
            classification="DUPLICATE_SKIP", mean_ocr_conf=0.0, text_box_cov=0.0,
            non_text_edge_density=0.0, hough_shapes=0, ink_ratio=0.0,
            math_risk_score=0.0, ocr_text="", dhash_hex=f"{cur_dhash:016x}",
        ), cur_dhash

    rows = tsv_rows if tsv_rows is not None else run_tesseract_tsv(img_path)
    words, confs = [], []
    text_mask = np.zeros((h, w), dtype=bool)
    text_area = 0.0
    isolated_tokens = 0
    for r in rows:
        t, c = r["text"], r["conf"]
        words.append(t)
        confs.append(c)
        if len(t) == 1 and re.match(r"[A-Za-z0-9=/\-+]", t):
            isolated_tokens += 1
        if c >= 40:
            x, y, bw, bh = r["left"], r["top"], r["width"], r["height"]
            x0, y0 = max(0, x - 3), max(0, y - 3)
            x1, y1 = min(w, x + bw + 3), min(h, y + bh + 3)
            if x1 > x0 and y1 > y0:
                text_mask[y0:y1, x0:x1] = True
                text_area += float(bw * bh)

    ocr_text = " ".join(words)
    mean_conf = sum(confs) / len(confs) if confs else 0.0
    text_box_cov = min(1.0, text_area / area)

    edges = _edge_map(gray)
    non_text_edges = edges & ~text_mask
    non_text_edge_density = float(np.count_nonzero(non_text_edges)) / area
    hough_shapes = _hough_shapes(gray, non_text_edges)

    bg_median = float(np.median(gray))
    ink_ratio = float(np.count_nonzero(np.abs(gray.astype(np.float32) - bg_median) > 28.0)) / area

    iso_ratio = isolated_tokens / max(1, len(words))
    has_math_sym = 0.25 if MATH_ARTIFACT_RE.search(ocr_text) else 0.0
    has_vtt_math = 0.20 if MATH_VTT_KW.search(vtt_context or "") else 0.0
    low_conf_penalty = 0.25 if (len(words) >= 5 and mean_conf < LOW_CONF) else 0.0
    math_risk = min(1.0, iso_ratio * 0.6 + has_math_sym + has_vtt_math + low_conf_penalty)

    if (
        non_text_edge_density >= EDGE_DENSITY_MIN
        or hough_shapes >= HOUGH_SHAPES_MIN
        or (text_box_cov < 0.18 and ink_ratio > 0.08)
    ):
        cls = "DIAGRAM_OR_CHART"
    elif math_risk >= MATH_RISK_MIN or (mean_conf < LOW_CONF and has_vtt_math > 0):
        cls = "MATH_SLIDE_REFINE"
    else:
        cls = "PURE_TEXT_SLIDE"

    return SlideVerdict(
        classification=cls,
        mean_ocr_conf=round(mean_conf, 1),
        text_box_cov=round(text_box_cov, 4),
        non_text_edge_density=round(non_text_edge_density, 4),
        hough_shapes=int(hough_shapes),
        ink_ratio=round(ink_ratio, 4),
        math_risk_score=round(math_risk, 3),
        ocr_text=ocr_text,
        dhash_hex=f"{cur_dhash:016x}",
    ), cur_dhash


def _unique_staging_path(prefix: str, name: str) -> Path:
    TRASH_STAGING.mkdir(parents=True, exist_ok=True)
    dst = TRASH_STAGING / f"{prefix}_{int(time.time())}_{name}"
    n = 1
    while dst.exists():
        dst = TRASH_STAGING / f"{prefix}_{int(time.time())}_{n}_{name}"
        n += 1
    return dst


def enqueue_refine_job(job: dict) -> bool:
    """같은 img_path 의 PENDING 잡이 이미 있으면 중복 적재하지 않는다."""
    REFINE_QUEUE.parent.mkdir(parents=True, exist_ok=True)
    if REFINE_QUEUE.exists():
        for line in REFINE_QUEUE.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                old = json.loads(line)
            except json.JSONDecodeError:
                continue
            if old.get("img_path") == job.get("img_path") and old.get("status") == "PENDING":
                return False
    with REFINE_QUEUE.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(job, ensure_ascii=False) + "\n")
    return True


def apply_verdict(
    img_path: Path,
    ocr_out_md: Path,
    verdict: SlideVerdict,
    video_id: str,
    category: str,
    ts_sec: int,
    move_image: bool = True,
) -> dict:
    """판정 적용. 반환: {action, queued, moved_to}"""
    img_path, ocr_out_md = Path(img_path), Path(ocr_out_md)
    if not env_enabled():
        ocr_out_md.parent.mkdir(parents=True, exist_ok=True)
        ocr_out_md.write_text(verdict.ocr_text + "\n", encoding="utf-8")
        return {"action": "BYPASS_ENV_OFF", "queued": False, "moved_to": None}

    if verdict.classification == "DUPLICATE_SKIP":
        moved = None
        if move_image and img_path.exists():
            moved = _unique_staging_path("dup", img_path.name)
            shutil.move(str(img_path), str(moved))
        return {"action": "DUPLICATE_SKIP", "queued": False, "moved_to": str(moved) if moved else None}

    header = f"<!-- video_id={video_id} ts={ts_sec}s class={verdict.classification} conf={verdict.mean_ocr_conf} -->\n"
    ocr_out_md.parent.mkdir(parents=True, exist_ok=True)
    ocr_out_md.write_text(header + verdict.ocr_text + "\n", encoding="utf-8")

    moved = None
    queued = False
    if verdict.classification == "PURE_TEXT_SLIDE":
        if move_image and img_path.exists():
            moved = _unique_staging_path("txt", img_path.name)
            shutil.move(str(img_path), str(moved))
    elif verdict.classification == "MATH_SLIDE_REFINE" or (
        verdict.classification == "DIAGRAM_OR_CHART" and category in ("공부", "투자")
    ):
        queued = enqueue_refine_job(
            {
                "ts": int(time.time()), "video_id": video_id, "category": category,
                "class": verdict.classification, "img_path": str(img_path),
                "ocr_md": str(ocr_out_md), "status": "PENDING",
            }
        )
    return {"action": verdict.classification, "queued": queued, "moved_to": str(moved) if moved else None}


def main() -> int:
    ap = argparse.ArgumentParser(description="0토큰 OCR/도식 2단 판별 게이트")
    ap.add_argument("--image", required=True)
    ap.add_argument("--vtt-context", default="")
    ap.add_argument("--prev-dhash", default="", help="16진 dHash (중복 비교용)")
    ap.add_argument("--ocr-out", default="")
    ap.add_argument("--video-id", default="video")
    ap.add_argument("--category", default="")
    ap.add_argument("--ts", type=int, default=0)
    ap.add_argument("--apply", action="store_true", help="판정 적용(이미지 이동/큐 적재)")
    args = ap.parse_args()

    prev = int(args.prev_dhash, 16) if args.prev_dhash else None
    verdict, _ = classify_slide_stage1(Path(args.image), args.vtt_context, prev)
    out = {"enabled": env_enabled(), "verdict": verdict.to_dict()}
    if args.apply:
        ocr_out = Path(args.ocr_out) if args.ocr_out else Path(args.image).with_suffix(".ocr.md")
        out["apply"] = apply_verdict(Path(args.image), ocr_out, verdict, args.video_id, args.category, args.ts)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
