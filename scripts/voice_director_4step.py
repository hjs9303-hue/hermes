#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""voice_director_4step.py — 4단계 자동 디렉팅 경량 파이프라인 (N100·GPU 없음·읽기전용 격리 사본).

Qwen3-TTS 영상(ECPvu_mEgVA)의 4단계 자동 디렉팅 원리를 GPU 없는 N100에서
edge-tts + ffmpeg + (Groq Whisper 또는 모의검수)로 재구현한다.

  단계① 대본 1~2문장 분할           split_script()
  단계② 다회 생성·재시도·최적본 선택   generate_and_select()  (takes × attempts, 점수화)
  단계③ STT 받아쓰기 대조 검수        text_similarity() / GroqSTTBackend / MockSTTBackend
  단계④ 무음 제거·음량 정규화(-16 LUFS)·결합  normalize_and_concat()

교체 가능한 어댑터:
  TTSBackend  : EdgeTTSBackend(기본) → GttsTTSBackend(폴백) / Qwen3TTSRemoteBackend(외부 GPU HTTP)
  STTBackend  : GroqSTTBackend(무료) / MockSTTBackend(모의) / AutoSTTBackend(연결 시 Groq, 실패 시 모의)

롤백(1초 스위치): 환경변수 VOICE_DIRECTOR_4STEP_V1=0 → 아무 파일도 만들지 않고 즉시 SKIP 종료.
                  CLI 시험용 --force 로만 우회한다.
사용:
  python3 voice_director_4step.py --text "..." --out-dir out/
  python3 voice_director_4step.py --script-file script.txt --out-dir out/ --stt auto
  VOICE_DIRECTOR_4STEP_V1=0 python3 voice_director_4step.py --script-file s.txt --out-dir out/
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import dataclasses
import datetime
import difflib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

SCHEMA = "voice_director_4step.v1"
ROLLBACK_ENV = "VOICE_DIRECTOR_4STEP_V1"
ROLLBACK_FLAG = "VOICE_DIRECTOR_4STEP_V1=0"
DEFAULT_VOICE = "ko-KR-SunHiNeural"
DEFAULT_TAKES = 2
DEFAULT_MAX_ATTEMPTS = 2
DEFAULT_MAX_SENTENCES = 2
DEFAULT_MAX_CHARS = 140
DEFAULT_TAKE_RATES = ("+0%", "-3%")
DEFAULT_GAP_MS = 320
DEFAULT_TARGET_LUFS = -16.0
DEFAULT_TRUE_PEAK = -1.5
DEFAULT_LRA = 11.0
DEFAULT_MIN_SIMILARITY = 0.80
SAMPLE_RATE = 24000
SAMPLE_CHANNELS = 1
MP3_BITRATE = "64k"
KST = datetime.timezone(datetime.timedelta(hours=9))

GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_STT_MODEL = "whisper-large-v3-turbo"
GROQ_ENV_PATHS = (
    Path.home() / ".hermes" / ".env",
    Path("/home/fred9303/.hermes/.env"),
)

# 무음 제거: 앞뒤 -45dB 이하 무음을 잘라내고 0.05초만 남긴다(뒤쪽은 areverse 트릭).
TRIM_AF = (
    "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB:start_silence=0.05,"
    "areverse,"
    "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB:start_silence=0.05,"
    "areverse"
)


class DirectorError(RuntimeError):
    """파이프라인 공통 오류."""


class TTSBackendError(DirectorError):
    """TTS 백엔드 합성 실패."""


class STTError(DirectorError):
    """STT 받아쓰기 실패."""


# ──────────────────────────────────────────────────────────────────────────
# 롤백 스위치
# ──────────────────────────────────────────────────────────────────────────
def rollback_active(env: Optional[Mapping[str, str]] = None) -> bool:
    """VOICE_DIRECTOR_4STEP_V1=0 이면 True. 기본값 1(켜짐)."""
    source = os.environ if env is None else env
    return str(source.get(ROLLBACK_ENV, "1")).strip() == "0"


# ──────────────────────────────────────────────────────────────────────────
# 1단계 · 대본 분할 (1~2문장)
# ──────────────────────────────────────────────────────────────────────────
@dataclasses.dataclass
class Segment:
    index: int
    text: str
    sentences: int

    @property
    def chars(self) -> int:
        return len(self.text)

    def to_dict(self) -> dict[str, Any]:
        return {"index": self.index, "text": self.text, "sentences": self.sentences, "chars": self.chars}


def split_sentences(text: str) -> list[str]:
    """한국어 대본을 문장 단위로 나눈다. 소수점(3.5)은 자르지 않는다."""
    if text is None:
        return []
    norm = str(text).replace("\r\n", "\n").replace("\r", "\n")
    sentences: list[str] = []
    for raw_para in norm.split("\n"):
        para = re.sub(r"[ \t]+", " ", raw_para).strip()
        if not para:
            continue
        buf: list[str] = []
        i, n = 0, len(para)
        while i < n:
            ch = para[i]
            buf.append(ch)
            if ch in ".!?":
                j = i + 1
                while j < n and para[j] in ".!?":
                    buf.append(para[j])
                    j += 1
                while j < n and para[j] in "\"'”’)]":
                    buf.append(para[j])
                    j += 1
                # 소수점 보호: 3.5, 0.45 는 문장 끝이 아니다.
                decimal = ch == "." and i > 0 and para[i - 1].isdigit() and j < n and para[j].isdigit()
                boundary = j >= n or para[j].isspace()
                if boundary and not decimal:
                    piece = "".join(buf).strip()
                    if piece:
                        sentences.append(piece)
                    buf = []
                i = j
                continue
            i += 1
        tail = "".join(buf).strip()
        if tail:
            sentences.append(tail)
    return sentences


def split_script(text: str, max_sentences: int = DEFAULT_MAX_SENTENCES,
                 max_chars: int = DEFAULT_MAX_CHARS) -> list[Segment]:
    """문장 목록을 1~2문장·최대 글자수 이내의 세그먼트로 묶는다."""
    if max_sentences < 1:
        raise DirectorError("max_sentences 는 1 이상이어야 합니다.")
    sentences = split_sentences(text)
    if not sentences:
        raise DirectorError("대본이 비어 있습니다.")
    groups: list[list[str]] = []
    cur: list[str] = []
    cur_len = 0
    for sentence in sentences:
        add_len = len(sentence) + (1 if cur else 0)
        if cur and (len(cur) >= max_sentences or cur_len + add_len > max_chars):
            groups.append(cur)
            cur = []
            cur_len = 0
            add_len = len(sentence)
        cur.append(sentence)
        cur_len += add_len
    if cur:
        groups.append(cur)
    return [Segment(index=i + 1, text=" ".join(g), sentences=len(g)) for i, g in enumerate(groups)]


# ──────────────────────────────────────────────────────────────────────────
# 3단계 보조 · 한국어 숫자 독음 정규화 + 유사도
# ──────────────────────────────────────────────────────────────────────────
_DIGIT_KO = "영일이삼사오육칠팔구"


def _group4_ko(n: int) -> str:
    out: list[str] = []
    for value, unit in ((1000, "천"), (100, "백"), (10, "십"), (1, "")):
        digit = n // value
        n %= value
        if digit:
            if digit == 1 and unit:
                out.append(unit)
            else:
                out.append(_DIGIT_KO[digit] + unit)
    return "".join(out)


def int_to_korean(n: int) -> str:
    """정수를 한자어 독음으로: 2650 → 이천육백오십, 10000 → 만."""
    n = int(n)
    if n < 0:
        return "마이너스" + int_to_korean(-n)
    if n == 0:
        return "영"
    eok, rest = divmod(n, 100_000_000)
    man, low = divmod(rest, 10_000)
    parts: list[str] = []
    if eok:
        parts.append(_group4_ko(eok) + "억")
    if man:
        parts.append("만" if man == 1 else _group4_ko(man) + "만")
    if low:
        parts.append(_group4_ko(low))
    return "".join(parts)


def _number_repl(match: "re.Match[str]") -> str:
    whole = match.group(1).replace(",", "")
    frac = match.group(2)
    spoken = int_to_korean(int(whole))
    if frac:
        spoken += "점" + "".join(_DIGIT_KO[int(c)] for c in frac)
    return spoken


def normalize_for_compare(text: str) -> str:
    """받아쓰기 대조용 정규화: 숫자 독음 변환·%→퍼센트·공백/문장부호 제거·소문자."""
    s = str(text or "")
    s = s.replace("%", "퍼센트").replace("％", "퍼센트")
    s = re.sub(r"(\d[\d,]*)(?:\.(\d+))?", _number_repl, s)
    s = s.lower()
    s = re.sub(r"[^0-9a-z가-힣]", "", s)
    return s


def text_similarity(expected: str, heard: str) -> float:
    """0~1 문자 유사도. 둘 중 하나라도 비면 0.0."""
    a = normalize_for_compare(expected)
    b = normalize_for_compare(heard)
    if not a or not b:
        return 0.0
    return round(difflib.SequenceMatcher(None, a, b).ratio(), 4)


# ──────────────────────────────────────────────────────────────────────────
# TTS 어댑터 (교체 지점)
# ──────────────────────────────────────────────────────────────────────────
class TTSBackend:
    name = "base"

    def synthesize(self, text: str, out_dir: Path, stem: str, *, voice: str,
                   rate: str = "+0%", pitch: str = "+0Hz", take: int = 1) -> tuple[Path, str]:
        raise NotImplementedError


class EdgeTTSBackend(TTSBackend):
    """무료 edge-tts. GPU 불필요, N100 기본 백엔드."""

    name = "edge-tts"

    def synthesize(self, text: str, out_dir: Path, stem: str, *, voice: str,
                   rate: str = "+0%", pitch: str = "+0Hz", take: int = 1) -> tuple[Path, str]:
        try:
            import edge_tts  # noqa: PLC0415
        except Exception as exc:  # pragma: no cover - 설치 환경 의존
            raise TTSBackendError(f"edge_tts 미설치: {type(exc).__name__}") from exc
        out = Path(out_dir) / f"{stem}.mp3"
        try:
            async def _go() -> None:
                communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
                await communicate.save(str(out))
            asyncio.run(_go())
        except Exception as exc:
            raise TTSBackendError(f"edge_tts 실패: {type(exc).__name__}: {str(exc)[:120]}") from exc
        if not out.is_file() or out.stat().st_size <= 1024:
            raise TTSBackendError("edge_tts 산출물이 비어 있습니다.")
        return out, self.name


class GttsTTSBackend(TTSBackend):
    """gTTS 폴백(무료). 속도·피치 제어는 없다."""

    name = "gtts"

    def synthesize(self, text: str, out_dir: Path, stem: str, *, voice: str,
                   rate: str = "+0%", pitch: str = "+0Hz", take: int = 1) -> tuple[Path, str]:
        try:
            from gtts import gTTS  # noqa: PLC0415
        except Exception as exc:  # pragma: no cover
            raise TTSBackendError(f"gTTS 미설치: {type(exc).__name__}") from exc
        out = Path(out_dir) / f"{stem}.mp3"
        try:
            gTTS(text=text, lang="ko", slow=False).save(str(out))
        except Exception as exc:
            raise TTSBackendError(f"gTTS 실패: {type(exc).__name__}: {str(exc)[:120]}") from exc
        if not out.is_file() or out.stat().st_size <= 1024:
            raise TTSBackendError("gTTS 산출물이 비어 있습니다.")
        return out, self.name


class Qwen3TTSRemoteBackend(TTSBackend):
    """외부 GPU/Colab에 띄운 Qwen3-TTS HTTP 서비스 어댑터.

    계약: POST <endpoint>  JSON {"text","language":"Korean","voice","take","rate","format":"wav"}
          → 응답 200, Content-Type audio/* (WAV 원본 바이트) 또는 JSON {"audio_base64": "..."}.
    환경변수: QWEN3_TTS_ENDPOINT, QWEN3_TTS_TOKEN(선택), QWEN3_TTS_VOICE(선택)
    """

    name = "qwen3_remote"

    def __init__(self, endpoint: Optional[str] = None, token: Optional[str] = None,
                 voice: Optional[str] = None, timeout: int = 180):
        self.endpoint = (endpoint if endpoint is not None else os.environ.get("QWEN3_TTS_ENDPOINT", "")).strip()
        self.token = (token if token is not None else os.environ.get("QWEN3_TTS_TOKEN", "")).strip()
        self.voice = (voice if voice is not None else os.environ.get("QWEN3_TTS_VOICE", "auto")).strip() or "auto"
        self.timeout = int(timeout)
        if not self.endpoint:
            raise TTSBackendError("QWEN3_TTS_ENDPOINT 가 비어 있습니다.")

    def synthesize(self, text: str, out_dir: Path, stem: str, *, voice: str,
                   rate: str = "+0%", pitch: str = "+0Hz", take: int = 1) -> tuple[Path, str]:
        payload = {
            "text": text,
            "language": "Korean",
            "voice": self.voice if self.voice != "auto" else (voice or "auto"),
            "take": int(take),
            "rate": rate,
            "format": "wav",
        }
        headers = {"Content-Type": "application/json", "Accept": "audio/wav, application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise TTSBackendError(f"qwen3_remote HTTP {exc.code}") from exc
        except Exception as exc:
            raise TTSBackendError(f"qwen3_remote 요청 실패: {type(exc).__name__}") from exc
        if "json" in ctype.lower():
            try:
                data = json.loads(raw.decode("utf-8"))
                b64 = data.get("audio_base64") or data.get("audio")
                raw = base64.b64decode(b64)
            except Exception as exc:
                raise TTSBackendError("qwen3_remote JSON 응답 해석 실패") from exc
        if len(raw) < 512:
            raise TTSBackendError("qwen3_remote 응답 오디오가 비어 있습니다.")
        out = Path(out_dir) / f"{stem}.wav"
        out.write_bytes(raw)
        return out, self.name


class ChainTTSBackend(TTSBackend):
    """앞 백엔드 실패 시 다음 백엔드로 폴백(edge-tts → gTTS)."""

    def __init__(self, backends: Sequence[TTSBackend]):
        self.backends = list(backends)
        self.name = "→".join(b.name for b in self.backends)

    def synthesize(self, text: str, out_dir: Path, stem: str, *, voice: str,
                   rate: str = "+0%", pitch: str = "+0Hz", take: int = 1) -> tuple[Path, str]:
        errors: list[str] = []
        for backend in self.backends:
            try:
                return backend.synthesize(text, out_dir, stem, voice=voice, rate=rate, pitch=pitch, take=take)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{backend.name}: {type(exc).__name__}")
        raise TTSBackendError("모든 TTS 백엔드 실패: " + "; ".join(errors))


def make_tts_backend(name: Optional[str] = None, *, allow_fallback: bool = True) -> TTSBackend:
    """VOICE_TTS_BACKEND env 또는 인자로 백엔드 선택. 기본 edge(+gtts 폴백)."""
    chosen = (name or os.environ.get("VOICE_TTS_BACKEND") or "edge").strip().lower()
    if chosen == "qwen3_remote":
        return Qwen3TTSRemoteBackend()
    if chosen == "gtts":
        return GttsTTSBackend()
    if chosen == "edge":
        primary = EdgeTTSBackend()
        fb_env = os.environ.get("VOICE_TTS_FALLBACK", "gtts").strip().lower()
        if allow_fallback and fb_env != "off":
            return ChainTTSBackend([primary, GttsTTSBackend()])
        return primary
    raise DirectorError(f"알 수 없는 TTS 백엔드: {chosen}")


# ──────────────────────────────────────────────────────────────────────────
# STT 어댑터 (교체 지점)
# ──────────────────────────────────────────────────────────────────────────
def _load_groq_key(env_paths: Optional[Sequence[Path]] = None) -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key:
        return key
    for candidate in (tuple(env_paths) if env_paths is not None else GROQ_ENV_PATHS):
        path = Path(candidate)
        try:
            if not path.is_file():
                continue
            for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == "GROQ_API_KEY":
                    val = v.strip().strip('"').strip("'")
                    if val:
                        return val
        except OSError:
            continue
    raise STTError("GROQ_API_KEY 없음")


def _multipart(fields: Mapping[str, str], files: Mapping[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = "----VoiceDirector4Step" + uuid.uuid4().hex
    body = bytearray()

    def add(chunk: Any) -> None:
        body.extend(chunk.encode("utf-8") if isinstance(chunk, str) else chunk)

    for k, v in fields.items():
        add(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n')
    for k, (fname, data, ctype) in files.items():
        add(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{fname}"\r\n'
            f'Content-Type: {ctype}\r\n\r\n')
        add(data)
        add("\r\n")
    add(f"--{boundary}--\r\n")
    return bytes(body), boundary


class STTBackend:
    name = "base"
    is_mock = True

    def transcribe(self, audio_path: Path, hint_text: Optional[str] = None) -> str:
        raise NotImplementedError


class GroqSTTBackend(STTBackend):
    """기존 groq_voice_memo.py와 같은 무료 Groq Whisper(whisper-large-v3-turbo)."""

    name = "groq-whisper-large-v3-turbo"
    is_mock = False

    def __init__(self, api_key: Optional[str] = None, url: str = GROQ_STT_URL,
                 model: str = GROQ_STT_MODEL, timeout: int = 60,
                 env_paths: Optional[Sequence[Path]] = None):
        self.api_key = (api_key or "").strip() or _load_groq_key(env_paths)
        self.url = url
        self.model = model
        self.timeout = int(timeout)

    def transcribe(self, audio_path: Path, hint_text: Optional[str] = None) -> str:
        path = Path(audio_path)
        data = path.read_bytes()
        ctype = "audio/mpeg" if path.suffix.lower() == ".mp3" else "audio/wav"
        body, boundary = _multipart(
            {"model": self.model, "language": "ko", "response_format": "json"},
            {"file": (path.name, data, ctype)},
        )
        req = urllib.request.Request(
            self.url, data=body, method="POST",
            headers={"Authorization": f"Bearer {self.api_key}",
                     "User-Agent": "voice-director-4step/1.0",
                     "Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise STTError(f"Groq STT HTTP {exc.code}") from exc
        except Exception as exc:
            raise STTError(f"Groq STT 요청 실패: {type(exc).__name__}") from exc
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise STTError("Groq STT 응답 JSON 파싱 실패") from exc
        text = str(payload.get("text", "")).strip()
        if not text:
            raise STTError("Groq STT 받아쓰기 결과가 비어 있습니다.")
        return text


class MockSTTBackend(STTBackend):
    """모의 검수: 실제 받아쓰기 대신 대본을 그대로 돌려준다(manifest에 mock으로 표기)."""

    name = "mock"
    is_mock = True

    def transcribe(self, audio_path: Path, hint_text: Optional[str] = None) -> str:
        return str(hint_text or "")


class AutoSTTBackend(STTBackend):
    """auto: 키가 있고 연결되면 Groq, 없거나 실패하면 모의로 내려앉는다(내려앉은 사실 기록)."""

    def __init__(self, env_paths: Optional[Sequence[Path]] = None):
        self.reason: Optional[str] = None
        self._groq: Optional[GroqSTTBackend] = None
        try:
            self._groq = GroqSTTBackend(env_paths=env_paths)
        except STTError as exc:
            self.reason = str(exc)

    @property
    def degraded(self) -> bool:
        return self._groq is None

    @property
    def name(self) -> str:
        return "mock" if self.degraded else self._groq.name  # type: ignore[union-attr]

    @property
    def is_mock(self) -> bool:
        return self.degraded

    def transcribe(self, audio_path: Path, hint_text: Optional[str] = None) -> str:
        if self.degraded or self._groq is None:
            return str(hint_text or "")
        try:
            return self._groq.transcribe(audio_path, hint_text=hint_text)
        except STTError as exc:
            self.reason = f"groq→mock fallback: {exc}"
            self._groq = None
            return str(hint_text or "")


def make_stt_backend(mode: str = "auto", env_paths: Optional[Sequence[Path]] = None) -> Optional[STTBackend]:
    mode = (mode or "auto").strip().lower()
    if mode == "none":
        return None
    if mode == "mock":
        return MockSTTBackend()
    if mode == "groq":
        return GroqSTTBackend(env_paths=env_paths)
    if mode == "auto":
        return AutoSTTBackend(env_paths=env_paths)
    raise DirectorError(f"알 수 없는 STT 모드: {mode}")


# ──────────────────────────────────────────────────────────────────────────
# ffprobe / ffmpeg 유틸
# ──────────────────────────────────────────────────────────────────────────
def _run(cmd: Sequence[str], timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise DirectorError(f"실행 파일 없음: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise DirectorError(f"ffmpeg 계열 명령 시간 초과({timeout}s): {cmd[0]}") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-3:]
        raise DirectorError(f"{Path(cmd[0]).name} 실패(rc={proc.returncode}): {' | '.join(tail)[:300]}")
    return proc


def probe_duration(path: Path) -> float:
    proc = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", str(path)], timeout=30)
    try:
        return round(float(proc.stdout.strip()), 3)
    except ValueError as exc:
        raise DirectorError(f"길이 파싱 실패: {path.name}") from exc


def probe_levels(path: Path) -> dict[str, Optional[float]]:
    """volumedetect 로 mean/max dB 측정(무음 판별용)."""
    proc = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"])
    out: dict[str, Optional[float]] = {"mean_db": None, "max_db": None}
    for key, pattern in (("mean_db", r"mean_volume:\s*(-?[\d.]+|-inf)\s*dB"),
                         ("max_db", r"max_volume:\s*(-?[\d.]+|-inf)\s*dB")):
        m = re.search(pattern, proc.stderr)
        if m and m.group(1) != "-inf":
            try:
                out[key] = round(float(m.group(1)), 2)
            except ValueError:
                out[key] = None
    return out


_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


def measure_loudness(path: Path, target_lufs: float = DEFAULT_TARGET_LUFS,
                     true_peak: float = DEFAULT_TRUE_PEAK, lra: float = DEFAULT_LRA) -> dict[str, float]:
    """loudnorm 측정값(EBU R128) 파싱: input_i(LUFS)·input_tp(dBTP)·input_lra."""
    af = f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}:print_format=json"
    proc = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", af, "-f", "null", "-"])
    match = _LOUDNORM_JSON_RE.findall(proc.stderr)
    if not match:
        raise DirectorError(f"loudnorm 측정값 파싱 실패: {path.name}")
    try:
        data = json.loads(match[-1])
        res: dict[str, float] = {}
        for key, jk in (("input_i", "input_i"), ("input_tp", "input_tp"), ("input_lra", "input_lra"),
                        ("input_thresh", "input_thresh"), ("target_offset", "target_offset")):
            raw = str(data.get(jk, "")).strip()
            res[key] = float("-inf") if raw == "-inf" else float(raw)
        return res
    except (ValueError, TypeError) as exc:
        raise DirectorError(f"loudnorm 측정값 해석 실패: {path.name}") from exc


def _loudnorm_filter(target_lufs: float, true_peak: float, lra: float, stats: Mapping[str, float]) -> str:
    return (f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}"
            f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
            f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
            f":offset={stats['target_offset']}:linear=true:print_format=summary")


def normalize_segment(src: Path, dst_wav: Path, *, target_lufs: float = DEFAULT_TARGET_LUFS,
                      true_peak: float = DEFAULT_TRUE_PEAK, lra: float = DEFAULT_LRA) -> dict[str, float]:
    """앞뒤 무음 제거 → 2패스 loudnorm 선형 정규화 → 24kHz 모노 PCM WAV."""
    src, dst_wav = Path(src), Path(dst_wav)
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    # 패스 A: 무음 제거된 입력의 음량 측정
    measure_af = TRIM_AF + f",loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}:print_format=json"
    proc = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-af", measure_af, "-f", "null", "-"])
    found = _LOUDNORM_JSON_RE.findall(proc.stderr)
    if not found:
        raise DirectorError(f"세그먼트 loudnorm 측정 실패: {src.name}")
    data = json.loads(found[-1])
    try:
        stats = {
            "input_i": float(str(data["input_i"]).strip()),
            "input_tp": float(str(data["input_tp"]).strip()),
            "input_lra": float(str(data["input_lra"]).strip()),
            "input_thresh": float(str(data["input_thresh"]).strip()),
            "target_offset": float(str(data["target_offset"]).strip()),
        }
    except (KeyError, ValueError) as exc:
        raise DirectorError(f"세그먼트 음량 측정값 해석 실패: {src.name}") from exc
    # 패스 B: 측정값으로 선형 정규화
    af_b = TRIM_AF + "," + _loudnorm_filter(target_lufs, true_peak, lra, stats)
    _run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-i", str(src), "-af", af_b,
          "-ar", str(SAMPLE_RATE), "-ac", str(SAMPLE_CHANNELS), "-c:a", "pcm_s16le", str(dst_wav)])
    return stats


def make_silence(path: Path, ms: int = DEFAULT_GAP_MS, sample_rate: int = SAMPLE_RATE) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    seconds = max(0.01, ms / 1000.0)
    _run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-f", "lavfi",
          "-i", f"anullsrc=r={sample_rate}:cl=mono", "-t", f"{seconds:.3f}",
          "-c:a", "pcm_s16le", str(path)])
    return path


def concat_wavs(parts: Sequence[Path], list_file: Path, out_wav: Path, out_mp3: Path) -> None:
    """동일 포맷 WAV 조각들을 concat demuxer 로 이어 WAV·MP3 로 저장."""
    lines = []
    for p in parts:
        escaped = str(Path(p).resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    list_file = Path(list_file)
    list_file.parent.mkdir(parents=True, exist_ok=True)
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-f", "concat", "-safe", "0",
          "-i", str(list_file), "-c:a", "pcm_s16le", str(out_wav)])
    _run(["ffmpeg", "-y", "-hide_banner", "-nostats", "-f", "concat", "-safe", "0",
          "-i", str(list_file), "-c:a", "libmp3lame", "-b:a", MP3_BITRATE, str(out_mp3)])


# ──────────────────────────────────────────────────────────────────────────
# 2·3단계 · 후보 생성·검수·선택
# ──────────────────────────────────────────────────────────────────────────
@dataclasses.dataclass
class Candidate:
    segment_index: int
    attempt: int
    take: int
    rate: str
    file: Optional[Path] = None
    engine: Optional[str] = None
    size_bytes: int = 0
    duration_s: Optional[float] = None
    mean_db: Optional[float] = None
    max_db: Optional[float] = None
    sanity_ok: bool = False
    sanity_reason: str = ""
    stt_text: Optional[str] = None
    stt_similarity: Optional[float] = None
    stt_error: Optional[str] = None
    ok: bool = False
    score: float = 0.0
    reason: str = ""
    generation_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment_index": self.segment_index, "attempt": self.attempt, "take": self.take,
            "rate": self.rate, "file": Path(self.file).name if self.file else None,
            "engine": self.engine, "size_bytes": self.size_bytes, "duration_s": self.duration_s,
            "mean_db": self.mean_db, "max_db": self.max_db, "sanity_ok": self.sanity_ok,
            "sanity_reason": self.sanity_reason, "stt_text": self.stt_text,
            "stt_similarity": self.stt_similarity, "stt_error": self.stt_error,
            "ok": self.ok, "score": self.score, "reason": self.reason,
            "generation_ms": self.generation_ms,
        }


def _sanity_check(text: str, size_bytes: int, duration_s: Optional[float],
                  levels: Mapping[str, Optional[float]]) -> tuple[bool, str]:
    """최소 품질 문턱: 빈 파일·너무 짧음·비정상 속도·무음 거르기."""
    if size_bytes <= 1024:
        return False, "파일이 비어 있음"
    if duration_s is None or duration_s < 0.25:
        return False, f"길이 비정상({duration_s}s)"
    chars = len(re.sub(r"\s+", "", text))
    cps = chars / duration_s if duration_s > 0 else 999.0
    if cps < 1.0 or cps > 15.0:
        return False, f"문자/초 비정상({cps:.1f})"
    mean_db = levels.get("mean_db")
    max_db = levels.get("max_db")
    if mean_db is None or max_db is None:
        return False, "음량 측정 실패"
    if mean_db < -45.0 or max_db < -30.0:
        return False, f"무음에 가까움(mean {mean_db}dB, max {max_db}dB)"
    return True, "정상"


def _candidate_score(sim: Optional[float], duration_s: Optional[float], text: str) -> float:
    base = float(sim) if sim is not None else 0.0
    chars = len(re.sub(r"\s+", "", text))
    expected = max(0.6, chars / 4.5)  # 한국어 edge-tts 대략 4.5자/초
    dev = abs((duration_s or expected) - expected) / expected
    return round(base - 0.15 * min(dev, 1.0), 4)


def generate_and_select(segments: Sequence[Segment], tts: TTSBackend, stt: Optional[STTBackend],
                        seg_dir: Path, *, voice: str = DEFAULT_VOICE, takes: int = DEFAULT_TAKES,
                        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
                        take_rates: Sequence[str] = DEFAULT_TAKE_RATES,
                        min_similarity: float = DEFAULT_MIN_SIMILARITY) -> list[dict[str, Any]]:
    """세그먼트별 takes회 생성 × max_attempts 재시도 → 검수 점수 최고 후보 선택."""
    seg_dir = Path(seg_dir)
    seg_dir.mkdir(parents=True, exist_ok=True)
    takes = max(1, int(takes))
    max_attempts = max(1, int(max_attempts))
    rates = list(take_rates) if take_rates else ["+0%"]
    if len(rates) < takes:
        rates = rates + ["+0%"] * (takes - len(rates))
    results: list[dict[str, Any]] = []
    for seg in segments:
        candidates: list[Candidate] = []
        best: Optional[Candidate] = None
        attempts_used = 0
        for attempt in range(1, max_attempts + 1):
            attempts_used = attempt
            for take in range(1, takes + 1):
                rate = rates[take - 1] if len(rates) >= take else "+0%"
                stem = f"seg_{seg.index:03d}_a{attempt}_t{take}"
                cand = Candidate(segment_index=seg.index, attempt=attempt, take=take, rate=rate)
                t0 = time.monotonic()
                try:
                    path, engine = tts.synthesize(seg.text, seg_dir, stem, voice=voice, rate=rate, take=take)
                    cand.file = Path(path)
                    cand.engine = engine
                    cand.size_bytes = cand.file.stat().st_size
                    cand.duration_s = probe_duration(cand.file)
                    levels = probe_levels(cand.file)
                    cand.mean_db, cand.max_db = levels.get("mean_db"), levels.get("max_db")
                    cand.sanity_ok, cand.sanity_reason = _sanity_check(
                        seg.text, cand.size_bytes, cand.duration_s, levels)
                except Exception as exc:  # noqa: BLE001 - 후보 실패는 기록 후 다음 후보
                    cand.sanity_reason = f"합성/측정 실패: {type(exc).__name__}: {str(exc)[:120]}"
                cand.generation_ms = int((time.monotonic() - t0) * 1000)

                if cand.sanity_ok and cand.file is not None and stt is not None:
                    try:
                        heard = stt.transcribe(cand.file, hint_text=seg.text)
                        cand.stt_text = heard
                        cand.stt_similarity = text_similarity(seg.text, heard)
                    except Exception as exc:  # noqa: BLE001
                        cand.stt_error = f"{type(exc).__name__}: {str(exc)[:120]}"

                if cand.sanity_ok:
                    if stt is None:
                        cand.ok = True
                        cand.reason = "합성·음질 정상(STT 생략)"
                    elif cand.stt_error:
                        cand.ok = False
                        cand.reason = f"STT 오류: {cand.stt_error}"
                    elif cand.stt_similarity is not None and cand.stt_similarity >= min_similarity:
                        cand.ok = True
                        cand.reason = "검수 통과"
                    else:
                        cand.ok = False
                        cand.reason = f"받아쓰기 불일치({cand.stt_similarity})"
                else:
                    cand.ok = False
                    cand.reason = cand.sanity_reason

                cand.score = _candidate_score(cand.stt_similarity, cand.duration_s, seg.text)
                candidates.append(cand)
                if best is None or (cand.ok, cand.score) > (best.ok, best.score):
                    best = cand
            if best is not None and best.ok:
                break

        results.append({
            "segment": seg.to_dict(),
            "attempts_used": attempts_used,
            "best": best.to_dict() if best else None,
            "best_ok": bool(best and best.ok),
            "candidates": [c.to_dict() for c in candidates],
            "_best_path": Path(best.file) if (best and best.file) else None,
        })
    return results


# ──────────────────────────────────────────────────────────────────────────
# 전체 파이프라인
# ──────────────────────────────────────────────────────────────────────────
def _now_kst() -> str:
    return datetime.datetime.now(KST).isoformat(timespec="seconds")


def _atomic_write_json(path: Path, data: Any) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def run_pipeline(script_text: str, out_dir: Path | str, *,
                 voice: str = DEFAULT_VOICE,
                 takes: int = DEFAULT_TAKES,
                 max_attempts: int = DEFAULT_MAX_ATTEMPTS,
                 max_sentences: int = DEFAULT_MAX_SENTENCES,
                 max_chars: int = DEFAULT_MAX_CHARS,
                 take_rates: Sequence[str] = DEFAULT_TAKE_RATES,
                 gap_ms: int = DEFAULT_GAP_MS,
                 target_lufs: float = DEFAULT_TARGET_LUFS,
                 true_peak: float = DEFAULT_TRUE_PEAK,
                 min_similarity: float = DEFAULT_MIN_SIMILARITY,
                 stt_mode: str = "auto",
                 tts: Optional[TTSBackend] = None,
                 stt: Optional[STTBackend] = None,
                 final_stem: str = "directed_voice",
                 force: bool = False,
                 env: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
    """4단계 전체 실행. out_dir/manifest.json 반환(롤백 시 파일 생성 0)."""
    started = time.monotonic()
    if not force and rollback_active(env):
        return {"schema": SCHEMA, "status": "SKIPPED", "ok": False, "skipped": True,
                "reason": ROLLBACK_FLAG, "generated_at": _now_kst()}

    out_dir = Path(out_dir)
    work_dir = out_dir / "work"
    seg_dir = work_dir / "segments"
    norm_dir = work_dir / "normalized"
    out_dir.mkdir(parents=True, exist_ok=True)
    seg_dir.mkdir(parents=True, exist_ok=True)
    norm_dir.mkdir(parents=True, exist_ok=True)

    # 단계① 분할
    t_stage = time.monotonic()
    segments = split_script(script_text, max_sentences=max_sentences, max_chars=max_chars)
    stage1 = {"status": "PASS", "segments": len(segments), "sentences": sum(s.sentences for s in segments),
              "chars": len(script_text), "ms": int((time.monotonic() - t_stage) * 1000)}

    # 백엔드 준비
    tts_backend = tts if tts is not None else make_tts_backend()
    if stt_mode == "none":
        stt = None
    elif stt is None:
        stt = make_stt_backend(stt_mode)

    # 단계②③ 생성·검수·선택
    t_stage = time.monotonic()
    seg_results = generate_and_select(
        segments, tts_backend, stt, seg_dir, voice=voice, takes=takes,
        max_attempts=max_attempts, take_rates=take_rates, min_similarity=min_similarity)
    stage23_ms = int((time.monotonic() - t_stage) * 1000)

    all_generated = all(r["best"] is not None and r["_best_path"] is not None for r in seg_results)
    all_best_ok = all(r["best_ok"] for r in seg_results)
    if stt is None:
        stage3_status = "SKIP"
    elif stt.is_mock:
        stage3_status = "MOCK"
    else:
        stage3_status = "PASS" if all_best_ok else "FAIL"
    stage2 = {"status": "PASS" if all_generated else "FAIL", "ms": stage23_ms}
    stage3 = {
        "status": stage3_status,
        "backend": stt.name if stt is not None else "none",
        "is_mock": bool(stt.is_mock) if stt is not None else None,
        "real_stt": bool(stt is not None and not stt.is_mock),
        "min_similarity": min_similarity,
        "fallback_reason": getattr(stt, "reason", None) if stt is not None else None,
        "similarities": [r["best"]["stt_similarity"] if r["best"] else None for r in seg_results],
    }

    # 단계④ 무음 제거·음량 정규화·결합
    t_stage = time.monotonic()
    final_wav = out_dir / f"{final_stem}.wav"
    final_mp3 = out_dir / f"{final_stem}.mp3"
    stage4: dict[str, Any] = {"status": "FAIL", "segments": len(seg_results)}
    final_info: dict[str, Any] = {"wav": str(final_wav), "mp3": str(final_mp3)}
    if all_generated:
        try:
            norm_paths: list[Path] = []
            norm_stats: list[dict[str, float]] = []
            for r in seg_results:
                idx = r["segment"]["index"]
                dst = norm_dir / f"seg_{idx:03d}.norm.wav"
                stats = normalize_segment(r["_best_path"], dst, target_lufs=target_lufs,
                                          true_peak=true_peak, lra=DEFAULT_LRA)
                norm_stats.append(stats)
                norm_paths.append(dst)
                r["normalized"] = {"file": dst.name, "measured_input_i": stats["input_i"],
                                   "duration_s": probe_duration(dst)}
            gap_path = make_silence(norm_dir / "_gap.wav", ms=gap_ms)
            parts: list[Path] = []
            for i, p in enumerate(norm_paths):
                parts.append(p)
                if i < len(norm_paths) - 1 and gap_ms > 0:
                    parts.append(gap_path)
            concat_wavs(parts, work_dir / "concat_list.txt", final_wav, final_mp3)

            dur_wav = probe_duration(final_wav)
            expected_dur = sum(probe_duration(p) for p in norm_paths) + (gap_ms / 1000.0) * max(0, len(norm_paths) - 1)
            loud = measure_loudness(final_wav, target_lufs=target_lufs, true_peak=true_peak)
            checks = {
                "files_exist": final_wav.is_file() and final_mp3.is_file(),
                "mp3_bytes": final_mp3.stat().st_size if final_mp3.is_file() else 0,
                "duration_match": abs(dur_wav - expected_dur) <= 0.20,
                "loudness_match": abs(loud["input_i"] - target_lufs) <= 1.5,
                "true_peak_ok": loud["input_tp"] <= 0.0,
            }
            ok4 = all(bool(v) if isinstance(v, bool) else True for v in checks.values()) and checks["mp3_bytes"] > 1024
            stage4 = {
                "status": "PASS" if ok4 else "FAIL",
                "ms": int((time.monotonic() - t_stage) * 1000),
                "checks": checks,
                "expected_duration_s": round(expected_dur, 3),
                "duration_s": dur_wav,
                "lufs": round(loud["input_i"], 2),
                "true_peak_db": round(loud["input_tp"], 2),
                "gap_ms": gap_ms,
                "normalized": [{"file": p.name, "duration_s": probe_duration(p)} for p in norm_paths],
                "normalize_input_lufs": [round(s["input_i"], 2) for s in norm_stats],
            }
            final_info.update({"duration_s": dur_wav, "bytes_mp3": checks["mp3_bytes"],
                               "lufs": round(loud["input_i"], 2), "true_peak_db": round(loud["input_tp"], 2)})
        except Exception as exc:  # noqa: BLE001
            stage4 = {"status": "FAIL", "ms": int((time.monotonic() - t_stage) * 1000),
                      "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    else:
        stage4["error"] = "선택된 세그먼트 오디오가 없어 결합을 건너뜀"

    gates = [stage1["status"], stage2["status"], stage4["status"]]
    third_gate_ok = stage3["status"] in ("PASS", "MOCK", "SKIP")
    ok = all(g == "PASS" for g in gates) and third_gate_ok
    status = "PASS" if ok else "FAIL"

    clean_segments = []
    for r in seg_results:
        item = {k: v for k, v in r.items() if not k.startswith("_")}
        clean_segments.append(item)

    manifest = {
        "schema": SCHEMA,
        "status": status,
        "ok": ok,
        "skipped": False,
        "generated_at": _now_kst(),
        "rollback_env": ROLLBACK_ENV,
        "rollback_flag": ROLLBACK_FLAG,
        "out_dir": str(out_dir),
        "input": {"chars": len(script_text), "sentences": sum(s.sentences for s in segments),
                  "segments": len(segments), "script": script_text},
        "config": {
            "voice": voice, "takes": takes, "max_attempts": max_attempts,
            "max_sentences": max_sentences, "max_chars": max_chars, "take_rates": list(take_rates),
            "gap_ms": gap_ms, "target_lufs": target_lufs, "true_peak": true_peak,
            "tts_backend": tts_backend.name, "stt_mode_requested": stt_mode,
            "stt_backend_effective": stage3["backend"], "stt_real": stage3["real_stt"],
            "min_similarity": min_similarity,
        },
        "stages": {"1_split": stage1, "2_generate_select": stage2, "3_stt_check": stage3,
                   "4_normalize_concat": stage4},
        "segments": clean_segments,
        "final": final_info,
        "artifacts": {"manifest": "manifest.json", "final_wav": f"{final_stem}.wav",
                      "final_mp3": f"{final_stem}.mp3", "work_dir": "work/"},
        "elapsed_ms": int((time.monotonic() - started) * 1000),
    }
    _atomic_write_json(out_dir / "manifest.json", manifest)
    return manifest


# ──────────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────────
def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="4단계 자동 디렉팅 경량 파이프라인 (edge-tts + ffmpeg + STT 검수)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--text", help="대본 문자열")
    src.add_argument("--script-file", help="대본 텍스트 파일")
    ap.add_argument("--out-dir", required=True, help="산출물 폴더")
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    ap.add_argument("--takes", type=int, default=DEFAULT_TAKES)
    ap.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    ap.add_argument("--max-sentences", type=int, default=DEFAULT_MAX_SENTENCES)
    ap.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    ap.add_argument("--take-rates", default=",".join(DEFAULT_TAKE_RATES))
    ap.add_argument("--gap-ms", type=int, default=DEFAULT_GAP_MS)
    ap.add_argument("--target-lufs", type=float, default=DEFAULT_TARGET_LUFS)
    ap.add_argument("--min-similarity", type=float, default=DEFAULT_MIN_SIMILARITY)
    ap.add_argument("--stt", choices=("auto", "groq", "mock", "none"), default="auto")
    ap.add_argument("--backend", choices=("edge", "gtts", "qwen3_remote"), default=None,
                    help="TTS 백엔드(기본 env VOICE_TTS_BACKEND 또는 edge)")
    ap.add_argument("--force", action="store_true", help="롤백 스위치 무시(시험 전용)")
    ap.add_argument("--json", action="store_true", help="manifest JSON 출력")
    return ap


def main(argv: Optional[Sequence[str]] = None, *, env: Optional[Mapping[str, str]] = None) -> int:
    ap = build_arg_parser()
    args = ap.parse_args(argv)
    if not args.force and rollback_active(env):
        print(f"SKIP {ROLLBACK_FLAG}")
        return 0
    if args.text is not None:
        text = args.text
    elif args.script_file:
        text = Path(args.script_file).read_text(encoding="utf-8")
    else:
        text = sys.stdin.read()
    if not text.strip():
        print("대본이 비어 있습니다.", file=sys.stderr)
        return 2
    try:
        tts = make_tts_backend(args.backend)
        manifest = run_pipeline(
            text, Path(args.out_dir), voice=args.voice, takes=args.takes,
            max_attempts=args.max_attempts, max_sentences=args.max_sentences,
            max_chars=args.max_chars, take_rates=tuple(x.strip() for x in args.take_rates.split(",") if x.strip()),
            gap_ms=args.gap_ms, target_lufs=args.target_lufs, min_similarity=args.min_similarity,
            stt_mode=args.stt, tts=tts, force=args.force, env=env,
        )
    except DirectorError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(manifest, ensure_ascii=False, indent=1))
    else:
        st = manifest.get("stages", {})
        fin = manifest.get("final", {})
        print(f"VOICE_DIRECTOR_4STEP status={manifest.get('status')} segments={manifest.get('input', {}).get('segments')} "
              f"stt={st.get('3_stt_check', {}).get('status')} duration={fin.get('duration_s')}s "
              f"lufs={fin.get('lufs')} bytes_mp3={fin.get('bytes_mp3')} manifest={Path(args.out_dir) / 'manifest.json'}")
    return 0 if manifest.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
