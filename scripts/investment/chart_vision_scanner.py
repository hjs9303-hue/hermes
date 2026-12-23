"""Shared image-analysis entry points; model selection remains in the proxy."""
import asyncio
import base64
import io
import re
from pathlib import Path

from PIL import Image, ImageOps


class ChartVisionError(RuntimeError):
    """Incomplete analysis, optionally retaining successfully observed text."""

    def __init__(self, message: str, partial_text: str = ""):
        super().__init__(message)
        self.partial_text = partial_text


_HEADINGS = ("종목/주기", "캔들/이평", "지지/저항", "실전 대응 3원칙")
_GENERIC_IMAGE_HEADINGS = ("이미지 종류", "핵심 내용", "읽을 수 있는 텍스트", "요약")


def _is_generic_image_response(content: str) -> bool:
    """Accept a structured non-chart observation without weakening chart checks."""
    return sum(heading in content for heading in _GENERIC_IMAGE_HEADINGS) >= 2


def _normalize_required_sections(content: str) -> str:
    """Return a usable four-section reply even when a vision model varies headings.

    Vision models frequently split headings such as ``종목`` and ``주기`` into
    separate Markdown blocks.  That is a presentation variation, not a failed
    image analysis, so retain the observations and place them under the bot's
    stable response contract.
    """
    aliases = (
        ("종목/주기", ("종목", "주기", "티커", "시간 프레임", "시간프레임")),
        ("캔들/이평", ("캔들", "이평", "이동평균", "추세")),
        ("지지/저항", ("지지", "저항", "가격대")),
        ("실전 대응 3원칙", ("실전 대응", "실전대응", "3원칙", "대응", "위험 관리", "위험관리")),
    )
    # Some models put every requested label inside one numbered paragraph
    # instead of emitting Markdown headings.  Extract those inline sections
    # before falling back to heading-based parsing.
    inline_labels = "|".join(re.escape(heading) for heading in _HEADINGS)
    inline_matches = list(re.finditer(
        rf"(?:\*{{1,2}})?({inline_labels})(?:\*{{1,2}})?\s*[:：]", content
    ))
    if len({match.group(1) for match in inline_matches}) >= 2:
        inline_sections = {heading: [] for heading in _HEADINGS}
        for index, match in enumerate(inline_matches):
            end = inline_matches[index + 1].start() if index + 1 < len(inline_matches) else len(content)
            value = re.sub(r"^\s*\d+\.\s*", "", content[match.end():end]).strip(" \t\n-*")
            if value:
                inline_sections[match.group(1)].append(value)
        return "\n\n".join(
            f"{heading}\n" + ("\n".join(inline_sections[heading]) or "이미지에서 확인 불가")
            for heading in _HEADINGS
        )

    # Numbered prose headings are common in otherwise successful replies.
    # Promote them to normal headings before applying the alias classifier so
    # that observations are not all placed under the first section followed
    # by contradictory "이미지에서 확인 불가" placeholders.
    numbered = re.sub(
        r"(?mi)^\s*\d+[.)]\s*"
        r"(종목(?:\s*(?:및|/)\s*주기)?|캔들(?:\s*(?:및|/)\s*(?:이동평균선|이평))?|"
        r"지지(?:\s*(?:및|/)\s*저항선?)?|실전\s*대응\s*3원칙)\s*[:：]?\s*$",
        r"## \1",
        content.strip(),
    )
    blocks = re.split(r"(?m)^\s{0,3}#{1,6}\s+", numbered)
    sections = {heading: [] for heading, _ in aliases}
    unmatched = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        title, _, body = block.partition("\n")
        target = next(
            (heading for heading, words in aliases if any(word in title for word in words)), None
        )
        text = body.strip() if body else title.strip()
        if target:
            if text:
                sections[target].append(text)
        else:
            unmatched.append(block)

    # Plain-text replies have no headings. Keep them instead of throwing away
    # a successful provider response; label only the unknown observations.
    if not any(sections.values()):
        sections[_HEADINGS[0]].append(content.strip())
    elif unmatched:
        sections[_HEADINGS[0]].append("\n".join(unmatched))

    return "\n\n".join(
        f"{heading}\n" + ("\n".join(sections[heading]) or "이미지에서 확인 불가")
        for heading in _HEADINGS
    )


def _image_data_uri(image_path: str) -> str:
    path = Path(image_path)
    if not path.is_file() or not 0 < path.stat().st_size <= 20 * 1024 * 1024:
        raise ChartVisionError("이미지 파일이 없거나 크기가 허용 범위를 벗어났습니다.")
    try:
        with Image.open(path) as source:
            source.verify()
        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1024, 1024))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ChartVisionError("읽을 수 없는 이미지입니다.") from exc


async def analyze_chart_with_vision(
    image_path: str, user_question: str = "", *, workload_type: str = "interactive",
    require_chart_contract: bool = False,
) -> str:
    image_url = await asyncio.to_thread(_image_data_uri, image_path)
    from libs.core.llm_endpoint import dispatcher

    prompt = (
        "당신은 한국어 이미지 이해 도우미입니다. 긴 생각이나 사설을 생략하고 즉시 핵심만 작성하세요. "
        "차트라면 아래 4개 제목 순서로 핵심만 간결히 분석하세요:\n"
        "1. 종목/주기\n2. 캔들/이평\n3. 지지/저항\n4. 실전 대응 3원칙\n\n"
        "차트가 아니라면 이미지 종류, 핵심 내용, 읽을 수 있는 텍스트, 요약의 네 제목으로 답하세요. "
        "이미지에 보이는 사실만 말하고 불명확한 수치는 확인 불가로 표시하세요.\n"
        f"사용자 질문: {user_question[:4000]}"
    )
    try:
        result = await dispatcher.call(
            task_type="investment_image", prompt=prompt, image_url=image_url,
            workload_type=workload_type, max_tokens=4096,
        )
        if not isinstance(result, dict) or result.get("error"):
            raise ChartVisionError("이미지 분석 공급자 호출에 실패했습니다.")
        content = result.get("choices", [])[0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ChartVisionError("이미지 분석 결과가 비어 있습니다.")
        is_generic_image = _is_generic_image_response(content)
        if is_generic_image and not require_chart_contract:
            return content.strip()
        if not all(heading in content for heading in _HEADINGS):
            content = _normalize_required_sections(content)
        if not all(heading in content for heading in _HEADINGS):
            raise ChartVisionError("이미지 분석 결과가 필수 4개 구역 계약을 충족하지 못했습니다.")
        if content.count("이미지에서 확인 불가") >= 3:
            raise ChartVisionError("이미지 분석 결과에서 확인 가능한 구역이 부족합니다.")
        return content.strip()
    except ChartVisionError:
        raise
    except Exception as exc:
        raise ChartVisionError("이미지 분석 응답을 처리하지 못했습니다.") from exc


def _run_engine(symbol: str) -> dict:
    from analysis.technical.pipeline import run_asset_analysis
    return run_asset_analysis(symbol, timeframe="1d", days=60)


async def analyze_chart_with_vision_and_engine(
    image_path: str, user_question: str = "", symbol: str = "",
    *, workload_type: str = "background", require_chart_contract: bool = False,
) -> str:
    vision = await analyze_chart_with_vision(
        image_path, user_question, workload_type=workload_type,
        require_chart_contract=require_chart_contract,
    )
    if not symbol:
        return vision + "\n\n수치 엔진: 명시된 종목이 없어 실행하지 않았습니다."
    try:
        data = await asyncio.to_thread(_run_engine, symbol)
        if not isinstance(data, dict) or not data or data.get("error"):
            raise ValueError("engine result unavailable")
        summary = _format_engine_result(data)
        if not summary:
            raise ValueError("engine observations unavailable")
        return vision + f"\n\n수치 엔진 ({symbol}, 현재 조회 일봉; 사진 시점과 다를 수 있음)\n" + summary
    except Exception as exc:
        raise ChartVisionError("이미지 분석은 완료했지만 수치 엔진 보강에 실패했습니다.", vision) from exc


def _format_engine_result(data: dict) -> str:
    """Display supplied measurements without inventing performance claims."""
    lines = []
    score = data.get("composite_score", data.get("score_total"))
    if isinstance(score, (int, float)) and not isinstance(score, bool):
        lines.append(f"엔진 점수: {score} (수익 확률 아님)")
    scenario = data.get("scenario")
    verdict = scenario.get("verdict", {}) if isinstance(scenario, dict) else {}
    if isinstance(verdict, dict) and (verdict.get("label") or verdict.get("final")):
        lines.append(f"엔진 판단: {verdict.get('label') or verdict.get('final')}")
    base = scenario.get("base", {}) if isinstance(scenario, dict) else {}
    if isinstance(base, dict):
        for key, label in [("direction", "방향"), ("support", "지지"), ("resistance", "저항")]:
            if base.get(key) is not None:
                lines.append(f"{label}: {base[key]}")
    action = data.get("action_plan")
    if isinstance(action, dict):
        for zone in (action.get("buy_zones") or [])[:2]:
            if isinstance(zone, dict) and zone.get("price") is not None:
                lines.append(f"엔진 진입 후보 가격: {zone['price']}")
        if action.get("stop_loss") is not None:
            lines.append(f"엔진 손절 기준 가격: {action['stop_loss']}")
    bull = scenario.get("bull", {}) if isinstance(scenario, dict) else {}
    if isinstance(bull, dict) and bull.get("invalidation"):
        lines.append(f"무효화 조건: {bull['invalidation']}")
    return "\n".join(lines)
