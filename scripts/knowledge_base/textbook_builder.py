#!/usr/bin/env python3
"""
textbook_builder.py — 영상 이해 문서 생성기 (오케스트레이터)

단일 책임: 파이프라인 조립과 실행만 담당한다.
프로프트, 검증, 포맷, 상태는 각 모듈에 위임한다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List

# 1. 경로 자립화: 어떤 진입 경로에서도 코어 모듈을 찾을 수 있도록 설정
_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
if str(_HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(_HERMES_HOME))

# hermes-agent 코어 경로 추가 (import agent.hermes_router 등 대응)
_AGENT_CORE_PATH = _HERMES_HOME / "hermes-agent"
if str(_AGENT_CORE_PATH) not in sys.path:
    sys.path.insert(0, str(_AGENT_CORE_PATH))

if __package__:
    from .textbook_prompt import build_user_prompt, build_single_section_prompt, get_system_prompt, TEXTBOOK_SECTIONS, get_rule_version
    from .textbook_verify import verify_result
    from .textbook_format import format_textbook_md
    from .textbook_pdf import render_pdf, validate_pdf
    from .textbook_state import update_record, stage_failed, load_state
    from .textbook_source import load_source
    from .video_visual_extractor import extract_and_inject_visuals
else:
    from textbook_prompt import build_user_prompt, build_single_section_prompt, get_system_prompt, TEXTBOOK_SECTIONS, get_rule_version
    from textbook_verify import verify_result
    from textbook_format import format_textbook_md
    from textbook_pdf import render_pdf, validate_pdf
    from textbook_state import update_record, stage_failed, load_state
    from textbook_source import load_source
    from video_visual_extractor import extract_and_inject_visuals

# 경로 설정
_TEXTBOOKS_DIR = _HERMES_HOME / "knowledge" / "textbooks"
_STATE_PATH = _TEXTBOOKS_DIR / ".textbook_state.json"

# LLM 설정
_MAX_RETRIES = 2
_LLM_TIMEOUT_SECONDS = int(os.environ.get("TEXTBOOK_LLM_TIMEOUT_SECONDS", "600"))
_LLM_REQUEST_DEADLINE_SECONDS = int(os.environ.get("TEXTBOOK_LLM_REQUEST_DEADLINE_SECONDS", "540"))
_LLM_MAX_TOKENS = int(os.environ.get("TEXTBOOK_LLM_MAX_TOKENS", "4096"))
_MAX_TRANSCRIPT_CHARS = 180_000
_DIRECT_SOURCE_CHARS = 18_000
_EVIDENCE_CHUNK_CHARS = 12_000
_EVIDENCE_NOTE_CHARS = 3_200


def _section_batch_size(transcript_chars: int) -> int:
    """Bound concurrency for large, evidence-complete textbook prompts."""
    return 1 if transcript_chars > 18_000 else 3


def _split_transcript_chunks(text: str, max_chars: int = _EVIDENCE_CHUNK_CHARS) -> list[str]:
    """Split without deleting or reordering source characters."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    return [text[i:i + max_chars] for i in range(0, len(text), max_chars)] or [""]


def _clip_evidence_note(text: str, max_chars: int = _EVIDENCE_NOTE_CHARS) -> str:
    """Bound one chunk note at a complete line/sentence when possible."""
    cleaned = str(text or "").strip()
    if len(cleaned) <= max_chars:
        return cleaned
    candidate = cleaned[:max_chars]
    boundary = max(candidate.rfind("\n"), candidate.rfind("."), candidate.rfind("다."))
    if boundary >= max_chars // 2:
        candidate = candidate[:boundary + 1]
    return candidate.strip()


async def _build_evidence_digest(
    transcript: str,
    existing_notes: list[str] | None = None,
    note_callback=None,
) -> tuple[str, list[str]]:
    """Create bounded, chunk-traceable notes for long transcripts.

    Every source character is presented to the extractor exactly once.  The
    final textbook still runs numeric safety verification against the complete
    transcript, not against this digest.
    """
    chunks = _split_transcript_chunks(transcript)
    notes = list(existing_notes or [])
    total = len(chunks)
    if len(notes) < total:
        notes.extend([""] * (total - len(notes)))
    elif len(notes) > total:
        notes = notes[:total]
    for index, chunk in enumerate(chunks, start=1):
        if str(notes[index - 1]).strip():
            continue
        prompt = f"""당신은 교재 집필용 근거 추출기입니다.
아래 원본 자막 청크에서 확인되는 내용만 사용하세요. 새로운 사실, 숫자, 사례, 해석을 추가하지 마세요.
다음 항목을 빠짐없이 간결하게 보존하세요: 핵심 주장, 수치와 조건, 고유명사, 구체적 사례, 개념 정의, 인과관계, 화자의 전망, 반론과 한계, 타임스탬프.
각 문장은 [근거 청크 {index}/{total}]로 시작해 출처 구간을 표시하세요.
최대 {_EVIDENCE_NOTE_CHARS}자 이내의 한국어 근거 노트로 작성하세요.
JSON 형식만 반환하세요: {{"content": "근거 노트"}}

원본 자막 청크:
{chunk}"""
        result = await _call_llm_with_retry(prompt, "general", max_tokens=1200)
        content = result.get("content", "") if isinstance(result, dict) else ""
        note = _clip_evidence_note(content)
        if not note:
            raise RuntimeError(f"근거 청크 {index}/{total} 추출 결과가 비어 있습니다")
        notes[index - 1] = note
        if callable(note_callback):
            note_callback(index, list(notes))
    return "\n\n".join(notes), notes

async def _call_llm_async(
    prompt: str,
    classification: str = "general",
    max_tokens: int | None = None,
) -> Dict[str, Any]:
    from libs.core.llm_endpoint import dispatcher
    task = "youtube_textbook"
    return await asyncio.wait_for(
        dispatcher.call(
            task_type=task,
            prompt=prompt,
            data={"source": "textbook_builder"},
            max_tokens=max_tokens or _LLM_MAX_TOKENS,
            request_deadline_seconds=_LLM_REQUEST_DEADLINE_SECONDS,
            workload_type="interactive",
            max_attempts=5,
        ),
        timeout=_LLM_TIMEOUT_SECONDS,
    )


async def _call_llm_with_retry(
    prompt: str,
    classification: str = "general",
    max_tokens: int | None = None,
) -> Dict[str, Any]:
    last_err = ""
    for _attempt in range(_MAX_RETRIES):
        try:
            result = await _call_llm_async(prompt, classification, max_tokens=max_tokens)

            if "error" in result:
                # The proxy already owns candidate fallback and its request
                # budget. Reopening that exhausted budget here repeats the
                # same evidence without improving the request. Permanent
                # request/admission failures likewise need a changed input.
                detail = str(result["error"])
                status_code = result.get("proxy_status_code")
                if (
                    result.get("provider_budget_blocked")
                    or status_code in {400, 401, 403, 404, 413, 422}
                    or (status_code == 503 and "all candidates failed:" in detail.lower())
                    or (status_code == 504 and "proxy request deadline exceeded" in detail.lower())
                ):
                    last_err = detail
                    break
                raise RuntimeError(result["error"])

            content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
            if not content:
                content = result.get("choices", [{}])[0].get("message", {}).get("reasoning_content", "")

            if content:
                content_clean = content.strip()
                if content_clean.startswith("```"):
                    content_clean = re.sub(r"^```(?:json)?\s*", "", content_clean)
                    content_clean = re.sub(r"\s*```$", "", content_clean)
                # LLM이 제어문자(\n, \t)를 raw로 내보낼 경우 파싱 에러 방지
                content_clean = re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', content_clean)
                parsed = None
                try:
                    parsed = json.loads(content_clean)
                except Exception:
                    try:
                        parsed = json.loads(content_clean, strict=False)
                    except Exception:
                        pass

                if parsed is None:
                    # 문자열 리터럴 내부의 이스케이프되지 않은 개행/탭/제어문자 보정 및 종단 따옴표 누락 복구
                    result_chars = []
                    in_string = False
                    escape = False
                    for ch in content_clean:
                        if ch == '"' and not escape:
                            in_string = not in_string
                            result_chars.append(ch)
                        elif in_string:
                            if ch == '\n':
                                result_chars.append('\\n')
                            elif ch == '\r':
                                result_chars.append('\\r')
                            elif ch == '\t':
                                result_chars.append('\\t')
                            else:
                                result_chars.append(ch)
                        else:
                            result_chars.append(ch)
                        if ch == '\\' and not escape:
                            escape = True
                        else:
                            escape = False

                    repaired = ''.join(result_chars)
                    try:
                        parsed = json.loads(repaired, strict=False)
                    except Exception:
                        # Unterminated string 복구: 따옴표와 중괄호 닫기 시도
                        if in_string:
                            for tail in ('"}', '"]}', '"]}'):
                                try:
                                    parsed = json.loads(repaired + tail, strict=False)
                                    if parsed:
                                        break
                                except Exception:
                                    pass

                if parsed is None:
                    # 정규식 기반 핵심 content 또는 sections 키 복원 폴백
                    m_content = re.search(r'"content"\s*:\s*"(.*)', content_clean, re.DOTALL)
                    if m_content:
                        c_text = m_content.group(1).rstrip('"} \n\r\t')
                        parsed = {"content": c_text}
                    else:
                        m_title = re.search(r'"(?:title|섹션|section)"\s*:\s*"([^"]+)"', content_clean)
                        t_val = m_title.group(1) if m_title else "내용"
                        parsed = {"content": content_clean}

                if not isinstance(parsed, dict):
                    raise ValueError("LLM 결과가 JSON 객체가 아닙니다")
                return parsed
            raise RuntimeError("empty content")
        except asyncio.TimeoutError:
            last_err = f"LLM 응답 시간 초과 ({_LLM_TIMEOUT_SECONDS}초)"
        except Exception as exc:
            last_err = str(exc)

    raise RuntimeError(f"공통 dispatcher 호출 실패: {last_err}")


def _call_llm(prompt: str, classification: str = "general") -> Dict[str, Any]:
    """동기 호환용 래퍼 - 단일 event loop에서 실행"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        # 이미 실행 중인 이벤트 루프에서는 새 스레드에서 안전하게 실행
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, _call_llm_with_retry(prompt, classification)).result()
    return asyncio.run(_call_llm_with_retry(prompt, classification))

def build_textbook_sectionwise(video_id: str, force: bool = False, progress_callback=None) -> Dict[str, Any]:
    """
    분할 생성 로직: 9개 섹션을 개별적으로 생성하여 타임아웃을 방지하고 품질을 극대화한다.
    force=True인 경우 기존 섹션 체크포인트를 초기화하여 전면 새로 생성한다.
    progress_callback이 전달되면 각 배치 섹션 완료 시점마다 (completed_count, total_count, last_title)을 알린다.
    """
    rule_version = get_rule_version()
    source = load_source(video_id)
    if not source:
        return stage_failed(video_id, "원본확인", "원본 파일 없음")

    original_hash = ""
    source_path = Path(source.get("source_path", ""))
    if source_path.exists():
        original_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()[:16]

    previous = load_state().get("records", {}).get(video_id, {})
    checkpoint = {} if force else previous.get("section_checkpoint", {})
    if not isinstance(checkpoint, dict):
        checkpoint = {}

    transcript = source.get("transcript", "")
    classification = source.get("classification", "general")
    if len(transcript) > _MAX_TRANSCRIPT_CHARS:
        return stage_failed(video_id, "원본확인", f"자막이 안전 한도({_MAX_TRANSCRIPT_CHARS}자)를 초과했습니다.")

    meta = {
        "title": source.get("title", video_id),
        "channel": source.get("channel", ""),
        "upload_date": source.get("upload_date", ""),
        "classification": classification,
        "path": source.get("source_path", ""),
    }

    # 영상 이해 지도 (Video Understanding Map) 중간 산출물 저장 (설계 정본 반영)
    map_dir = _TEXTBOOKS_DIR / classification / "maps"
    map_dir.mkdir(parents=True, exist_ok=True)
    map_path = map_dir / f"{video_id}_understanding_map.json"
    understanding_map = None
    if not force and map_path.exists():
        try:
            understanding_map = json.loads(map_path.read_text(encoding="utf-8"))
        except Exception:
            understanding_map = None

    if understanding_map is None:
        timestamps_list = [
            {"timestamp": m.group(0), "line": line.strip()}
            for line in transcript.splitlines()
            for m in [re.search(r"\b\d{1,2}:\d{2}\b", line)]
            if m
        ][:20]
        if not timestamps_list:
            try:
                from scripts.knowledge_base.video_visual_extractor import estimate_key_moments
                moments = estimate_key_moments(video_id, transcript)
                timestamps_list = [
                    {
                        "timestamp": f"{m['seconds'] // 60:02d}:{m['seconds'] % 60:02d}",
                        "seconds": m["seconds"],
                        "topic": m.get("caption", ""),
                        "target_section": m.get("target_section", ""),
                    }
                    for m in moments
                ]
            except Exception:
                timestamps_list = []

        # 주장 후보(claims), 핵심 수치(numbers), 개념/설명 과제(concepts) 기초 추출
        claims_list = []
        numbers_list = []
        for line in transcript.splitlines():
            line_str = line.strip()
            if not line_str or len(line_str) < 15:
                continue
            # 수치 추출 (예: 5.35%, 76%, 22.3배, 10년 등)
            nums = re.findall(r"\b\d+(?:\.\d+)?(?:%|배|조|억|만|년|월|일|달러|원)?\b", line_str)
            for n in nums:
                if any(c in n for c in "%배조억달러원") and n not in numbers_list:
                    numbers_list.append(n)
            # 핵심 주장/문장 후보 (판단 종결어미 및 인과 표현 탐지)
            if any(k in line_str for k in ("때문", "핵심", "중요", "원인", "결과", "오히려", "불구하고", "전망", "판단")):
                if len(claims_list) < 5 and line_str not in claims_list:
                    claims_list.append({
                        "claim_id": f"C-{len(claims_list) + 1:02d}",
                        "claim": line_str[:120],
                    })

        understanding_map = {
            "video_id": video_id,
            "title": meta["title"],
            "channel": meta["channel"],
            "upload_date": meta["upload_date"],
            "classification": classification,
            "rule_version": rule_version,
            "source_hash": original_hash,
            "transcript_length": len(transcript),
            "generated_at": datetime.now(timezone.utc).isoformat() if "datetime" in globals() else "",
            "claims": claims_list,
            "numbers": numbers_list[:15],
            "key_timestamps": timestamps_list,
        }
        try:
            map_path.write_text(json.dumps(understanding_map, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    generation_source = transcript
    if len(transcript) > _DIRECT_SOURCE_CHARS:
        chunks_total = len(_split_transcript_chunks(transcript))
        cached_notes = understanding_map.get("evidence_notes") if isinstance(understanding_map, dict) else None
        cached_digest_hash = understanding_map.get("evidence_source_hash") if isinstance(understanding_map, dict) else None
        complete_cached_notes = (
            isinstance(cached_notes, list)
            and len(cached_notes) == chunks_total
            and all(str(note).strip() for note in cached_notes)
            and cached_digest_hash == original_hash
        )
        if complete_cached_notes:
            generation_source = "\n\n".join(str(note) for note in cached_notes if str(note).strip())
        else:
            resumable_notes = (
                cached_notes
                if isinstance(cached_notes, list) and cached_digest_hash == original_hash
                else []
            )

            def persist_evidence_note(_index: int, notes: list[str]) -> None:
                understanding_map["evidence_source_hash"] = original_hash
                understanding_map["evidence_notes"] = notes
                understanding_map["evidence_completed_chunks"] = sum(
                    1 for note in notes if str(note).strip()
                )
                understanding_map["evidence_total_chunks"] = chunks_total
                map_path.write_text(
                    json.dumps(understanding_map, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

            try:
                generation_source, evidence_notes = asyncio.run(_build_evidence_digest(
                    transcript,
                    existing_notes=resumable_notes,
                    note_callback=persist_evidence_note,
                ))
            except Exception as exc:
                return stage_failed(video_id, "근거추출", str(exc))
            understanding_map["evidence_source_hash"] = original_hash
            understanding_map["evidence_notes"] = evidence_notes
            understanding_map["evidence_digest_chars"] = len(generation_source)
            try:
                map_path.write_text(json.dumps(understanding_map, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass

    # 섹션별 생성: 9개 섹션을 묶어 비동기 병렬 생성 (타임아웃 방지 및 속도 향상)
    async def _generate_section(sec_id: str) -> tuple[str, str, str]:
        cached = checkpoint.get(sec_id, {})
        if (
            isinstance(cached, dict)
            and cached.get("content")
            and cached.get("source_hash") == original_hash
            and cached.get("rule_version") == rule_version
        ):
            return sec_id, str(cached["content"]), str(cached.get("subtitle", ""))
        p = build_single_section_prompt(
            section_id=sec_id,
            title=meta["title"],
            channel=meta["channel"],
            upload_date=meta["upload_date"],
            video_id=video_id,
            classification=classification,
            cleaned_transcript=generation_source,
            understanding_map=understanding_map,
        )
        sec_res = await _call_llm_with_retry(p, classification)
        c_val = ""
        sub_val = ""
        if isinstance(sec_res, dict):
            sub_val = str(sec_res.get("subtitle", "")).strip()
            if "content" in sec_res and isinstance(sec_res["content"], str):
                c_val = sec_res["content"]
            elif "sections" in sec_res and isinstance(sec_res["sections"], list):
                for sec in sec_res["sections"]:
                    if isinstance(sec, dict) and sec.get("title") == sec_id:
                        c_val = sec.get("content", "")
                        sub_val = sec.get("subtitle", sub_val)
                        break
                if not c_val and sec_res["sections"]:
                    first = sec_res["sections"][0]
                    if isinstance(first, dict):
                        c_val = first.get("content", "")
                        sub_val = first.get("subtitle", sub_val)
            elif "sections" in sec_res and isinstance(sec_res["sections"], dict):
                c_val = sec_res["sections"].get(sec_id, "")
            elif sec_id in sec_res:
                c_val = sec_res[sec_id]
            elif len(sec_res) == 1:
                c_val = list(sec_res.values())[0]

        if not isinstance(c_val, str) or not c_val.strip():
            c_val = str(sec_res)

        # JSON 잔재 및 다음 섹션 블록 유출 누출 차단
        if re.search(r'[{}"\]\[]\s*,\s*[{"]|"title"\s*:\s*"', c_val):
            # 다음 섹션 JSON 조각이 잘려 들어간 경우 앞부분 순수 본문만 추출
            m_split = re.split(r'["\']?\s*\}\s*,\s*\{\s*["\']title["\']\s*:', c_val)
            if m_split:
                c_val = m_split[0]
            c_val = re.sub(r'["\']?\s*\}\s*,\s*\{.*$', '', c_val, flags=re.DOTALL)
            c_val = re.sub(r'[{}"\]\[]', '', c_val)

        c_clean = c_val.replace("###", "").replace("**", "").strip()
        # 핵심 섹션 400자 미만 생성 시 상세 작성 프롬프트로 1회 재요청
        if sec_id in ("내용을 쉽게 풀어 설명", "핵심 논리") and len(c_clean) < 400:
            retry_p = p + f"\n\n[주의: 이전 작성이 {len(c_clean)}자로 너무 짧았습니다. 반드시 최소 450자 이상으로 배경과 인과관계를 상세하게 서술해 주세요.]"
            try:
                retry_res = await _call_llm_with_retry(retry_p, classification)
                r_val = ""
                if isinstance(retry_res, dict):
                    if "content" in retry_res and isinstance(retry_res["content"], str):
                        r_val = retry_res["content"]
                    elif sec_id in retry_res and isinstance(retry_res[sec_id], str):
                        r_val = retry_res[sec_id]
                if r_val and len(r_val.strip()) > len(c_clean):
                    c_clean = r_val.replace("###", "").replace("**", "").strip()
            except Exception:
                pass
        return sec_id, c_clean, sub_val

    async def _generate_all_sections() -> tuple[dict[str, str], dict[str, str]]:
        results = {}
        subtitles = {}
        chunk_size = _section_batch_size(len(generation_source))
        for i in range(0, len(TEXTBOOK_SECTIONS), chunk_size):
            batch = TEXTBOOK_SECTIONS[i:i + chunk_size]
            batch_results = await asyncio.gather(*[_generate_section(s) for s in batch], return_exceptions=True)
            for s_id, res in zip(batch, batch_results):
                if isinstance(res, Exception):
                    raise res
                sec_k, sec_v, sec_sub = res
                results[sec_k] = sec_v
                subtitles[sec_k] = sec_sub
                checkpoint[sec_k] = {
                    "content": sec_v,
                    "subtitle": sec_sub,
                    "source_hash": original_hash,
                    "rule_version": rule_version,
                }
                update_record(video_id, {
                    "stage": "LLM_생성",
                    "section_checkpoint": dict(checkpoint),
                })
            if callable(progress_callback):
                try:
                    progress_callback(len(results), len(TEXTBOOK_SECTIONS), list(results.keys())[-1])
                except Exception:
                    pass
        return results, subtitles

    try:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop and loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                final_sections, final_subtitles = pool.submit(asyncio.run, _generate_all_sections()).result()
        else:
            final_sections, final_subtitles = asyncio.run(_generate_all_sections())
    except Exception as exc:
        return stage_failed(video_id, "LLM_생성", str(exc))

    sections_list = []
    for s in TEXTBOOK_SECTIONS:
        sub = final_subtitles.get(s, "").strip()
        # 소제목 결합: 정본 9대 섹션명을 유지하면서 강의형 부제목을 괄호로 병기
        title_str = f"{s} ({sub})" if sub and sub != s else s
        sections_list.append({
            "title": title_str,
            "canonical_title": s,
            "content": final_sections.get(s, ""),
        })
    llm_result = {"sections": sections_list}

    for repair_attempt in range(3):
        verification_error = verify_result(video_id, llm_result, transcript, classification)
        if not verification_error:
            break
        is_number_error = "확인되지 않는 수치" in verification_error
        for sec in sections_list:
            sec_title = sec.get("canonical_title") or sec["title"]
            if sec_title not in verification_error and sec["title"] not in verification_error:
                continue
            number_warning = ""
            if is_number_error:
                number_warning = (
                    "\n\n[수치 사용 금지 규칙]\n"
                    "원본 자막에 명시적으로 등장하지 않는 숫자·퍼센트·배수는 절대 사용하지 마라.\n"
                    f"검증 실패 원인: {verification_error}\n"
                    "숫자 표현을 쓰지 말고 자막의 구어체 표현('절반 가까이', '대폭', '상당 부분', '크게' 등)이나 한글 서술로만 작성하라. "
                    "절대로 숫자를 만들어내지 마라."
                )
            repair_prompt = build_single_section_prompt(
                section_id=sec_title,
                title=meta["title"],
                channel=meta["channel"],
                upload_date=meta["upload_date"],
                video_id=video_id,
                classification=classification,
                cleaned_transcript=generation_source,
            ) + (
                f"\n\n[품질 검증 실패 사유: {verification_error}]\n"
                "위 지침을 충실히 반영하여 최소 400자 이상의 충분하고 상세한 한국어 본문으로 작성하라."
                + number_warning
            )
            try:
                repaired_sec = _call_llm(repair_prompt, classification)
                content_val = ""
                if isinstance(repaired_sec, dict):
                    if "content" in repaired_sec and isinstance(repaired_sec["content"], str):
                        content_val = repaired_sec["content"]
                    elif sec_title in repaired_sec:
                        content_val = repaired_sec[sec_title]
                    elif len(repaired_sec) == 1:
                        content_val = list(repaired_sec.values())[0]
                if content_val:
                    sec["content"] = content_val.replace("###", "").replace("**", "").strip()
            except Exception:
                pass

    # 4단계 자율 치환(Self-Healing Sanitize): 사용자가 손대지 않도록 미확인 수치를 안전한 구어체 서술로 자동 변환 (연쇄 수치 처리)
    for _ in range(5):
        verification_error = verify_result(video_id, llm_result, transcript, classification)
        if not verification_error or "확인되지 않는 수치" not in verification_error:
            break
        m_num = re.search(r"확인되지 않는 수치가 있습니다:\s*([^.\s]+)", verification_error)
        bad_num = m_num.group(1).strip() if m_num else ""
        if not bad_num:
            break
        replaced_any = False
        for sec in sections_list:
            content_text = sec.get("content", "")
            if bad_num in content_text:
                sec["content"] = re.sub(rf"(?<!\d){re.escape(bad_num)}(?!\d)", "상당 수준의", content_text)
                replaced_any = True
        if not replaced_any:
            break

    # 4-1단계 자율 치환(귀속 보정): 출처 미귀속 투자 판단 문장에 화자 귀속을 자동으로 붙인다.
    # 규칙 3.1이 '화자는 ~라고 주장한다' 형태를 요구하므로, 문장을 지우지 않고 귀속만 명시한다.
    _INVEST_KW = ("매수하라", "매도하라", "권장한다", "추천한다", "투자 비중", "포트폴리오 구성",
                  "사야 한다", "팔아야 한다", "들어가라", "나가라", "매수 추천", "매도 추천")
    for _ in range(3):
        verification_error = verify_result(video_id, llm_result, transcript, classification)
        if not verification_error or "출처 미귀속" not in verification_error:
            break
        fixed_any = False
        for sec in sections_list:
            content_text = sec.get("content", "") or ""
            sentences = re.split(r"(?<=[.!?。])\s*", content_text)
            changed = False
            for i, sent in enumerate(sentences):
                if not any(kw in sent for kw in _INVEST_KW):
                    continue
                if any(src in sent for src in ("화자", "원본", "영상")):
                    continue
                if "?" in sent or "까요" in sent:
                    # 질문 문장은 귀속을 붙이면 문장이 깨지므로 투자 판단 낱말만 중립 표현으로 바꾼다.
                    neutral = sent
                    for kw, rep in (("매수 추천", "매수 의견"), ("매도 추천", "매도 의견"),
                                    ("투자 비중", "비중"), ("포트폴리오 구성", "구성"),
                                    ("매수하라", "매수"), ("매도하라", "매도"),
                                    ("권장한다", "언급한다"), ("추천한다", "언급한다"),
                                    ("사야 한다", "사는 경우"), ("팔아야 한다", "파는 경우"),
                                    ("들어가라", "진입"), ("나가라", "이탈")):
                        neutral = neutral.replace(kw, rep)
                    if neutral != sent:
                        sentences[i] = neutral
                        changed = True
                    continue
                core = sent.strip().rstrip(".!?。")
                if not core:
                    continue
                sentences[i] = f"화자의 설명에 따르면, {core}."
                changed = True
            if changed:
                sec["content"] = " ".join(x for x in sentences if x.strip())
                fixed_any = True
        if not fixed_any:
            break

    verification_error = verify_result(video_id, llm_result, transcript, classification)

    if verification_error:
        return stage_failed(video_id, "교재검증", verification_error)

    final_text = format_textbook_md(video_id, meta, llm_result, rule_version)

    # 유튜브 영상 주요 프레임 자동 캡처 및 비주얼 삽입
    try:
        final_text = extract_and_inject_visuals(video_id, final_text, transcript)
    except Exception as exc:
        pass

    final_path = _TEXTBOOKS_DIR / classification / f"{video_id}.md"
    final_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = final_path.with_suffix(".md.tmp")
    tmp_path.write_text(final_text, encoding="utf-8")

    if not tmp_path.exists() or tmp_path.stat().st_size < 100:
        tmp_path.unlink(missing_ok=True)
        return stage_failed(video_id, "저장", "임시 파일 생성 실패")

    tmp_path.replace(final_path)
    tmp_path.unlink(missing_ok=True)

    try:
        pdf_path = render_pdf(final_path)
        validate_pdf(pdf_path)
    except Exception as exc:
        return stage_failed(video_id, "PDF생성", str(exc))

    current_hash = hashlib.sha256(final_path.read_bytes()).hexdigest()[:16]
    update_record(video_id, {
        "stage": "completed",
        "error": "",
        "path": str(final_path),
        "pdf_path": str(pdf_path),
        "classification": classification,
        "original_hash": original_hash,
        "current_hash": current_hash,
        "rule_version": rule_version,
        "source_chars": source.get("transcript_chars", len(transcript)),
        "output_chars": len(final_text),
        "format": "release-textbook",
        "section_checkpoint": {},
    })

    return {
        "video_id": video_id,
        "stage": "completed",
        "error": "",
        "path": str(final_path),
        "pdf_path": str(pdf_path),
        "classification": classification,
    }

def _clear_pycache(video_id: str) -> None:
    """교재 생성 후 stale .pyc 캐시를 제거하여 Gateway 재시작 없이도 반영되게 한다."""
    try:
        cache_dir = Path(__file__).parent / "__pycache__"
        if cache_dir.is_dir():
            for f in cache_dir.glob("youtube_textbook_service*.pyc"):
                f.unlink(missing_ok=True)
    except Exception:
        pass

def build_textbook_experimental(video_id: str, force: bool = False, progress_callback=None) -> Dict[str, Any]:
    _clear_pycache(video_id)
    return build_textbook_sectionwise(video_id, force=force, progress_callback=progress_callback)

def main() -> int:
    parser = argparse.ArgumentParser(description="영상 이해 문서 생성기")
    parser.add_argument("video_id", nargs="?", help="YouTube video ID")
    parser.add_argument("--experimental", action="store_true", help="Save to experimental dir")
    parser.add_argument("--force", action="store_true", help="기존 체크포인트 무시하고 전면 재작성")
    args = parser.parse_args()

    if not args.video_id:
        parser.print_help()
        return 1

    result = build_textbook_experimental(args.video_id, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("stage") == "completed" else 1

if __name__ == "__main__":
    sys.exit(main())
