#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""음악앱 노래 정보(메타데이터) 정리 — AP083

- 제목: [MV]/(Official Video)/Official MV 같은 표시를 떼고, 따옴표 안 곡 제목이 하나뿐이면 그것을 씁니다.
- 가수: "가수 '곡'", "가수 - 곡", "가수 _ 곡" 꼴에서만 뽑습니다. 확실하지 않으면 채널 이름을 그대로 둡니다.
- 태그: 영상 아래 붙는 채널(소속사) 이름을 우리말로 (data/music_meta.json 의 channels).
- 공식: 공식 채널이거나 제목에 Official MV/Audio/MV 표시가 있을 때.
- 곡별로 특별히 정한 값은 data/music_meta.json 의 songs[video_id] 가 이깁니다.
- 그 다음은 NAS 백필 파일(/mnt/nas_10tb/music/music_metadata.json, 680곡 정리본)이 이깁니다.
  제목·가수가 빈칸인 곡(23곡)은 빈칸을 지우지 않고, 규칙으로 정리한 옛날 제목을 그대로 씁니다.

새 곡이 와도 같은 규칙이 그대로 적용되고, 따로 정하고 싶은 곡만 songs 에 한 줄 추가하면 됩니다.
백필 파일은 메모리에 두고 쓰고, 파일 날짜(mtime)가 바뀌면 다시 읽습니다.
"""
import json
import re
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_META_FILE = Path(__file__).resolve().parent / "data" / "music_meta.json"
BACKFILL_FILE = Path("/mnt/nas_10tb/music/music_metadata.json")
ISOLATION_FILE = Path(__file__).resolve().parent / "data" / "music_video_isolation.json"
_ISO_CACHE = {"mtime": 0.0, "ids": frozenset()}


def isolated_video_ids(path=None):
    """oEmbed 생존 체크에서 막힌 영상 목록. 지우지 않고 격리 표시만 해요."""
    p = Path(path) if path else ISOLATION_FILE
    try:
        mt = p.stat().st_mtime
    except OSError:
        return frozenset()
    if mt == _ISO_CACHE["mtime"]:
        return _ISO_CACHE["ids"]
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        rows = raw.get("isolated") if isinstance(raw, dict) else raw
        ids = frozenset(str(r.get("video_id") or r.get("id") or "").strip()
                        for r in (rows or []) if isinstance(r, dict))
        ids = frozenset(x for x in ids if x)
    except (OSError, ValueError, TypeError):
        ids = frozenset()
    _ISO_CACHE.update({"mtime": mt, "ids": ids})
    return ids


def is_isolated_video(video_id, path=None):
    return str(video_id or "").strip() in isolated_video_ids(path)


RISKY = re.compile(r"(?<!버스)커버(?!스커)|cover|직캠|fancam|플리|playlist|모음|메들리|풀버전|1시간|1 hour|\bmix\b", re.I)
_MARK_BRACKET = re.compile(
    r"[\[\(【（]\s*(?:official\s+)?(?:mv|m/v|m\s*/\s*v|music\s+video|official\s+video|official\s+audio"
    r"|lyrics?|lyric\s+video|가사|audio|full\s+audio)[^\]\)】）]*[\]\)】）]", re.I)
_MARK_TAIL = re.compile(
    r"\s*[-–—|]?\s*(?:공식\s*)?(?:official\s+)?(?:mv|m/v|m\s*/\s*v|music\s+video|official\s+video"
    r"|official\s+audio|lyric\s+video|lyrics?)\s*$", re.I)
_Q_DOUBLE = re.compile(r"[\"“”「『《]\s*([^\"“”「」『』《》]{1,60}?)\s*[\"“”」』》]")
_Q_SINGLE = re.compile(r"(?<![0-9A-Za-z가-힣])['‘’]\s*([^'‘’]{1,60}?)\s*['‘’](?![0-9A-Za-z가-힣])")
_HANGUL = re.compile(r"[가-힣]")
_OFFICIAL_TITLE = re.compile(r"(?:official\s*(?:mv|video|audio|music\s+video)|\bm/v\b|\bmv\b)", re.I)

# 영상 종류 태그 (261213): 공식 음원/뮤직비디오와 공연·방송·직캠 등을 나눠요.
VIDEO_TYPES = ["공식 음원", "공식 뮤직비디오", "공연", "방송 공연", "직캠", "연습·안무", "커버·리액션"]
PROGRAM_PATTERNS = [
    ("스케치북", re.compile(r"스케치북|sketchbook", re.I)),
    ("비긴어게인", re.compile(r"비긴어게인|begin\s*again|beginagain", re.I)),
    ("열린음악회", re.compile(r"열린음악회")),
    ("복면가왕", re.compile(r"복면가왕|king\s+of\s+mask\s+singer|mask\s+singer", re.I)),
    ("인기가요", re.compile(r"인기가요|inkigayo", re.I)),
    ("뮤직뱅크", re.compile(r"뮤직뱅크|music\s*bank", re.I)),
    ("음악중심", re.compile(r"음악중심|music\s*core", re.I)),
    ("엠카운트다운", re.compile(r"엠카운트다운|m\s*countdown", re.I)),
    ("쇼챔피언", re.compile(r"쇼챔피언|show\s*champion", re.I)),
    ("더쇼", re.compile(r"더\s*쇼(?![가-힣a-z])|the\s*show(?![a-z])", re.I)),
    ("슈퍼스타K", re.compile(r"슈퍼스타\s*k|superstar\s*k", re.I)),
    ("쇼미더머니", re.compile(r"쇼미더머니|쇼미\s*\d|show\s*me\s*the\s*money|\bsmtm\s*\d*\b|showmethemoney", re.I)),
    ("킬링보이스", re.compile(r"킬링보이스|killing\s*voice", re.I)),
    ("K팝스타", re.compile(r"k팝\s*스타|k-?pop\s*star", re.I)),
    ("나는가수다", re.compile(r"나는\s*가수다|i\s*am\s*a\s*singer", re.I)),
    ("싱어게인", re.compile(r"싱어게인|sing\s*again", re.I)),
    ("히든싱어", re.compile(r"히든싱어|hidden\s*singer", re.I)),
    ("불후의명곡", re.compile(r"불후의\s*명곡|immortal\s*songs", re.I)),
    ("가요대제전", re.compile(r"가요대제전|가요대전|가요대축제")),
    ("더시즌즈", re.compile(r"더\s*시즌즈|the\s*seasons", re.I)),
    ("라디오", re.compile(r"라디오(?!헤드)|\bradio\b|음악캠프|컬투쇼|정오의\s*희망곡|볼륨을\s*높여요|두시의\s*데이트", re.I)),
    ("축제 공연", re.compile(r"축제|페스티벌|festival|워터밤|waterbomb", re.I)),
    # 아래 둘은 구체 프로그램 이름을 못 찾았을 때만 쓰는 예비 묶음이에요.
    ("음악방송", re.compile(r"음악방송", re.I)),
    ("오디션", re.compile(r"오디션|audition|미스트롯|미스터트롯|보이스\s*코리아|국민가수|프로듀스\s*101|produce\s*101", re.I)),
]
_BROADCAST_CHANNEL = re.compile(r"kbs|mbc|sbs|mnet|엠넷|jtbc|tvn|ebs|아리랑|arirang", re.I)
# 태그 품질 관문: 검증된 이름만 올려요. '회'처럼 제목 조각이 가수·태그로 새는 것을 막아요.
_GENERIC_PROGRAMS = {"음악방송", "오디션", "라디오", "축제 공연"}
_TAG_ALIASES = {"SM": "에스엠", "YG": "와이지", "JYP": "제이와이피", "KQ": "케이큐",
                "KBS": "케이비에스", "MBC": "엠비시", "SBS": "에스비에스", "Mnet": "엠넷",
                "AOMG": "에이오엠지", "HYBE": "하이브"}
_BLOCKED_TAGS = {"회", "차", "방송", "공연", "영상", "공식", "라이브", "무대", "채널", "가수",
                 "곡", "제목", "음악", "노래", "뮤직비디오", "음원", "최초공개", "고화질",
                 "원더케이", "1theK", "MuseWave", "official", "Official", "MV", "mv",
                 "케이비에스", "엠비시", "에스비에스", "엠넷", "회차", "방송분", "무대영상"}
# 채널 이름으로 바로 알 수 있는 소속사예요. 방송사·유통 채널은 소속사가 아니에요.
_CHANNEL_AGENCY = [
    (re.compile(r"^yg\s*entertainment$|^yg$", re.I), "와이지"),
    (re.compile(r"^smtown$|^sm\s*entertainment$", re.I), "에스엠"),
    (re.compile(r"^hybe\s*labels$|^hybe$|^bangtantv$", re.I), "하이브"),
    (re.compile(r"^jyp\s*entertainment$|^jyp$", re.I), "제이와이피"),
    (re.compile(r"^starship(\s*entertainment)?$", re.I), "스타쉽"),
    (re.compile(r"^kq\s*entertainment$", re.I), "케이큐"),
    (re.compile(r"^cube(\s*entertainment)?$", re.I), "큐브"),
    (re.compile(r"^rbw$", re.I), "알비더블유"),
    (re.compile(r"^p\s*nation$", re.I), "피네이션"),
]
# 연습·안무는 영상 표시가 있을 때만이에요. 곡 제목이 '연습'인 경우와 나눠요.
_PRACTICE = re.compile(
    r"dance\s*practice|choreography|(?:연습|안무)\s*(?:영상|실)|안무\s*연습|댄스\s*연습|연습\s*안무", re.I)
# 팬 채널은 이름에 공식 표시가 있어도 공식 채널이 아니에요. (팬텀싱어는 빼요.)
_FAN_CHANNEL = re.compile(r"\bfan\b|fan\s*(?:channel|made|cam)|팬(?!텀)", re.I)
# 제목에서 지우면 안 되는 구분 표시 (리믹스·일본어판 등)
_DISTINCTION = re.compile(
    r"remix|리믹스|japanese|일본어|english\s*(?:ver|version)|영어판|acoustic|어쿠스틱"
    r"|instrumental|sped\s*up|slowed|remaster|리마스터|teaser|티저|live|라이브|공연|concert", re.I)
_NOISE_BRACKET = re.compile(
    r"최초\s*공개|premiere|first\s*release|고화질|official|공식|\bmv\b|m/v|music\s*video"
    r"|lyrics?|가사|audio|음원|\bhd\b|fhd|uhd|4k|8k|1080p|720p|방송"
    r"|\beng\b|english\s*sub|풀버전|full\s*ver|\d+\s*회|ep\.?\s*\d+|episode\s*\d+"
    r"|smtm|show\s*me\s*the\s*money|쇼미더머니|깜짝\s*공개|only\s*mnet|no\s*cut|노컷"
    r"|직캠|fancam|fan\s*cam|페이스캠|예능연구소|\bmpd\b|en/jp|eng\s*sub|comeback\s*stage|입덕|최애|세로캠|가로캠", re.I)
_KEEP_RAW = re.compile(r"플리|playlist|메들리|1시간|1\s*hour", re.I)

_EMPTY = {"channels": {}, "official_channels": [], "songs": {}}
_CACHE = {"path": None, "mtime": 0.0, "data": None}
_LOCK = threading.Lock()

# 백필 파일(680곡 정리본) 기억장: 한 번 읽어두고, 파일 날짜가 바뀌면 다시 읽어요.
_BF_CACHE = {"path": None, "mtime": 0.0, "songs": [], "by_vid": {}, "by_stem": {}, "by_title": {}}
_BF_LOCK = threading.Lock()
_BF_WRITE_LOCK = threading.Lock()
_ALIAS_CACHE = {"path": None, "mtime": 0.0, "table": {}}
_ALIAS_LOCK = threading.Lock()


def _empty():
    return {"channels": {}, "official_channels": [], "songs": {}}


def load(path=None):
    """music_meta.json 을 읽어요. 파일이 바뀌면 다시 읽습니다(서버 재시작 없이 반영)."""
    p = Path(path) if path else DEFAULT_META_FILE
    try:
        m = p.stat().st_mtime
    except OSError:
        return _empty()
    with _LOCK:
        if _CACHE["data"] is not None and _CACHE["path"] == str(p) and _CACHE["mtime"] == m:
            return _CACHE["data"]
        data = _empty()
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = None
        if isinstance(raw, dict):
            if isinstance(raw.get("channels"), dict):
                data["channels"] = raw["channels"]
            if isinstance(raw.get("official_channels"), list):
                data["official_channels"] = raw["official_channels"]
            if isinstance(raw.get("songs"), dict):
                data["songs"] = raw["songs"]
        _CACHE.update({"path": str(p), "mtime": m, "data": data})
        return data


def _title_key(s):
    """제목 대조용: 괄호·부호·띄어쓰기를 걷어내고 소문자로."""
    s = str(s or "").lower()
    s = re.sub(r"\s*\([^()]*\)", "", s)
    s = re.sub(r"\s*\[[^\]]*\]", "", s)
    s = re.sub(r"[^0-9a-z가-힣]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _strip_video_tail(s):
    """유튜브 영상 제목 꼬리말(@인기가요 inkigayo 20230716, 날짜, 방송 이름)을 떼요.

    261213-lyr: 뮤직앱은 제목을 정리해서('NewJeans(뉴진스) - Super Shy') 보내는데
    노래 정보에는 영상 원제목이 들어 있어, 가사 밀림을 저장해도 다시 못 찾던 문제.
    """
    s = str(s or "")
    s = re.sub(r"\s*@\S.*$", " ", s)
    s = re.sub(r"\s*\d{4}[-./]\d{1,2}[-./]\d{1,2}\s*$", " ", s)
    s = re.sub(r"\s*\d{8}\s*$", " ", s)
    # 방송 이름이 괄호 안에 날짜와 함께 있어도 떼요 ('Ditto (뮤직뱅크 2023-01-06)')
    s = re.sub(r"\s*\([^()]*(?:인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|엠카운트다운|m\s*countdown|가요대제전|가요대전)[^()]*\)\s*$",
               " ", s, flags=re.I)
    s = re.sub(r"\s*\(?(?:인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|엠카운트다운|m\s*countdown|가요대제전|가요대전)\)?\s*$",
               " ", s, flags=re.I)
    s = re.sub(r"[\s|/\\-]+$", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def load_backfill(path=None):
    """NAS 백필 파일(music_metadata.json)을 읽어요. 메모리에 두고, 파일 날짜가 바뀌면 다시 읽어요."""
    p = Path(path) if path else BACKFILL_FILE
    try:
        m = p.stat().st_mtime
    except OSError:
        return _BF_CACHE
    with _BF_LOCK:
        if (_BF_CACHE["songs"] is not None and _BF_CACHE["path"] == str(p)
                and _BF_CACHE["mtime"] == m):
            return _BF_CACHE
        songs, by_vid, by_stem, by_title = [], {}, {}, {}
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("songs"), list):
                songs = [s for s in raw["songs"] if isinstance(s, dict)]
        except (OSError, ValueError):
            songs = []
        for s in songs:
            vid = str(s.get("youtube_id") or s.get("id") or "").strip()
            if vid:
                by_vid.setdefault(vid, s)
            fp = str(s.get("file_path") or "").strip()
            if fp:
                by_stem.setdefault(Path(fp).stem, s)
                by_stem.setdefault(Path(fp).name, s)
            key = _title_key(s.get("title"))
            if key:
                by_title.setdefault(key, []).append(s)
            # 영상 꼬리말(@방송 날짜)을 뗀 제목으로도 찾아요 (뮤직앱이 정리한 제목으로 물어와요)
            _tc = _strip_video_tail(s.get("title"))
            key_c = _title_key(_tc)
            if key_c and key_c != key:
                by_title.setdefault(key_c, []).append(s)
            # '가수 - 제목' 꼴이면 제목만으로도 찾아요 (BLUE처럼 제목만 부를 때)
            _t = str(s.get("title") or "")
            if " - " in _t:
                _tail = _t.split(" - ", 1)[1].strip()
                key2 = _title_key(_tail)
                if key2 and key2 != key:
                    by_title.setdefault(key2, []).append(s)
        _BF_CACHE.update({"path": str(p), "mtime": m, "songs": songs,
                          "by_vid": by_vid, "by_stem": by_stem, "by_title": by_title})
        return _BF_CACHE


def lookup_backfill(vid=None, file_stem=None):
    """백필 파일에서 곡 한 곡을 찾아요. 유튜브 주소(vid)나 파일 이름(stem)으로 찾아요."""
    bf = load_backfill()
    vid = str(vid or "").strip()
    if vid and vid in bf["by_vid"]:
        return bf["by_vid"][vid]
    stem = str(file_stem or "").strip()
    if stem:
        if stem in bf["by_stem"]:
            return bf["by_stem"][stem]
        base = Path(stem).stem
        if base in bf["by_stem"]:
            return bf["by_stem"][base]
    return None


def lookup_by_title(title, artist=None, duration=None):
    """백필 파일에서 제목으로 곡을 찾아요. 가사 가져올 때 깨끗한 가수·제목을 쓰려고요.

    같은 제목이 여러 곡이면 가수가 맞는 것을 먼저, 길이가 가까운 것을 먼저 골라요
    (롤린처럼 원본·새 버전이 따로 있을 때, 틀고 있는 곡 길이와 맞는 쪽을 골라요).
    """
    key = _title_key(title)
    if not key:
        return None
    cands = list(load_backfill()["by_title"].get(key) or [])
    if not cands:
        return None
    cands = [c for c in cands if (c.get("title") or "").strip() and (c.get("artist") or "").strip()]
    if not cands:
        return None
    akey = _title_key(artist)
    try:
        dur = float(duration) if duration else 0
    except (TypeError, ValueError):
        dur = 0

    def _score(c):
        score = 0
        if akey and akey in _title_key(c.get("artist")):
            score += 100
        if dur:
            try:
                d = float(c.get("duration_sec") or 0)
            except (TypeError, ValueError):
                d = 0
            if d:
                score -= abs(d - dur)
        return score

    cands.sort(key=_score, reverse=True)
    return cands[0]

def get_lyrics_offset(artist, title, duration_sec=None):
    """노래 정보에 저장된 가사 밀림(초)을 돌려줘요. 잰 적 없으면 None."""
    try:
        c = lookup_by_title(title, artist, duration_sec)
        if not c:
            return None
        v = c.get("lyrics_offset_sec")
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        v = float(v)
        if v != v or v < -120 or v > 120:
            return None
        return round(v, 2)
    except Exception:
        return None


def is_lyrics_offset_checked(artist, title, duration_sec=None):
    """가사 밀림을 잰 적 있는지 (밀림 0으로 잰 것도, 못 잰 것도 포함)."""
    try:
        c = lookup_by_title(title, artist, duration_sec)
        if not c:
            return False
        if isinstance(c.get("lyrics_offset_sec"), (int, float)) and not isinstance(c.get("lyrics_offset_sec"), bool):
            return True
        return str(c.get("lyrics_offset_status") or "") == "unmeasurable"
    except Exception:
        return False


def set_lyrics_offset(artist, title, offset, duration_sec=None):
    """가사 밀림(초)을 노래 정보에 저장해요. 0도 저장해요 (이미 맞는 거예요)."""
    try:
        off = round(float(offset), 2)
    except (TypeError, ValueError):
        return False
    if off < -120 or off > 120:
        return False
    return _set_lyrics_offset_field(
        artist, title, duration_sec,
        {"lyrics_offset_sec": off,
         "lyrics_offset_status": "ok",
         "lyrics_offset_at": datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M")})


def mark_lyrics_offset_unmeasurable(artist, title, duration_sec=None):
    """가사 밀림을 잴 수 없는 곡이라고 노래 정보에 적어요 (가사·자막 없음)."""
    return _set_lyrics_offset_field(
        artist, title, duration_sec,
        {"lyrics_offset_status": "unmeasurable",
         "lyrics_offset_at": datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M")})


def _set_lyrics_offset_field(artist, title, duration_sec, fields):
    """백필 파일에서 곡을 찾아서 가사 밀림 값을 적어요. (임시 파일로 쓰고 바꿔요.)"""
    try:
        c = lookup_by_title(title, artist, duration_sec)
        if not c:
            return False
        entry_id = str(c.get("id") or "")
        if not entry_id:
            return False
        now = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST")
        with _BF_WRITE_LOCK:
            p = BACKFILL_FILE
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if not isinstance(raw, dict) or not isinstance(raw.get("songs"), list):
                    return False
            except (OSError, ValueError):
                return False
            found = None
            for s in raw["songs"]:
                if isinstance(s, dict) and str(s.get("id") or "") == entry_id:
                    found = s
                    break
            if found is None:
                return False
            found.update(fields)
            raw["count"] = len(raw["songs"])
            raw["updated_at"] = now
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".tmp")
                tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                tmp.replace(p)
            except OSError:
                return False
            with _BF_LOCK:
                _BF_CACHE.update({"path": None, "mtime": 0.0, "songs": None,
                                  "by_vid": {}, "by_stem": {}, "by_title": {}})
            return True
    except Exception:
        return False


_GENERIC_ARTIST = {"youtube", "유튜브", "kbs", "mbc", "sbs", "mnet", "엠넷",
                   "kbs kpop", "mbckpop", "sbs 인기가요", "m countdown",
                   "music bank", "뮤직뱅크", "음악중심", "인기가요", "unknown",
                   "알 수 없음", "various artists", "smtown", "hybe labels", "jyp entertainment", "yg entertainment", "starship", "1thek", "stone music", "kakao entertainment", "genie music", "dreamus", "pledis entertainment", "source music", "ador", "belift lab"}


def collection_gate(title="", artist="", channel=""):
    """수집 품질 관문: 방송 풀제목을 곡 제목으로 줄이고, 가수 누락을 채널명으로 메우지 않아요.

    돌려주는 값: (깨끗한 제목, 깨끗한 가수, 문제 목록)
    가수를 못 찾으면 빈칸으로 두고 '가수확인필요'를 붙여, 방송 채널이 가수로 굳는 것을 막아요.
    """
    raw = str(title or "").strip()
    ch = str(channel or artist or "").strip()
    clean_t = clean_title(raw, ch) if raw else ""
    clean_a = ""
    for cand in (artist_hint(raw, ch), str(artist or "").strip()):
        c = str(cand or "").strip()
        if c and c.lower() not in _GENERIC_ARTIST and _valid_artist2(c):
            clean_a = c
            break
    # '가수 - 곡' 꼴이 제목에 남아 있으면 앞부분을 가수로, 뒷부분을 제목으로 나눠요.
    if " - " in clean_t:
        head, tail = [x.strip() for x in clean_t.split(" - ", 1)]
        if tail and head and head.lower() not in _GENERIC_ARTIST and _valid_artist2(head):
            if not clean_a:
                clean_a = head
            if _norm_loose(head) == _norm_loose(clean_a):
                clean_t = tail
    problems = []
    if is_non_music(raw, artist, ch):
        problems.append("뉴스성제목")
    if not clean_a:
        problems.append("가수확인필요")
    if not clean_t:
        problems.append("제목확인필요")
    return clean_t, clean_a, problems


def record_song(video_id="", title="", artist="", channel="", duration_sec=None,
                file_path="", source="", chart_date=""):
    """새로 받은 곡을 백필 파일에도 적어요. 받을 때 한 번만 정리해서 적어요.

    이미 있는 곡이면 제목·가수가 빈칸일 때만 채우고, 있는 값은 그대로 둬요.
    없는 곡이면 새로 한 줄 추가해요. 파일은 통째로 갈아끼우지 않고, 임시 파일로 쓰고 바꿔요.
    """
    vid = str(video_id or "").strip()
    stem = Path(str(file_path or "")).stem if file_path else ""
    entry_id = vid or ("upload:" + re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-") if stem else "")
    if not entry_id:
        return False
    # 가수는 제목에서 뽑는 게 먼저고, 부른 사람 이름(artist)은 채널 이름 대신 써요.
    ch = str(channel or artist or "")
    try:
        m = normalize(vid, title, ch)
    except Exception:
        m = {}
    clean_title = (m.get("title") or "").strip()
    clean_artist = (m.get("artist") or "").strip()
    # 수집 관문: 방송 풀제목은 줄이고, 가수 누락은 채널명으로 메우지 않아요.
    _gt, _ga, _problems = collection_gate(title, artist, ch)
    if _gt:
        clean_title = _gt
    clean_artist = _ga
    tags = list(m.get("tags") or [])
    for _p in _problems:
        if _p not in tags:
            tags.append(_p)
    official = bool(m.get("official")) and not _problems and not is_isolated_video(vid)
    now = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST")
    with _BF_WRITE_LOCK:
        p = BACKFILL_FILE
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not isinstance(raw.get("songs"), list):
                raw = {"version": 1, "updated_at": now, "count": 0, "songs": []}
        except (OSError, ValueError):
            raw = {"version": 1, "updated_at": now, "count": 0, "songs": []}
        songs = raw["songs"]
        found = None
        for s in songs:
            if not isinstance(s, dict):
                continue
            if vid and str(s.get("youtube_id") or s.get("id") or "") == vid:
                found = s
                break
            if not vid and str(s.get("id") or "") == entry_id:
                found = s
                break
        if found is None:
            try:
                dur = int(duration_sec) if duration_sec else None
            except (TypeError, ValueError):
                dur = None
            songs.append({
                "id": entry_id,
                "title": clean_title,
                "artist": clean_artist,
                "album": "",
                "duration_sec": dur,
                "official": official,
                "youtube_id": vid,
                "file_path": str(file_path or ""),
                "tags": tags,
                "source": str(source or ""),
                "chart_date": str(chart_date or ""),
                "added_at": datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S"),
            })
        else:
            # 빈칸만 채워요. 있는 제목·가수는 그대로 둬요.
            if not (found.get("title") or "").strip() and clean_title:
                found["title"] = clean_title
            if not (found.get("artist") or "").strip() and clean_artist:
                found["artist"] = clean_artist
            if clean_title and clean_artist:
                found["official"] = bool(found.get("official")) or official
                old_tags = list(found.get("tags") or [])
                for t in tags:
                    if t not in old_tags:
                        old_tags.append(t)
                found["tags"] = old_tags
            if file_path and not (found.get("file_path") or "").strip():
                found["file_path"] = str(file_path)
            if duration_sec and not found.get("duration_sec"):
                try:
                    found["duration_sec"] = int(duration_sec)
                except (TypeError, ValueError):
                    pass
        raw["count"] = len(songs)
        raw["updated_at"] = now
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            tmp.replace(p)
        except OSError:
            return False
        with _BF_LOCK:
            _BF_CACHE.update({"path": None, "mtime": 0.0, "songs": None,
                              "by_vid": {}, "by_stem": {}, "by_title": {}})
        return True


def _quote_in_paren(s, m):
    """(From "Zootopia 2")처럼 괄호 안에 든 따옴표는 곡 제목이 아니에요."""
    before = s[:m.start()].rstrip()
    return before.endswith("(") or bool(re.search(r"\(\s*(?:from|feat|with|ost|prod)\.?\s*$", before, re.I))


def _strip_noise_brackets(s):
    """[최초공개]·(Official MV)·[고화질] 같은 종류 표시 괄호만 떼요.

    리믹스·일본어판처럼 곡을 구분하는 표시는 괄호째 남겨요.
    """
    def _repl(m):
        inner = m.group(1)
        if _DISTINCTION.search(inner):
            return m.group(0)
        return " " if _NOISE_BRACKET.search(inner) else m.group(0)
    return re.sub(r"[\[\(【（]([^\]\)】）]*)[\]\)】）]", _repl, str(s or ""))


def _norm_loose(s):
    return re.sub(r"[^0-9a-z가-힣]+", "", str(s or "").lower())


def _dedupe_title_segments(s, channel=""):
    """반복되는 채널명·꼬리말을 떼요. (예: 'IU - 밤편지 | IU' → 'IU - 밤편지')"""
    out = str(s or "").strip()
    ch = _norm_loose(channel)
    # '|' 로 나뉜 꼬리말 중 채널명과 같거나 이미 나온 조각은 버려요.
    if "|" in out:
        parts = [x.strip() for x in out.split("|") if x.strip()]
        kept, seen = [], set()
        for i, part in enumerate(parts):
            key = _norm_loose(part)
            if key and key in seen:
                continue
            if i > 0 and ch and key and (key == ch or key in ch or ch in key):
                continue
            seen.add(key)
            kept.append(part)
        out = " | ".join(kept) if kept else out
    # '채널 - 채널 - 곡' 처럼 같은 이름이 앞에 반복되면 한 번만 남겨요.
    for _ in range(2):
        m = re.match(r"^(.{1,30}?)\s*[-–—]\s*(.{1,30}?)\s*[-–—]\s*(\S.*)$", out)
        if m and _norm_loose(m.group(1)) and _norm_loose(m.group(1)) == _norm_loose(m.group(2)):
            out = m.group(1).strip() + " - " + m.group(3).strip()
        else:
            break
    # 끝에 채널명이 한 번 더 붙은 경우 떼요.
    if ch and " - " in out:
        head, _, tail = out.rpartition(" - ")
        if head.strip() and _norm_loose(tail) == ch:
            out = head.strip()
    return out



def _strip_program_tail(s):
    """제목 꼬리의 방송 프로그램 표시를 떼요. (프로그램 태그는 따로 뽑아요.)"""
    out = str(s or "")
    def _bracket(m):
        return " " if any(pat.search(m.group(1)) for _label, pat in PROGRAM_PATTERNS) else m.group(0)
    out = re.sub(r"[\[\(【（]([^\]\)】）]*)[\]\)】）]", _bracket, out)
    if "|" in out:
        parts = [x.strip() for x in out.split("|") if x.strip()]
        kept = [parts[0]] + [x for x in parts[1:]
                              if not any(pat.search(x) for _label, pat in PROGRAM_PATTERNS)] if parts else parts
        out = " | ".join(kept)
    out = re.sub(r"\s+(?:유희열의\s*)?(?:스케치북|비긴어게인|열린음악회|복면가왕|인기가요|음악방송|뮤직뱅크|음악중심|엠카운트다운|가요대제전|가요대전|불후의\s*명곡)\s*$",
                 "", out, flags=re.I)
    return out.strip(" -–—|·,")


def _clean_title_base(raw, channel=""):
    """제목을 깔끔하게 거릅니다. 원본은 normalize()의 raw_title에 따로 남아요.

    최초공개·고화질·해시태그·반복 채널명·종류 표시는 지우고,
    리믹스·일본어판 같은 구분 표시는 남겨요.
    """
    s = str(raw or "").strip()
    if not s or _KEEP_RAW.search(s):
        return s
    out = _strip_noise_brackets(s)                 # [#SMTM11/풀버전] 같은 괄호 먼저
    out = re.sub(r"#\S+", " ", out)               # 해시태그
    out = re.sub(r"^\s*(?:show\s*me\s*the\s*money\s*\d*|쇼미더머니\s*\d+)\s+", "", out, flags=re.I)
    out = re.sub(r"^\s*\d{6}\s+", "", out)        # 200222 같은 날짜 머리말
    out = out.replace("♬", " ")
    out = re.sub(r"\s*@\s*[^|]*$", "", out) if re.search(r"@\s*(?:본선|세미|결승|예선|무대|stage|performance|final|semi)", out, re.I) else out
    out = re.sub(r"\s*[-–—|]?\s*(?:full\s*ver\.?|풀버전|ep\.?\s*\d+)\s*$", "", out, flags=re.I)
    out = re.sub(r"^\s*\d{6}\s+", "", out)        # 200222 같은 날짜 머리말
    out = out.replace("♬", " ")
    out = re.sub(r"\s*@\s*[^|]*$", "", out) if re.search(r"@\s*(?:본선|세미|결승|예선|무대|stage|performance|final|semi)", out, re.I) else out
    out = re.sub(r"\s*[-–—|]?\s*(?:full\s*ver\.?|풀버전|ep\.?\s*\d+)\s*$", "", out, flags=re.I)
    out = _strip_video_tail(out)                   # @방송 날짜 꼬리말
    out = _strip_noise_brackets(out)               # [최초공개] (Official MV) 등
    out = _MARK_BRACKET.sub(" ", out)
    for _ in range(3):
        nxt = _MARK_TAIL.sub("", out)
        nxt = re.sub(r"\s*[-–—|]?\s*(?:최초\s*공개|고화질|premiere)\s*[!！]?\s*$", "", nxt, flags=re.I)
        if nxt == out:
            break
        out = nxt
    # 괄호 없이 붙은 최초공개·고화질 표시도 떼요.
    out = re.sub(r"최초\s*공개|고화질|full\s*hd|\bfhd\b|\buhd\b|\b4k\b|\b8k\b|1080p|720p",
                 " ", out, flags=re.I)
    out = _strip_program_tail(_dedupe_title_segments(out, channel))
    picks = [m for m in _Q_DOUBLE.finditer(out) if not _quote_in_paren(out, m)]
    if not picks:
        picks = [m for m in _Q_SINGLE.finditer(out) if not _quote_in_paren(out, m)]
    if len(picks) == 1:
        picked = picks[0].group(1).strip()
        outside = out[:picks[0].start()] + " " + out[picks[0].end():]
        keep = []
        for m in re.finditer(r"[\[\(【（]([^\]\)】）]*(?:remix|리믹스|japanese|일본어|english|영어판|acoustic|어쿠스틱"
                             r"|instrumental|\binst\.?\b|\bmr\b|sped\s*up|slowed|remaster|리마스터"
                             r"|\blive\b|라이브|feat\.?|featuring)[^\]\)】）]*)[\]\)】）]", outside, re.I):
            keep.append("(" + m.group(1).strip() + ")")
        if re.search(r"\bremix\b|리믹스", outside, re.I) and not any(
                "remix" in k.lower() or "리믹스" in k for k in keep):
            keep.append("(Remix)")
        out = picked + (" " + " ".join(keep) if keep else "")
    out = re.sub(r"\s{2,}", " ", out).strip(" -–—|·,")
    out = _strip_program_tail(_dedupe_title_segments(out, channel))
    out = re.sub(r"^\s*\d{6}\b\s*", "", out)
    out = re.sub(r"\[\s*\]|^\[\s+", "", out).strip(" -–—|·,")
    out = re.sub(r"\s*\|\s*$", "", out)
    return out if len(out) >= 2 else s

def _hangul_only(name):
    """'BTS (방탄소년단)' → '방탄소년단', 'IVE 아이브' → '아이브', '헤이즈(Heize)' → '헤이즈'.

    괄호 밖에 우리말이 있으면 그쪽을 먼저 써요 — '(여자)아이들((G)I-DLE)' → '아이들'.
    """
    s = str(name or "").strip()
    outer = re.sub(r"\([^)]*\)", " ", s).strip()
    if _HANGUL.search(outer):
        toks = [t for t in re.split(r"\s+", outer) if _HANGUL.search(t)]
        if toks:
            return " ".join(toks)
    m = re.search(r"\(([^)]*)\)", s)
    if m and _HANGUL.search(m.group(1)):
        return m.group(1).strip()
    return outer or s


def _valid_artist(a):
    a = str(a or "").strip()
    if not a or len(a) > 24:
        return False
    if re.search(r"['\"‘’“”\[\]\(\)\|/:·,]", a):
        return False
    if re.match(r"^[\d\W]", a):
        return False
    if re.search(r"(회|차|방송|커버|cover|feat|featuring|prod|official|채널)", a, re.I):
        return False
    if a in _BLOCKED_TAGS:
        return False
    # 프로그램 이름(나는가수다·쇼미더머니 등)은 가수 이름이 아니에요.
    for _label, _pat in PROGRAM_PATTERNS:
        if _pat.search(a):
            return False
    return True



# ---------------------------------------------------------------------------
# 261213-1035: '가수 _ 영어(우리말)' 꼴 제목·가수 정리 (참고 구현 검증본 반영)
# 원인: 기존 clean_title 은 [MV] 만 떼고 남은 '가수 _ 곡' 을 두었고,
#       artist_hint 는 '_' 뒤에 공백이 없으면 가수를 못 뽑아 채널명(1theK)이 가수가 됐다.
# ---------------------------------------------------------------------------
_KEEP_PAREN = re.compile(
    r"feat|featuring|live|라이브|remix|리믹스|acoustic|어쿠스틱|instrumental|"
    r"inst\.?|mr\b|remaster|리마스터|japanese|일본어|english\s*(?:ver|version)|"
    r"영어판|sped\s*up|slowed|ver\.?|version|unplugged|demo|teaser|티저|"
    r"original|오리지널|re-?recording|re-?recorded|mix|믹스|club\s*mix|extended|"
    r"radio\s*edit", re.I)
_PROGRAM2 = re.compile(
    r"스케치북|sketchbook|뮤직뱅크|music\s*bank|인기가요|inkigayo|음악중심|"
    r"music\s*core|엠카운트다운|m\s*countdown|쇼챔피언|show\s*champion|더쇼|"
    r"the\s*show|쇼미더머니|smtm|show\s*me\s*the\s*money|킬링보이스|killing\s*voice|"
    r"불후의명곡|immortal\s*songs|복면가왕|mask\s*singer|나는가수다|i\s*am\s*a\s*singer|"
    r"싱어게인|sing\s*again|히든싱어|hidden\s*singer|비긴어게인|begin\s*again|"
    r"열린음악회|가요대제전|가요대전|더시즌즈|the\s*seasons|라디오|radio|"
    r"뮤직\s*비디오|music\s*video|kbs|mbc|sbs|mnet|엠넷|jtbc|tvn|ebs|아리랑|arirang", re.I)
_BUILTIN_ARTISTS = {"잔나비", "아이유", "폴킴", "벤", "형돈이와 대준이", "BMK", "볼빨간사춘기",
                    "방탄소년단", "BTS", "블랙핑크", "트와이스", "세븐틴", "뉴진스", "아이브",
                    "르세라핌", "엔플라잉", "N.Flying", "임영웅", "송가인", "장윤정"}
_BLOCKED_ARTIST_WORDS = {"K-POP", "KPOP", "POP", "ROCK", "JAZZ", "BALLAD", "R&B", "HIPHOP",
                         "HIP-HOP", "EDM", "OST", "MV", "M/V", "LIVE", "BEST", "HITS"}
_KNOWN_ARTISTS = {"set": None}


def _known_artists():
    """가수 이름 목록: 백필 파일(정리본)에서 읽어요. 없으면 작은 목록으로."""
    if _KNOWN_ARTISTS["set"] is not None:
        return _KNOWN_ARTISTS["set"]
    s = set(_BUILTIN_ARTISTS)
    try:
        bf = json.loads(BACKFILL_FILE.read_text(encoding="utf-8"))
        for song in bf.get("songs") or []:
            a = str(song.get("artist") or "").strip()
            if a and len(a) <= 24:
                s.add(a)
    except Exception:
        pass
    _KNOWN_ARTISTS["set"] = s
    return s


def _valid_artist2(a):
    """기존 _valid_artist + 함정 낱말(K-POP·OST·MV)과 프로그램 이름 거르기."""
    a = str(a or "").strip()
    if not _valid_artist(a):
        return False
    if a.upper() in _BLOCKED_ARTIST_WORDS:
        return False
    if _PROGRAM2.search(a):
        return False
    return True


def _is_artist_name(txt):
    """알려진 가수 이름으로 시작하나요? ('잔나비 [뮤직뱅크...]' -> 잔나비)"""
    t = str(txt or "").strip()
    for a in _known_artists():
        if t == a or t.startswith(a + " ") or t.startswith(a + "[") or t.startswith(a + "("):
            return a
    return ""


def _clean_paren_segment(seg):
    """괄호 한 덩어리 정리: 'LILAC(라일락)' -> '라일락', '벤(BEN)' -> '벤'."""
    seg = seg.strip()

    def _en_ko(mm):
        outer, inner = mm.group(1), mm.group(2)
        if "feat" in outer.lower() or "feat" in inner.lower():
            return mm.group(0)
        return inner

    seg = re.sub(r"([A-Za-z][A-Za-z0-9'’& .\-]*?)\(([^()]*[가-힣][^()]*)\)", _en_ko, seg)

    def _feat_fix(mm):
        # 원래 대소문자·표기는 그대로 두고, 안쪽 이중언어 이름만 우리말로 정리해요.
        inner = mm.group(1)
        inner = re.sub(r"([A-Za-z][A-Za-z .&]*)\(([^()]*[가-힣][^()]*)\)", r"\2", inner)
        inner = re.sub(r"([가-힣][가-힣 ]*)\([A-Za-z0-9 .&]+\)", r"\1", inner)
        return mm.group(0)[:mm.start(1) - mm.start(0)] + inner.strip() + ")"

    seg = re.sub(r"\((?:Feat\.?|featuring)\s+([^()]*(?:\([^()]*\))?[^()]*)\)", _feat_fix, seg, flags=re.I)

    def _drop_ascii_paren(mm):
        inner = mm.group(1)
        if _KEEP_PAREN.search(inner):
            return "(" + inner + ")"
        if re.search(r"[A-Za-z]", inner) and not _HANGUL.search(inner):
            return ""
        return mm.group(0)

    seg = re.sub(r"\(([^()]*)\)", _drop_ascii_paren, seg)
    return re.sub(r"\s{2,}", " ", seg).strip(" -–—|·,")


def _clean_title_extra(s, channel=""):
    """기존 clean_title 결과에서 남은 '가수 _ 영어(우리말)' 꼴을 마저 정리해요."""
    s = str(s or "").strip()
    s = s.replace("♬", " ").replace("♪", " ")
    # 1) 앞 [채널/가수] 괄호 떼기 (구분 표시는 남겨요)
    while True:
        m = re.match(r"^\s*\[([^\]]{1,40})\]\s*", s)
        if not m:
            break
        inner = m.group(1)
        if _KEEP_PAREN.search(inner) or re.search(r"remix|리믹스|live|라이브", inner, re.I):
            break
        s = s[m.end():].strip()
    # 2) 따옴표 안 곡 제목 (닫는 따옴표가 없어도, 가수 뒤 따옴표면 뒤를 써요)
    q = re.search(r"(?<![0-9A-Za-z가-힣])['‘’\"“”]\s*([^'‘’\"“”]{1,60}?)\s*['‘’\"“”](?![0-9A-Za-z가-힣])", s)
    if q:
        s = q.group(1).strip()
    else:
        m = re.match(r"^(.{1,40}?)\s*(?<![0-9A-Za-z가-힣])['‘’\"“”]\s*(.+)$", s)
        if m and (_HANGUL.search(m.group(1)) or re.search(r"\([^)]*[가-힣][^)]*\)", m.group(1))):
            s = m.group(2).strip()
    # 3) 앞 '가수 _ ' / '가수 - ' 떼기 ('_' 는 ' _ ' 또는 ')_' 꼴일 때만 구분자)
    m = re.match(r"^(.{1,40}?)(\s+_\s+|(?<=[)\]])\s*_\s*|\s+[-–—]\s+)(.+)$", s)
    if m:
        pre, rest = m.group(1).strip(), m.group(3).strip()
        sep = m.group(2)
        if _is_artist_name(rest) or _PROGRAM2.search(rest.split("[")[0]):
            s = pre
        elif "_" in sep:
            # 밑줄 구분자: '[MV] IU(아이유)_LILAC(라일락)' 처럼 앞이 가수인 경우를 떼요.
            bilingual = bool(re.search(r"\([^)]*[가-힣][^)]*\)", pre)) or (
                _HANGUL.search(pre) and re.search(r"\([A-Za-z0-9 .&]+\)", pre))
            if (bilingual or _HANGUL.search(pre) or _is_artist_name(pre)
                    or re.search(r"\([^()]*[가-힣][^()]*\)", rest)):
                s = rest
        else:
            # 하이픈 구분자: 기존 계약대로 앞 가수를 남기는 게 기본이에요.
            # 앞이 이중언어 이름('잔나비 JANNABI - ...')이거나, 채널이 음악방송이고
            # 앞이 가수 이름일 때만 떼요.
            # 괄호 밖에 영문 이름이 함께 있는 이중언어 표기('잔나비 JANNABI - ...')만 봐요.
            # '(Feat. 릴보이)' 같은 괄호 안 영문은 이중언어 표기가 아니에요.
            _pre_out = re.sub(r"\([^()]*\)", " ", pre)
            # 괄호 밖에 우리말과 영문이 함께 있어야 '이중언어 가수 표기'예요.
            bilingual = bool(_HANGUL.search(_pre_out) and re.search(r"[A-Za-z]", _pre_out))
            # '(Feat. ...)' 처럼 곡 정보가 섞인 앞부분은 가수 이름이 아니에요.
            _pre_plain = "(" not in pre and ")" not in pre
            if bilingual or (_PROGRAM2.search(channel or "") and _pre_plain
                             and _is_artist_name(pre)):
                s = rest
    # 4) 괄호 정리
    s = _clean_paren_segment(s)
    # 5) 꼬리말 정리
    s = re.sub(r"\s*\[[^\]]*(?:SUB|MV|OFFICIAL|가사|lyrics?)[^\]]*\]\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*\bOFFICIAL\s+(?:MV|M/V|VIDEO)\b\s*$", "", s, flags=re.I)
    while "|" in s:
        head, _, tail = s.rpartition("|")
        if len(head.strip()) < 2:
            break
        if _PROGRAM2.search(tail) or re.search(
                r"live|clip|ep\.?\s*\d|festival|페스티벌|방송|\bost\b", tail, re.I):
            s = head.strip()
        else:
            break
    s = re.sub(r"\s*\d{6,8}\s*$", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" -–—|·,")
    return s if len(s) >= 2 else str(s or "").strip()


def _artist_hint_extra(raw, channel=""):
    """'_'/'-' 뒤에 공백이 없어도 가수를 뽑아요. '곡 - 가수' 꼴이면 뒤를 가수로."""
    s = re.sub(r"#\S+", " ", str(raw or "")).strip()
    s = re.sub(r"^\s*\[[^\]]*\]\s*", "", s)
    if RISKY.search(s):
        return ""
    # 0) '곡 - 가수' 꼴
    m = re.match(r"^(.{1,60}?)\s+[-–—]\s+(.+)$", s)
    if m and _is_artist_name(m.group(2)):
        return _is_artist_name(m.group(2))
    # 1) 공백 있는 구분자
    m = re.match(r"^(.{1,28}?)\s*(?:[-–—:]|_)\s+\S", s)
    if m:
        cand = _hangul_only(m.group(1))
        if _valid_artist2(cand):
            return cand
    # 2) 공백 없는 '_'/'-': 앞이 우리말을 품고 있거나 이중언어일 때만
    m = re.match(r"^(.{1,28}?)\s*(?:[-–—]|_)\s*\S", s)
    if m:
        pre = m.group(1)
        if _HANGUL.search(pre) or re.search(r"\([^)]*[가-힣][^)]*\)", pre):
            cand = _hangul_only(pre)
            if _valid_artist2(cand):
                return cand
    # 3) 따옴표 앞 가수 (Don't 같은 줄임말은 제외)
    m = re.match(r"^(.{1,28}?)\s*(?<![0-9A-Za-z가-힣])['‘’\"“”]", s)
    if m:
        cand = _hangul_only(m.group(1))
        if _valid_artist2(cand):
            return cand
        for tok in reversed(re.split(r"\s+", m.group(1))):
            if tok in _known_artists():
                return tok
    # 4) '곡 | 가수' 꼴
    m = re.search(r"\|\s*([가-힣][가-힣 ]{0,20}?)\s*(?:\(|\s+EP\b|\s*\[|$)", s)
    if m:
        cand = m.group(1).strip()
        if _valid_artist2(cand):
            return cand
    return ""


def _artist_hint_base(raw, channel):
    s = _MARK_BRACKET.sub(" ", _strip_noise_brackets(re.sub(r"#\S+", " ", str(raw or "")))).strip()
    if RISKY.search(s):
        return ""
    m = re.match(r"^(.{1,28}?)\s*(?:[-–—:]|_)\s+\S", s)
    cand = _hangul_only(m.group(1)) if m else ""
    if _valid_artist(cand):
        return cand
    m = (re.match(r"^(.{1,28}?)\s*[\"“”]", s) or
         re.match(r"^(.{1,28}?)\s*(?<![0-9A-Za-z가-힣])['‘’]", s))
    cand = _hangul_only(m.group(1)) if m else ""
    if _valid_artist(cand):
        return cand
    return ""


def channel_label(channel, data=None):
    data = data or _empty()
    ch = str(channel or "").strip()
    if not ch:
        return ""
    tbl = data.get("channels") or {}
    if ch in tbl:
        return str(tbl[ch])
    low = {str(k).lower(): v for k, v in tbl.items()}
    return str(low.get(ch.lower(), ""))


def is_official(raw, channel, data=None):
    data = data or _empty()
    ch = str(channel or "").strip()
    t = str(raw or "")
    # 리메이크·7080 버전은 공식이 아니에요. (빅뱅 빼빼 7080 버전)
    if re.search(r"7080|리메이크|remake", t, re.I):
        return False
    # 커버·리액션·직캠은 제목에 공식 표시가 있어도 공식 음원이 아니에요.
    if re.search(r"(?<!버스)커버(?!스커)|\bcover\b|리액션|reaction|직캠|fancam", t, re.I):
        return False
    if ch and ch.lower() in {str(c).lower() for c in (data.get("official_channels") or [])}:
        return True
    if ch and ch.lower().endswith(" - topic"):
        # 유튜브 공식 가수 채널(Topic)이에요. 공식 음원이에요.
        return True
    # 'TAEYEON Official'처럼 공식으로 끝나는 가수 채널이에요. (팬 채널은 빼요.)
    if re.search(r"(?:official|공식)\s*$", ch, re.I) and not re.search(r"fan|팬", ch, re.I):
        return True
    if re.search(r"official\s*(?:mv|video|audio|music\s+video)", t, re.I):
        return True
    # 채널 이름이 제목 앞 가수 이름과 똑같으면 가수 본인 채널로 봐요.
    _hint = artist_hint(t, ch)
    if _hint and _norm_loose(_hint) and _norm_loose(_hint) == _norm_loose(ch):
        return True
    # 제목에 MV/M/V만 있을 때는 채널이 가수 본인 채널일 때만 공식이에요.
    if re.search(r"\bm/v\b|\bmv\b", t, re.I):
        artist = t.split("-")[0].strip()
        cl = ch.lower()
        al = artist.lower()
        if cl and al and (cl in al or al in cl):
            return True
        if "official" in cl:
            return True
        return False
    return False


def load_artist_aliases(path=None):
    """이름 연결 목록(data/music_artist_aliases.json)을 읽어 모양을 맞춰 돌려줘요.

    새 가수는 artists에 한글 이름을 키로 한 줄 추가하면 돼요.
    모양이 깨진 줄은 건너뛰고, 파일이 바뀌면 다시 읽어요(서버 재시작 없이 반영).
    """
    p = Path(path) if path else DEFAULT_META_FILE.parent / "music_artist_aliases.json"
    try:
        m = p.stat().st_mtime
    except OSError:
        return {}
    with _ALIAS_LOCK:
        if _ALIAS_CACHE["path"] == str(p) and _ALIAS_CACHE["mtime"] == m:
            return _ALIAS_CACHE["table"]
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            artists = raw.get("artists") if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            artists = {}
        table = {}
        if isinstance(artists, dict):
            for ko, info in artists.items():
                if not isinstance(ko, str) or not ko.strip() or not isinstance(info, dict):
                    continue
                official = str(info.get("official") or "").strip()
                raw_aliases = info.get("aliases") or []
                if isinstance(raw_aliases, str):
                    raw_aliases = [raw_aliases]
                aliases, seen = [], {_norm_loose(ko), _norm_loose(official)}
                if isinstance(raw_aliases, list):
                    for x in raw_aliases:
                        x = str(x or "").strip()
                        if x and _norm_loose(x) not in seen:
                            seen.add(_norm_loose(x))
                            aliases.append(x)
                raw_tags = info.get("tags") or []
                if isinstance(raw_tags, str):
                    raw_tags = [raw_tags]
                tags = [str(x).strip() for x in raw_tags if str(x or "").strip()] \
                    if isinstance(raw_tags, list) else []
                table[ko.strip()] = {"official": official, "aliases": aliases,
                                     "group": str(info.get("group") or "").strip(),
                                     "agency": str(info.get("agency") or "").strip(),
                                     "tags": tags}
        _ALIAS_CACHE.update({"path": str(p), "mtime": m, "table": table})
        return table


def artist_alias_problems(table=None):
    """이름 연결 목록에서 겹치거나 빠진 곳을 찾아 쉬운 말로 돌려줘요. 없으면 빈 목록이에요."""
    table = load_artist_aliases() if table is None else table
    problems, seen = [], {}
    for ko, info in (table or {}).items():
        info = info if isinstance(info, dict) else {}
        if not str(info.get("official") or "").strip():
            problems.append("%s: 공식 이름이 없어요" % ko)
        names = [ko, info.get("official") or ""] + list(info.get("aliases") or [])
        for name in names:
            key = _norm_loose(name)
            if not key:
                continue
            if key in seen and seen[key] != ko:
                problems.append("%s 이름이 %s와 %s에 겹쳐요" % (name, seen[key], ko))
            seen.setdefault(key, ko)
    return problems


def _artist_alias_norms(name):
    """가수 이름과 연결 목록(한글·공식 영어 이름)을 맞춘 이름 집합으로 돌려줘요.

    그룹 이름은 일부러 넣지 않아요. 개인을 찾을 때 그룹 채널이 대신 뽑히면 안 돼요.
    """
    key = _norm_loose(name)
    if not key:
        return set()
    for ko, info in load_artist_aliases().items():
        names = [ko, info.get("official") or ""] + list(info.get("aliases") or [])
        norms = {_norm_loose(x) for x in names if _norm_loose(x)}
        if key in norms:
            return norms
    return {key}

def program_tags(raw, channel=""):
    """제목·채널에서 방송 프로그램 태그를 뽑아요. (스케치북·비긴어게인·인기가요 등)

    구체 프로그램 이름(뮤직뱅크·쇼미더머니 등)을 찾으면 큰 묶음(음악방송·오디션)은 버려요.
    검증된 구체 이름만 올리는 품질 관문이에요.
    """
    hay = "%s %s" % (raw or "", channel or "")
    out = []
    for label, pat in PROGRAM_PATTERNS:
        if pat.search(hay) and label not in out:
            out.append(label)
    specific = [x for x in out if x not in _GENERIC_PROGRAMS]
    return specific if specific else out


def _artist_record(name):
    """가수 이름을 이름 연결 목록에서 찾아 (한글 이름, 기록)을 돌려줘요. 없으면 ("", None)."""
    key = _norm_loose(name)
    if not key:
        return "", None
    for ko, info in load_artist_aliases().items():
        names = [ko, info.get("official") or ""] + list(info.get("aliases") or [])
        if key in {_norm_loose(x) for x in names if _norm_loose(x)}:
            return ko, info
    return "", None


def verified_artist(name):
    """검증된 가수 한글 이름만 돌려줘요. '회' 같은 제목 조각은 빈 문자열이에요."""
    ko, _info = _artist_record(name)
    if ko:
        return ko
    a = str(name or "").strip()
    if len(a) < 2 or a in _BLOCKED_TAGS or not _valid_artist(a):
        return ""
    return a


def artist_tags(name):
    """가수 태그: 본인 한글 이름과 소속 그룹 이름(검증된 것만)이에요."""
    ko, info = _artist_record(name)
    if not ko:
        v = verified_artist(name)
        return [v] if v else []
    out = [ko]
    for t in (info.get("tags") or []):
        t = str(t).strip()
        if t and t not in out and t not in _BLOCKED_TAGS:
            out.append(t)
    return out


def agency_tags(name="", channel=""):
    """소속사 태그: 가수 기록의 소속사(없으면 그룹 소속사), 채널 이름 순으로 찾아요."""
    ko, info = _artist_record(name)
    if info:
        agency = str(info.get("agency") or "").strip()
        if agency:
            return [_TAG_ALIASES.get(agency, agency)]
        group = str(info.get("group") or "").strip()
        if group:
            _gko, ginfo = _artist_record(group)
            if ginfo and str(ginfo.get("agency") or "").strip():
                a = str(ginfo["agency"]).strip()
                return [_TAG_ALIASES.get(a, a)]
    ch = str(channel or "").strip()
    for pat, agency in _CHANNEL_AGENCY:
        if pat.search(ch):
            return [agency]
    return []


def clean_tags(tags):
    """태그 품질 관문: 중복·한 글자 조각·막힌 말·회차 숫자를 버리고 (남은 것, 버린 것)을 돌려줘요."""
    kept, rejected = [], []
    for raw in tags or []:
        t = str(raw or "").strip()
        t = _TAG_ALIASES.get(t, t)
        if not t:
            continue
        if (t in _BLOCKED_TAGS or re.fullmatch(r"\d+\s*(회|차|화)?", t)
                or re.search(r"(feat\.|featuring|prod\.|official)", t, re.I)
                or (len(t) < 2 and not _artist_record(t)[0])):
            rejected.append(t)
            continue
        if t not in kept:
            kept.append(t)
    return kept, rejected


def _officialish(raw, channel, data, artist=""):
    ch = str(channel or "").strip()
    if is_official(raw, channel, data):
        return True
    if ("official" in ch.lower() or "공식" in ch) and not _FAN_CHANNEL.search(ch):
        return True
    chn = _norm_loose(ch)
    if chn:
        for name in (artist, artist_hint(raw, ch)):
            if name and chn in _artist_alias_norms(name):
                return True
    return False


def video_type(raw, channel="", data=None, artist=""):
    """영상 종류를 나눠요: 공식 음원/공식 뮤직비디오/공연/방송 공연/직캠/연습·안무/커버·리액션.

    종류를 알 수 없으면 빈 문자열이에요. (모르는 것을 공식이라고 하지 않아요.)
    """
    data = data if data is not None else load()
    t = str(raw or "")
    ch = str(channel or "")
    if re.search(r"(?<!버스)커버(?!스커)|\bcover\b|리액션|reaction|따라\s*부르기", t + " " + ch, re.I):
        return "커버·리액션"
    if re.search(r"직캠|fancam|페이스캠|facecam", t + " " + ch, re.I):
        return "직캠"
    if re.search(r"수트\s*댄스|suit\s*dance", t, re.I):
        return "방송 공연"
    if _PRACTICE.search(t):
        return "연습·안무"
    progs = [x for x in program_tags(t, ch) if x != "축제 공연"]
    if progs or _BROADCAST_CHANNEL.search(ch):
        return "방송 공연"
    officialish = _officialish(t, ch, data, artist=artist)
    if officialish and re.search(r"official\s*(?:mv|video|music\s+video)|\bm/v\b|\bmv\b", t, re.I):
        return "공식 뮤직비디오"
    if officialish and (re.search(r"official\s*audio|lyric\s*video|가사\s*영상", t, re.I)
                        or ch.strip().lower().endswith(" - topic")):
        return "공식 음원"
    if re.search(r"\blive\b|라이브|공연|콘서트|concert|무대|축제|페스티벌|festival", t, re.I):
        return "공연"
    if officialish:
        return "공식 음원"
    return ""


def _has_thumbnail(thumbnail):
    if isinstance(thumbnail, (list, tuple)):
        return any(_has_thumbnail(x) for x in thumbnail)
    if isinstance(thumbnail, dict):
        return bool(str(thumbnail.get("url") or thumbnail.get("src") or "").strip())
    return bool(str(thumbnail or "").strip())


def _channel_matches_artist(channel_norm, cand_names):
    """채널 이름이 가수 이름과 맞는지 봐요. 부분일치만으로는 맞다고 하지 않아요.

    'Jinwoo Official'은 진(Jin)과 다르고, 'TAEYEON Official'은 태연과 맞아요.
    한글·영어 이름이 나란히 붙은 채널('임영웅 Lim Young Woong')도 맞아요.
    """
    chn = channel_norm or ""
    for suffix in ("officialchannel", "official", "공식채널", "공식", "topic", "vevo"):
        if chn.endswith(suffix) and len(chn) > len(suffix):
            chn = chn[:-len(suffix)]
            break
    if not chn:
        return False
    cands = {c for c in cand_names if len(c) >= 2}
    if chn in cands:
        return True
    for c in cands:
        if chn.startswith(c) and chn[len(c):] in cands:
            return True
        if chn.endswith(c) and chn[:-len(c)] in cands:
            return True
    return False


def score_official(raw, channel="", data=None, artist="", thumbnail=""):
    """공식 음원 점수(0~100)와 그 이유 태그를 돌려줘요.

    공식 채널·제목 표시·사진·가수 일치는 가점,
    공연·방송·직캠·커버·리액션·최초공개 표시는 감점이에요.
    기존 official(참/거짓)은 그대로 두고, 점수는 따로 더해요.
    """
    data = data if data is not None else load()
    t = str(raw or "")
    ch = str(channel or "").strip()
    score, tags = 10, []
    official_channels = {str(c).lower() for c in (data.get("official_channels") or [])}
    fan_channel = bool(_FAN_CHANNEL.search(ch))
    if ch and ch.lower() in official_channels:
        score += 35; tags.append("공식 채널")
    elif fan_channel:
        score -= 20; tags.append("팬 채널 감점")
    elif ch.lower().endswith(" - topic"):
        score += 40; tags.append("공식 음원 채널")
    elif re.search(r"(?:official|공식)[\]\)]?\s*$", ch, re.I):
        score += 35; tags.append("공식 채널")
    elif "official" in ch.lower() or "공식" in ch:
        score += 25; tags.append("공식 표시 채널")
    elif channel_label(ch, data):
        score += 5; tags.append("알려진 채널")
    if re.search(r"official\s*audio", t, re.I):
        score += 25; tags.append("제목 공식 음원 표시")
    elif re.search(r"official\s*(?:mv|video|music\s+video)", t, re.I):
        score += 25; tags.append("제목 공식 영상 표시")
    elif re.search(r"\bm/v\b|\bmv\b", t, re.I):
        score += 20; tags.append("제목 뮤직비디오 표시")
    # 가수 일치: 주어진 가수나 제목 앞 가수가 채널/제목과 맞을 때
    hint = artist_hint(t, ch)
    cand_names = set()
    for name in (artist, hint):
        if name:
            cand_names |= _artist_alias_norms(name)
    chn = _norm_loose(ch)
    own_channel = bool(chn and chn in cand_names)
    if own_channel and not fan_channel and "공식 채널" not in tags \
            and "공식 음원 채널" not in tags and "공식 표시 채널" not in tags:
        score += 25; tags.append("가수 본인 채널")
    # 제목에 가수 이름이 적힌 것만으로는 일치로 보지 않아요. 채널이 가수와 맞아야 해요.
    if cand_names and _channel_matches_artist(chn, cand_names):
        score += 15; tags.append("가수 일치")
    if _has_thumbnail(thumbnail):
        score += 10; tags.append("사진 있음")
    if re.search(r"(?<!버스)커버(?!스커)|\bcover\b|리액션|reaction", t + " " + ch, re.I):
        score -= 40; tags.append("커버·리액션 감점")
    if re.search(r"직캠|fancam|페이스캠|facecam", t + " " + ch, re.I):
        score -= 35; tags.append("직캠 감점")
    progs = [x for x in program_tags(t, ch) if x != "축제 공연"]
    if progs or _BROADCAST_CHANNEL.search(ch):
        score -= 25; tags.append("방송 공연 감점")
    if re.search(r"\blive\b|라이브|공연|콘서트|concert|무대", t, re.I):
        score -= 20; tags.append("공연 감점")
    if _PRACTICE.search(t):
        score -= 20; tags.append("연습·안무 감점")
    if re.search(r"최초\s*공개|premiere", t, re.I):
        score -= 15; tags.append("최초공개 감점")
    if re.search(r"플리|playlist|모음|메들리|1시간|1\s*hour", t, re.I):
        score -= 25; tags.append("모음 감점")
    if re.search(r"7080|리메이크|remake", t, re.I):
        score -= 20; tags.append("리메이크 감점")
    if re.search(r"teaser|티저", t, re.I):
        score -= 15; tags.append("티저 감점")
    return max(0, min(100, int(score))), tags


def official_score(raw, channel="", data=None, artist="", thumbnail=""):
    """공식 음원 점수만(0~100) 돌려줘요."""
    return score_official(raw, channel, data, artist=artist, thumbnail=thumbnail)[0]


def _with_official_fields(result, raw, channel, data, thumbnail="", artist=""):
    """기존 반환값은 그대로 두고 공식 점수·종류·프로그램·소속사·가수 태그와 신뢰도를 더해요.

    신뢰도(trust_score)는 태그를 얼마나 믿을 수 있는지예요: 검증된 가수·소속사·
    구체 프로그램·공식 점수·사진·알려진 채널이 있으면 오르고, 품질 관문(quality_pass)은
    신뢰도 50점 이상이면서 검증된 가수·구체 프로그램·공식 점수 70점 중 하나가 있을 때만 통과해요.
    """
    art = artist
    if not art and _norm_loose(result.get("artist")) != _norm_loose(channel):
        art = result.get("artist") or ""
    score, score_tags = score_official(raw, channel, data, artist=art, thumbnail=thumbnail)
    vt = video_type(raw, channel, data, artist=art)
    progs = program_tags(raw, channel)
    a_tags = artist_tags(art)
    ag_tags = agency_tags(art, channel)
    existing, rejected = clean_tags(result.get("tags") or [])
    tags = []
    for x in [vt] + progs + ag_tags + a_tags + existing:
        if x and x not in tags:
            tags.append(x)
    tags, more_rejected = clean_tags(tags)
    rejected = rejected + [x for x in more_rejected if x not in rejected]
    trust, trust_tags = 0, []
    if a_tags and _artist_record(art)[0]:
        trust += 30; trust_tags.append("검증된 가수")
    elif a_tags:
        trust += 15; trust_tags.append("가수 이름 확인")
    if ag_tags:
        trust += 15; trust_tags.append("소속사 확인")
    if [x for x in progs if x not in _GENERIC_PROGRAMS]:
        trust += 20; trust_tags.append("구체 프로그램")
    if vt:
        trust += 10; trust_tags.append("영상 종류 확인")
    if score >= 70:
        trust += 20; trust_tags.append("공식 점수 높음")
    elif score >= 50:
        trust += 10; trust_tags.append("공식 점수 보통")
    if _has_thumbnail(thumbnail):
        trust += 10; trust_tags.append("사진 있음")
    if channel_label(channel, data):
        trust += 10; trust_tags.append("알려진 채널")
    trust = max(0, min(100, trust))
    quality_pass = bool(trust >= 50 and (a_tags or score >= 70
                                         or [x for x in progs if x not in _GENERIC_PROGRAMS]))
    result.update({"tags": tags, "official_score": score, "official_tags": score_tags,
                   "video_type": vt, "program_tags": progs, "agency_tags": ag_tags,
                   "artist_tags": a_tags, "trust_score": trust, "trust_tags": trust_tags,
                   "quality_pass": quality_pass, "rejected_tags": rejected,
                   "raw_title": str(raw or "")})
    return result

def normalize(vid, raw_title, channel, data=None, thumbnail="", artist=""):
    """곡 하나를 정리해요. title/artist/tag/tags/official에 공식 점수·종류·프로그램·원본 제목을 더해 돌려줘요."""
    data = data if data is not None else load()
    o = (data.get("songs") or {}).get(str(vid or ""))
    if isinstance(o, dict):
        # 손으로 정한 값(data/music_meta.json)이 제일 먼저예요.
        # tags는 백필 파일 목록을 그대로 써요 (손으로 정한 파일에는 tags가 없어요).
        tag = str(o.get("tag") or channel_label(channel, data))
        tags = [tag] if tag else []
        _bf = lookup_backfill(vid) if vid else None
        if isinstance(_bf, dict) and _bf.get("tags"):
            tags = [str(t) for t in _bf["tags"] if str(t).strip()]
        return _with_official_fields(
            {"title": str(o.get("title") or clean_title(raw_title, channel)),
             "artist": str(o.get("artist") or artist_hint(raw_title, channel) or channel or ""),
             "tag": tag, "tags": tags, "official": bool(o.get("official"))},
            raw_title, channel, data, thumbnail=thumbnail, artist=artist)
    bf = lookup_backfill(vid) if vid else None
    if isinstance(bf, dict):
        # 백필 파일(680곡 정리본) 값을 써요. 제목·가수가 빈칸이면 규칙으로 정리한 옛날 제목을 써요.
        btitle = str(bf.get("title") or "").strip()
        bartist = str(bf.get("artist") or "").strip()
        title = btitle or clean_title(raw_title, channel)
        artist = bartist or artist_hint(raw_title, channel) or str(channel or "")
        _pa, _pt = _pipe_artist_title(raw_title)
        if _pt:
            # 저장된 옛 값이 영상 풀제목이어도 가수_곡 꼴이 있으면 그쪽이 맞아요.
            title, artist = _pt, _pa
        tag = channel_label(channel, data)
        tags = [str(t) for t in (bf.get("tags") or []) if str(t).strip()]
        if not tags and tag:
            tags = [tag]
        return _with_official_fields(
            {"title": title, "artist": artist, "tag": tag, "tags": tags,
             "official": bool(bf.get("official")) or is_official(raw_title, channel, data)},
            raw_title, channel, data, thumbnail=thumbnail, artist=artist)
    _t = clean_title(raw_title, channel)
    _a = artist_hint(raw_title, channel) or str(channel or "")
    if _a and _t.lower().startswith(_a.lower() + " -"):
        _t = _t[len(_a) + 2:].strip()
    return _with_official_fields(
        {"title": _t, "artist": _a, "tag": channel_label(channel, data),
         "tags": ([channel_label(channel, data)] if channel_label(channel, data) else []),
         "official": is_official(raw_title, channel, data)},
        raw_title, channel, data, thumbnail=thumbnail, artist=artist)


def apply_row(row, path=None):
    """곡 dict를 받아 정리된 title/artist/tag/tags/official과 공식 점수·종류·프로그램·원본 제목을 돌려줘요."""
    if not isinstance(row, dict):
        return {}
    raw = row.get("raw_title") or row.get("title") or ""
    channel = row.get("raw_channel") or row.get("channel") or row.get("artist") or ""
    vid = str(row.get("video_id") or "").strip()
    if not vid:
        # 파일 이름이 유튜브 주소인 곡(받은 곡)은 파일 이름으로 백필 파일을 찾아요.
        name = str(row.get("name") or row.get("file_path") or "")
        stem = Path(name).stem if name else ""
        if stem and lookup_backfill(file_stem=stem):
            vid = stem
    thumbnail = ""
    for _k in ("thumbnail", "thumb", "image", "img", "cover", "artwork", "thumbnails"):
        if row.get(_k):
            thumbnail = row.get(_k)
            break
    row_artist = str(row.get("artist") or "")
    if _norm_loose(row_artist) == _norm_loose(channel):
        row_artist = ""
    out = normalize(vid, raw, channel, load(path), thumbnail=thumbnail, artist=row_artist)
    out["isolated"] = is_isolated_video(vid)
    if out["isolated"]:
        out["official"] = False
    return out


# ---- 261213-1035: 공개 함수는 기존 동작 위에 새 규칙을 얹는다 -----------------
def _clean_stage_title(raw, out):
    """방송·직캠 풀제목에서 곡 제목만 남겨요. 가수명은 artist 칸이 따로 맡아요."""
    s = str(raw or "")
    if not re.search(r"comeback stage|축하공연|music[\s_]*bank|m[\s_]*countdown|음악중심|인기가요", s, re.I):
        return out
    # [가수 - 곡] Comeback Stage 꼴은 괄호 안이 진짜 곡 정보예요.
    m = re.search(r"\[\s*([^\]]+?\s*-\s*[^\]]+?)\s*\]", s)
    if m and re.search(r"comeback stage", s, re.I):
        return m.group(1).strip()
    t = str(s if re.search(r"comeback stage|축하공연", str(out or ""), re.I) else (out or s))
    t = re.sub(r"^\s*(?:4k\d*|8k|60p|1080p|720p)\s+", "", t, flags=re.I)
    t = re.sub(r"^\s*\d{6}\s+", "", t)
    t = re.sub(r"\s*@.*$", "", t)
    t = re.sub(r"\s+l\s+(?:music\s*bank|m\s*countdown).*$|\s*/\s*.*(?:인기가요|음악중심|music\s*bank).*$|\s+\|.*$", "", t, flags=re.I)
    t = re.sub(r"(?:comeback stage|music[\s_]*bank(?:\s+global festival(?:\s+in\s+japan)?)?|m[\s_]*countdown|global festival)", " ", t, flags=re.I)
    t = re.sub(r"축하공연|인기가요|음악중심|뮤직뱅크|엠카운트다운|미니팬미팅", " ", t)
    t = re.sub(r"\b(?:fancam|hdr)\b|직캠", " ", t, flags=re.I)
    t = re.sub(r"\s+by\.?.*$", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).strip(" -|/,")
    if len(t) < 2 or t in ("축하공연", "Comeback Stage"):
        return out
    return t


_PIPE_ARTIST_ALIAS = {"triples": "트리플에스"}


def _pipe_artist_title(raw):
    """'설명 | 가수_곡 | 수트댄스' 꼴에서 (가수, 곡)을 뽑아요. 없으면 ("", "")."""
    segs = [x.strip() for x in re.split(r"\s*\|\s*", str(raw or "")) if x.strip()]
    if len(segs) < 2:
        return "", ""
    for seg in segs:
        m = re.fullmatch(r"([A-Za-z][A-Za-z0-9.'-]*(?:\s+[A-Za-z][A-Za-z0-9.'-]*)*)_([A-Za-z0-9][^_]*)", seg)
        if m:
            artist = m.group(1).strip()
            return _PIPE_ARTIST_ALIAS.get(artist.lower(), artist), m.group(2).strip()
    return "", ""


# 261219-1109 검수 오류 패턴: 영상 꼬리말 조각·뉴스성 제목 키워드
_TITLE_JUNK_SEG = re.compile(
    r"^(수트댄스|suit\s*dance|performance|퍼포먼스|무대영상|방송\s*공연|직캠|fancam|"
    r"dance\s*practice|안무\s*영상|연습\s*영상|official.*|mv|m/v|lyrics?|가사.*|audio|"
    r"teaser|live|remix|remaster|인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|"
    r"엠카운트다운|m\s*countdown|쇼미더머니.*|smtm.*)$", re.I)
_NEWS_TITLE = re.compile(
    r"예매\s*관심|관심\s*속|관심도|트렌드|뉴스|속보|화제|근황|실시간\s*검색|"
    r"검색어\s*순위|케이팝\s*트렌드|kpop\s*trend|하이라이트|한도초과|모아보기|몰아보기|됐다며|비주얼\s*쇼크", re.I)


def is_non_music(title="", artist="", channel=""):
    """뉴스성 영상(예: '리센느, 예매 관심 속 1위!')이면 True — 노래 목록에서 빼요."""
    if re.search(r"수트댄스|suit\s*dance", clean_title(title or ""), re.I):
        return True
    if _NEWS_TITLE.search(str(title or "")):
        return True
    return bool(re.search(r"케이팝\s*트렌드|kpop\s*trend|뉴스|news",
                          str(artist or channel or ""), re.I))


def clean_title(raw, channel=""):
    """제목 정리: 기존 규칙 + '가수 _ 영어(우리말)' 꼴 정리.

    새 규칙 결과가 너무 짧으면(1자) 정보를 잃으므로 기존 결과를 그대로 써요.
    """
    _pa, _pt = _pipe_artist_title(raw)
    if _pt:
        return _pt
    # '곡명 | 수트댄스 | Suit Dance | Performance' 꼴은 곡명만 남겨요
    _segs = [x.strip() for x in re.split(r"\s*\|\s*", str(raw or "")) if x.strip()]
    if len(_segs) > 1 and any(_TITLE_JUNK_SEG.match(x) for x in _segs[1:]):
        raw = _segs[0]
    raw = re.sub(r"\s*[-|/]?\s*(?:수트댄스|suit\s*dance|performance|퍼포먼스)\s*$",
                 "", str(raw or ""), flags=re.I)
    base = _clean_title_base(raw, channel)
    out = _clean_title_extra(base, channel)
    out = _clean_stage_title(raw, out if len(out) >= 2 else base)
    return out if len(out) >= 2 else base


def artist_hint(raw, channel):
    """가수 추정: 새 규칙 우선, 못 찾으면 기존 규칙(함정 낱말은 걸러요)."""
    _pa, _pt = _pipe_artist_title(raw)
    if _pa:
        return _pa
    a = _artist_hint_extra(raw, channel)
    if a:
        return a
    b = _artist_hint_base(raw, channel)
    return b if _valid_artist2(b) else ""
