"""study_audio.state — 경로·상수·공용 캐시(가변 상태)

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from pathlib import Path
import os
import re
import shutil
import threading
DASHBOARD_DIR = Path(__file__).resolve().parent

BUILTIN_DIR = DASHBOARD_DIR / "static" / "audio"

UPLOAD_DIR = DASHBOARD_DIR / "data" / "study_music"

NAS_DIR = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직/공부방_음악")

BGM_DIR = NAS_DIR / "추천_BGM"

CHART_DIR = NAS_DIR / "인기곡"

LOCAL_MUSIC_DIR = Path("/mnt/nas_10tb/music")

PLAYLIST_FILE = DASHBOARD_DIR / "data" / "study_music" / "playlist.json"

_LIST_CACHE_FILE = DASHBOARD_DIR / "data" / "study_audio_list_cache.json"

YT_DIR = DASHBOARD_DIR / "data" / "study_yt"

INDEX_FILE = DASHBOARD_DIR / "data" / "study_audio_index.json"

TRASH_DIR = UPLOAD_DIR / "_trash"

AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".oga", ".aac", ".flac", ".opus"}

MIME = {
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav",
    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".aac": "audio/aac",
    ".flac": "audio/flac", ".opus": "audio/ogg", ".webm": "audio/webm",
}

QUALITY_CACHE_DIR = DASHBOARD_DIR / "data" / "quality_cache"

QUALITY_CACHE_MAX_BYTES = 6 * 1024 ** 3

HOT_CACHE_DIR = DASHBOARD_DIR / "data" / "audio_hotcache"

HOT_CACHE_MAX_FILES = 200

HOT_CACHE_MAX_BYTES = 2 * 1024 ** 3

QUALITY_PRESETS = [
    {"key": "high", "label": "높음", "kbps": 0, "note": "원본 그대로예요. 데이터를 가장 많이 써요"},
    {"key": "normal", "label": "보통", "kbps": 96, "note": "원본의 4분의 3 정도 크기예요"},
    {"key": "low", "label": "낮음", "kbps": 64, "note": "데이터를 아껴요. 밖에서 들을 때 좋아요"},
]

QUALITY_KEYS = {p["key"]: p for p in QUALITY_PRESETS}

QUALITY_NORM_KBPS = {"high": 160, "normal": 96, "low": 64}

QUALITY_TARGET_I = -16.0   # 맞출 평균 음량 (LUFS)

QUALITY_LIMIT = 0.79       # -2 dBFS 천장 (인코딩 뒤에도 소리가 찢어지지 않게)

QUALITY_LOUD_FILE = QUALITY_CACHE_DIR / "loudness.json"

QUALITY_LOUD_LOCK = threading.Lock()

QUALITY_LOUD_CACHE = {"data": None}

QUALITY_LOCK = threading.Lock()

QUALITY_LOCKS = {}

FFMPEG_BIN = "/usr/bin/ffmpeg" if os.path.exists("/usr/bin/ffmpeg") else (shutil.which("ffmpeg") or "ffmpeg")

YTDLP = "/home/fred9303/.hermes/hermes-agent/.venv/bin/yt-dlp"

NODE = "/home/fred9303/.local/bin/node"

BUILTIN_META = {
    "rain": {"title": "빗소리 (30분)", "artist": "잔잔한 창밖 빗소리 ASMR", "icon": "🌧️", "kind": "rain"},
    "piano": {"title": "고요한 클래식 피아노 (30분)", "artist": "드뷔시 · 쇼팽 피아노", "icon": "🎹", "kind": "classic"},
    "lofi": {"title": "로파이 공부 음악 (30분)", "artist": "집중용 로파이 비트", "icon": "🎧", "kind": "lofi"},
    "fire": {"title": "모닥불 · 장작 소리 (30분)", "artist": "따뜻한 벽난로 ASMR", "icon": "🔥", "kind": "fire"},
}

_LOCK = threading.Lock()

_DUR_CACHE = {}

_PENDING = set()

_DUR_LOCK = threading.Lock()

_DUR_FILE = DASHBOARD_DIR / "data" / "study_audio_durations.json"

_JOBS = {}

_DIRECT_CACHE = {}  # videoId -> (timestamp, direct_url, duration, title)

_DIRECT_TTL = 18000  # 직접 틀기 주소는 5시간까지 써요

_SEARCH_CACHE = {}

_SEARCH_TTL = 3600  # 검색 기억장 15분 -> 60분

_LIST_CACHE = {"ts": 0.0, "data": None}

NAS_CACHE_DIR = Path("/mnt/nas_10tb/music/cache")

_SEARCH_CACHE_FILE = NAS_CACHE_DIR / "search_cache.json"

_LYR_CACHE_FILE = NAS_CACHE_DIR / "lyrics_cache.json"

_LYR_REPORT_FILE = NAS_CACHE_DIR / "lyrics_reports.jsonl"

QUEUE_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")

_LYR_REPORT_LOCK = threading.Lock()

_SEARCH_SAVE_AT = [0.0]

_LYR_SAVE_AT = [0.0]

_COVER_INDEX_FILE = DASHBOARD_DIR / "data" / "study_cover_index.json"

_COVER_LOCK = threading.Lock()

_COVER_BUSY = {"running": False}

_COVER_INDEX = {}

_COVER_PER_RUN = 6

_COVER_MISS_TTL = 7 * 24 * 3600

_COVER_LAST = {"filled": 0, "at": 0.0}

_LOCAL_TAG_FILE = DASHBOARD_DIR / "data" / "study_local_tags.json"

_LOCAL_TAG_CACHE = {}

_LOCAL_TAG_LOCK = threading.Lock()

_LOCAL_TAG_PENDING = set()

_LOCAL_TAG_LOADED = [False]

_LOCAL_SCAN_CACHE = {"at": 0.0, "key": "", "rows": []}

_LOCAL_SCAN_TTL = 120

_YTID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

_OEMBED_PENDING = set()

_YTMETA_CACHE = {"at": 0.0, "rows": {}}

_YTMETA_TTL = 600

_WARMUP = {"thread": None, "queue": [], "running": False}

_WARMUP_LOCK = threading.Lock()

_BAD_CHANNEL = re.compile(r"news|뉴스|KNN|YTN|연합뉴스|iMBC|MBC연예|KBS뉴스|SBS뉴스|JTBC뉴스|트렌드|예능|스낵|연예|이슈|가십", re.I)

_BAD_TITLE = re.compile(r"뉴스|그리팅|greeting|인터뷰|interview|속보|기자회견|예고편|티저|teaser|트렌드|리액션|reaction|분석|해설|입장발표|공식입장", re.I)

_MR_RE = re.compile(r"(?:(?<![A-Za-z0-9])MR(?![A-Za-z0-9])|반주|노래방|karaoke|instrumental|인스트루멘탈|off\s*vocal|(?<![A-Za-z0-9])inst\.?(?![A-Za-z0-9]))", re.I)

_SEARCH_OFFICIAL_LABELS = ("smtown", "hybe labels", "jyp entertainment", "jyp",
    "official yg", "yg entertainment", "starship", "stone music", "1thek",
    "illit", "aespa", "newjeans", "ador", "belift lab", "pledis",
    "source music", "brave entertainment", "brave girls", "cj e&m",
    "kakao", "genie music", "dreamus", "interpark")

_SEARCH_OFFICIAL_TITLE_RE = re.compile(r"official\s*(audio|mv|video)|\[MV\]|\(official|공식(\s*(음원|오디오|MV|M/V))?\)?\s*$", re.I)

_SEARCH_BROADCAST_RE = re.compile(
    r"열린\s*음악회|불후의명곡|복면가왕|가요무대|쇼\s*음악중심|인기가요|뮤직뱅크|"
    r"딩고뮤직|딩고\s*뮤직|킬링보이스|미스터리\s*듀엣|비긴어게인|"
    r"\bMBC\b|\bKBS\b|\bSBS\b|방송|열창|스케치북|sketchbook|페스티벌|festival", re.I)

_SEARCH_COMPILATION_RE = re.compile(
    r"모음|메들리|모음집|\.zip|BEST\s*\d|명곡\s*BEST|1시간|1hour|반복|loop|playlist|"
    r"컴필레이션|compilation", re.I)

_SEARCH_LYRICS_COVER_RE = re.compile(r"lyrics|가사|커버|cover", re.I)

_FAN_SUB_TITLE_RE = re.compile(r"자막|번역|일본어|한글|가사|lyrics|eng\s*sub|jp\s*sub|han\s*rom|color\s*coded|1시간|반복|모음|커버|cover", re.I)

_LYR_CACHE = {}

_LYR_CACHE_MAX = 300

_LYR_ARTIST_ALIAS = (
    {"방탄소년단", "bts"},
    {"블랙핑크", "blackpink"},
    {"아이브", "ive"},
    {"르세라핌", "lesserafim"},
    {"세븐틴", "seventeen"},
    {"트와이스", "twice"},
    {"뉴진스", "newjeans"},
    {"에스파", "aespa"},
    {"엔시티", "nct"},
    {"스트레이키즈", "straykids"},
    {"투모로우바이투게더", "txt"},
    {"엔하이픈", "enhypen"},
    {"빅뱅", "bigbang"},
    {"샤이니", "shinee"},
    {"소녀시대", "girlsgeneration", "snsd"},
    {"엑소", "exo"},
    {"레드벨벳", "redvelvet"},
    {"마마무", "mamamoo"},
    # 261214-k5: 한글 이름과 영어 이름을 따로 적는 솔로 가수들.
    # 이게 없으면 '아이유'로 받은 가사와 'IU'로 받은 가사가 다른 칸에 쌓여요.
    {"아이유", "iu"},
    {"태연", "taeyeon"},
    {"제니", "jennie"},
    {"선미", "sunmi"},
    {"청하", "chungha"},
    {"화사", "hwasa"},
    # 261217-SG06: 영상 가사 조회에서 자주 걸린 한글-영문 짝
    {"있지", "itzy"},
    {"아이들", "idle", "(여자)아이들"},
    {"베이비몬스터", "babymonster"},
    {"라이즈", "riize"},
    {"투어스", "tws"},
    {"제로베이스원", "zerobaseone"},
    {"싸이", "psy"},
    {"에이티즈", "ateez"},
    {"엔믹스", "nmixx"},
    {"스테이씨", "stayc"},
)

_ARTIST_CACHE_DIR = NAS_CACHE_DIR / "artist"

_ARTIST_TTL = 7 * 24 * 3600

_ARTIST_TOP_NOAUDIO_RE = re.compile(
    r"performance|dance\s*practice|"
    r"vlog|브이로그|reaction|리액션|fancam|직캠|shorts|쇼츠|"
    r"playlist|모음|메들리|compilation|컴필레이션|"
    r"\(live\)|\blive\s+(?:ver\.?|version|clip|in\s|at\s)|콘서트|concert|무대|쇼케이스|tour|"
    r"behind|비하인드|making|메이킹|interview|인터뷰|teaser|티저|"
    r"cover|커버|lyrics|가사|karaoke|노래방|반주|instrumental|"
    r"방송|\d*mama\b|\d*mma\b|가요대전|가요대축제|음악회|"
    r"인기가요|뮤직뱅크|쇼\s*음악중심|음악중심|가요무대|열린\s*음악회|불후의명곡|복면가왕|스케치북|딩고|킬링보이스|"
    r"\bfilm\b|시즌\s*\d|\bep\s*\d|회차|가이드|guide|setlist|타임라인|"
    r"트로트|trot|리메이크|remake|패러디|parody",
    re.I)

_WIKI_MUSIC_WORDS = ("가수", "그룹", "음악", "밴드", "싱어송라이터", "래퍼",
                      "보컬", "아이돌", "뮤지션", "작곡가", "프로듀서")

_WIKI_UA = {"User-Agent": "MuseWave/1.0 (music-app artist bio)"}
