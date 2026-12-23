"""study_audio.lyrics — 가사(찾기·싱크·번역)

261213-18 모듈화: 원래 study_audio_api.py 한 파일이던 것을 기능별로 나눴습니다.
함수 본문은 원문 그대로이고, 패키지 __init__ 이 한 이름공간에 이어 붙여 실행합니다.
"""
from pathlib import Path
import html as _html_mod
import json
import music_meta as _music_meta_lib  # AP083: 노래 정보(제목·가수·태그·공식) 정리
import os
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.request
def _lyr_cache_key(artist, title):
    """가사 저장소 열쇠 — 같은 곡을 조금 다르게 적어도 같은 열쇠가 나오게 다듬어요.

    ('아이유' / '아이유(IU)', '톡톡톡' / '톡!톡!톡!', '롤린' / "롤린 (Rollin')")
    괄호 안 말·문장부호·띄어쓰기를 빼고 견줘요. 이렇게 안 하면 같은 곡이 다른 칸에
    쌓여서, 한 번 받아 둔 가사를 다시 받아 오거나 두 줄로 늘어나요.
    """
    def _n(s):
        s = unicodedata.normalize("NFKC", str(s or "")).lower()
        # 판(버전)을 가르는 말은 지우지 않고 남겨요 — 악기곡·리믹스는 다른 곡이에요.
        _ver = ""
        for _w in ("instrumental", "inst", "mr", "remix", "acoustic", "live"):
            if re.search(r"\([^()]*\b" + _w + r"\b[^()]*\)|\b" + _w + r"\b", s):
                _ver = _w
                break
        s = re.sub(r"\([^()]*\)|\[[^\]]*\]", " ", s)
        s = re.sub(r"\s*(?:m\s*/\s*v|mv|official\s+(?:mv|audio|video))\s*$", " ", s)
        s = re.sub(r"[^0-9a-z\uac00-\ud7a3]+", "", s)
        return s + ("|" + _ver if _ver else "")

    def _a(s):
        # 같은 가수를 한글·영어로 다르게 적어도 한 칸을 같이 써요 (방탄소년단=bts).
        # 별칭 묶음마다 늘 같은 이름(정렬 첫 값)을 골라 두어 실행할 때마다 안 흔들려요.
        v = _n(s)
        for _grp in _LYR_ARTIST_ALIAS:
            _norm = {_n(x) for x in _grp}
            if v in _norm:
                return sorted(_norm)[0]
        return v

    return (_a(artist), _n(title))


def _lyr_track_id(artist, title):
    """조회·저장이 함께 쓰는 공통 곡 열쇠 한 줄. 예: iu|라일락"""
    a, t = _lyr_cache_key(artist, title)
    return "%s|%s" % (a, t)


def _lyr_cache_put(key, val):
    """가사 저장소에 한 칸 적어요. '못 찾음'으로 이미 있는 가사를 덮어쓰지는 않아요.

    (같은 곡인데 길이가 달라 다시 물었다가 실패하는 경우, 애써 받아 둔 가사가
    '없음' 한 줄로 지워지면 그 곡은 하루 동안 가사가 안 나와요.)
    """
    old = _LYR_CACHE.get(key)
    if isinstance(val, dict) and isinstance(old, dict) and old.get("lyrics") and not old.get("miss"):
        # 새로 받은 쪽이 더 초라하면(가사 없음·시간표 없음) 이미 있던 좋은 줄을 지키고,
        # 더 좋으면(시간표가 늘었으면) 새 줄로 바꿔요.
        if val.get("miss"):
            return
        if not val.get("lyrics"):
            return
        if len(val.get("synced") or []) < len(old.get("synced") or []) and val.get("lyrics") == old.get("lyrics"):
            return
    _LYR_CACHE[key] = val


def _lyr_cache_rank(v):
    """같은 열쇠가 여러 줄일 때 어느 줄을 남길지 — 실제 가사가 있는 줄을 먼저 남겨요."""
    if not isinstance(v, dict):
        return (-1, -1)
    if v.get("miss"):
        return (0, 0)
    return (2 if v.get("lyrics") else 1, len(v.get("synced") or []))


def _nas_cache_load_lyr():
    try:
        raw = json.loads(_LYR_CACHE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return
        now = time.time()
        for row in raw:
            if not isinstance(row, dict):
                continue
            v = row.get("data")
            if not isinstance(v, dict):
                continue
            if v.get("miss") and now - float(v.get("ts", 0)) >= 86400:
                continue
            _a2 = row.get("artist")
            _t2 = row.get("title")
            if not str(_t2 or "").strip() and "|" in str(row.get("track_id") or ""):
                _a2, _t2 = str(row["track_id"]).split("|", 1)
            if not str(_t2 or "").strip():
                _k2 = row.get("key")
                if isinstance(_k2, list) and len(_k2) == 2:
                    _a2, _t2 = _k2[0], _k2[1]
            k = _lyr_cache_key(_a2, _t2)
            if not k[1]:
                continue
            old = _LYR_CACHE.get(k)
            if old is None or _lyr_cache_rank(v) >= _lyr_cache_rank(old):
                _LYR_CACHE[k] = v
            if len(_LYR_CACHE) >= _LYR_CACHE_MAX:
                break
    except (OSError, ValueError, TypeError):
        pass


def _nas_cache_save_lyr():
    try:
        now = time.time()
        if now - _LYR_SAVE_AT[0] < 30:
            return
        _LYR_SAVE_AT[0] = now
        NAS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        out = [{"track_id": "%s|%s" % (a, t), "key": [a, t],
                "artist": v.get("_artist", a),
                "title": v.get("_title", t),
                "data": {kk: vv for kk, vv in v.items() if kk not in ("_artist", "_title")}}
               for (a, t), v in _LYR_CACHE.items()]
        tmp = _LYR_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _LYR_CACHE_FILE)
    except (OSError, ValueError, TypeError):
        pass


def _clean_lyr_text(s):
    s = str(s or "")
    s = re.sub(r"[\[\(](?:official|mv|m\/v|lyrics?|\uac00\uc0ac|audio|teaser|live|remix|remaster)[^\]\)]*[\]\)]", " ", s, flags=re.I)
    s = re.sub(r"\s*[|\/]\s*(?:official|mv|m\/v|lyrics?|\uac00\uc0ac|audio|teaser|live)\b.*$", "", s, flags=re.I)
    s = re.sub(r"\[[^\]]*(?:official|mv|m/v|lyrics?|가사|audio|teaser|live|remix|remaster)[^\]]*\]", " ", s, flags=re.I)
    s = re.sub(r"\([^()]*\b(?:official|mv|m/v|lyrics?|가사|audio|teaser|live|remix|remaster)\b[^()]*\)", " ", s, flags=re.I)
    # 따옴표 안이 진짜 제목이에요 ("NewJeans (뉴진스) 'Hype Boy' Official MV" → Hype Boy)
    m = re.search(r"'([^']{2,})'", s)
    if m:
        s = m.group(1).strip()
    # "(Performance ver.1)" 같은 덧붙임, 맨몸 Official MV 빼기
    s = re.sub(r"\s*\([^()]*\b(?:ver\.?|version|performance|live|remix|remaster|official)\b[^()]*\)", " ", s, flags=re.I)
    s = re.sub(r"\s*\bOfficial\s+(MV|Audio|Video)\b", " ", s, flags=re.I)
    # 261213-lyr: 방송 이름·날짜 꼬리말을 떼요
    # ('@인기가요 inkigayo 20230716', '뮤직뱅크 2023-01-15', '... 20230716')
    # 프런트(cleanTitle)는 떼는데 서버가 안 떼서 LRCLIB 에 엉뚱한 이름으로 물어 못 찾던 문제.
    s = re.sub(r"\s*@\S.*$", " ", s)
    s = re.sub(r"\s*\d{4}[-./]\d{1,2}[-./]\d{1,2}\s*$", " ", s)
    s = re.sub(r"\s*\d{8}\s*$", " ", s)
    s = re.sub(r"\s*\([^()]*(?:인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|엠카운트다운|m\s*countdown|가요대제전|가요대전)[^()]*\)\s*$",
               " ", s, flags=re.I)
    s = re.sub(r"\s*\(?(?:인기가요|inkigayo|뮤직뱅크|music\s*bank|음악중심|엠카운트다운|m\s*countdown|가요대제전|가요대전)\)?\s*$",
               " ", s, flags=re.I)
    s = re.sub(r"[\s|/\\-]+$", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def _lyr_fetch(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": "MuseWave/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))



# ---- 261217-GB06: 가사 공급자 우선순위 체인 (Mornye 구조 흡수 · LGPL 코드 복사 없음) ----
# 순서 = 앞의 공급자가 실패하거나 쓸 수 없는 답(로마자 등)을 주면 다음 공급자로 넘어간다.
# 마지막까지 가사를 못 찾으면 "없음"으로 기록하고 1일 뒤 다시 물어본다.
_LYR_PROVIDER_ORDER = ["lrclib-exact", "lrclib-search", "lyrics.ovh", "youtube-subs"]
_LYR_PROVIDER_LABELS = {
    "lrclib-exact": "LRCLIB 정확조회 (가수+제목)",
    "lrclib-search": "LRCLIB 넓게찾기 (이름 변형 3x3 + 곡 길이 맞춤)",
    "lyrics.ovh": "lyrics.ovh (글자만)",
    "youtube-subs": "유튜브 한국어 자동 자막",
}
_LYR_PROVIDER_OVERRIDE_FILE = os.environ.get("LYR_PROVIDER_ORDER_FILE") or "/mnt/nas_10tb/music/lyrics_provider_order.json"


def _lyr_provider_order():
    """지금 쓸 공급자 순서. 기본은 표 그대로, override 파일이 있으면 그 순서를 따른다."""
    try:
        with open(_LYR_PROVIDER_OVERRIDE_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        lst = d.get("order") if isinstance(d, dict) else d
        if isinstance(lst, list):
            ok = [str(x) for x in lst if str(x) in _LYR_PROVIDER_LABELS]
            if ok:
                return ok
    except Exception:
        pass
    return list(_LYR_PROVIDER_ORDER)


def _lyr_prov_on(name):
    """이번 요청에서 이 공급자를 켤지. 순서표에 있으면 켠다(override 로 끌 수 있다)."""
    try:
        return name in _lyr_provider_order()
    except Exception:
        return True


def _parse_lrc(s):
    """[분:초.소수] 줄이 있는 가사를 (초, 글자) 목록으로 바꿔요."""
    out = []
    for line in (s or "").splitlines():
        m = re.match(r"\s*\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)$", line)
        if not m:
            continue
        try:
            t = int(m.group(1)) * 60 + float(m.group(2))
        except ValueError:
            continue
        _txt = (m.group(3) or "").strip()
        if not _txt:
            continue
        if _txt.startswith("[") and _txt.endswith("]"):
            continue
        if re.match(r"^(verse|chorus|bridge|intro|outro|pre-chorus|hook|interlude)\b", _txt, re.I):
            continue
        out.append([round(t, 2), _txt])
    return sorted(out)


def _clean_lyr_lines(s):
    # 글자만 있는 가사에서 머리말·[Verse 1]·빈 줄을 빼요
    out = []
    for line in (s or "").splitlines():
        t = line.strip()
        if not t:
            continue
        if t.startswith("[") and t.endswith("]"):
            continue
        if re.match(r"^(verse|chorus|bridge|intro|outro|pre-chorus|hook|interlude)\b", t, re.I):
            continue
        out.append(t)
    return "\n".join(out)


def _lyr_hangul_count(s):
    # 한글 음절 수 세기
    return sum(1 for ch in (s or "") if "가" <= ch <= "힣")


def _lyr_latin_count(s):
    # 영어 글자 수 세기
    return sum(1 for ch in (s or "") if ("A" <= ch <= "Z") or ("a" <= ch <= "z"))


def _lyr_is_romanized(s):
    # 로마자 가사인지: 영어 글자는 많은데 한글이 거의 없으면 로마자로 봐요
    return _lyr_latin_count(s) >= 30 and _lyr_hangul_count(s) < 10


def _lyr_has_hangul(s):
    # 한글이 충분히 있는지 (한글 가사인지)
    return _lyr_hangul_count(s) >= 30


def _lyr_core_title(title):
    # 제목에서 괄호 안 말을 빼요 (노래가 한글 노래인지 볼 때 써요)
    t = re.sub(r"\s*\([^()]*\)", "", title or "").strip()
    t = re.sub(r"\s*\[[^\]]*\]", "", t).strip()
    return t


def _lyr_variants(artist, title):
    """가사 곳에 물어볼 이름 여러 가지. 괄호 안 말(영어 이름·부제)을 빼거나, 영어 이름을 따로 써 봐요.
    '가수 - 제목'처럼 제목 앞에 가수 이름이 붙었으면, 제목만 따로 쓰고 가수 이름도 따로 써 봐요."""
    arts = []
    for a in (artist or "").split("|"):
        a = a.strip()
        if a and a not in arts:
            arts.append(a)
    # 영어·한글 다른 이름도 같이 써 봐요 (샤이니=SHINee, 방탄소년단=BTS)
    for a in list(arts):
        for grp in _LYR_ARTIST_ALIAS:
            if a.lower() in grp:
                for cand in grp:
                    if cand and cand not in arts:
                        arts.append(cand)
    t0 = (title or "").strip()
    # 제목이 '가수 - 제목' 꼴이면, 앞부분(가수)에서도 이름을 뽑아요
    if " - " in t0:
        head = t0.split(" - ", 1)[0].strip()
        m0 = re.search(r"\(([^()]*)\)", head)
        before0 = re.sub(r"\s*\([^()]*\)", "", head).strip()
        inside0 = m0.group(1).strip() if m0 else ""
        for cand in (before0, inside0):
            if cand and cand not in arts:
                arts.append(cand)
    base_art = arts[0] if arts else ""
    m = re.search(r"\(([^()]*)\)", base_art)
    if m:
        before = re.sub(r"\s*\([^()]*\)", "", base_art).strip()
        inside = m.group(1).strip()
        for cand in (before, inside):
            if cand and cand not in arts:
                arts.append(cand)
    titles = []
    if t0:
        titles.append(t0)
    core = re.sub(r"\s*\([^()]*\)", "", t0).strip()
    if core and core not in titles:
        titles.append(core)
    core2 = re.sub(r"\s*\[[^\]]*\]", "", core).strip()
    if core2 and core2 not in titles:
        titles.append(core2)
    # '가수 - 제목'에서 제목만 따로 써 봐요 (LRCLIB는 제목만으로 찾아요)
    if " - " in t0:
        tail = t0.split(" - ", 1)[1].strip()
        tail = re.sub(r"\s*\([^()]*\)", "", tail).strip()
        tail = re.sub(r"\s*\[[^\]]*\]", "", tail).strip()
        if tail and tail not in titles:
            titles.append(tail)
    return arts, titles


def _lyr_title_match(want, got):
    """제목이 같은 곡인지 봐요. 괄호·부호를 빼고, 똑같은 제목이면 같은 곡으로 쳐요.
    'BLUE'와 'Blue Blue'처럼 제목이 다른 곡은 같은 곡으로 치지 않아요
    (한쪽이 다른 쪽에 들어만 가도 다른 곡이에요).
    다만 리마스터·어쿠스틱 같은 버전 말만 더 붙은 제목은 같은 곡으로 쳐요."""
    _VER_WORDS = {"remaster", "remastered", "remix", "acoustic", "live", "ver", "version",
                  "instrumental", "inst", "mr", "edit", "radio", "album", "single", "deluxe",
                  "explicit", "clean", "demo", "reprise", "part", "pt"}
    def norm(x):
        x = (x or "").lower()
        x = re.sub(r"\s*\([^()]*\)", "", x)
        x = re.sub(r"\s*\[[^\]]*\]", "", x)
        x = re.sub(r"[^0-9a-z가-힣]+", " ", x)
        return re.sub(r"\s+", " ", x).strip()
    w, g = norm(want), norm(got)
    if not w or not g:
        return False
    if w == g:
        return True
    # 한쪽이 다른 쪽에 버전 말만 더 붙은 제목이면 같은 곡으로 쳐요
    for short, long_ in ((w, g), (g, w)):
        if long_.startswith(short + " "):
            rest = long_[len(short) + 1:].split()
            if rest and all(tok in _VER_WORDS or tok.isdigit() for tok in rest):
                return True
    return False


def _lyr_artist_match(want, got):
    """가수가 같은지 봐요. 영어·한글 이름이 달라도 같은 가수면 같은 가수로 쳐요.
    (방탄소년단=BTS처럼 다른 이름으로 부르는 가수도 있어요.)
    제목만 같고 가수가 다르면 다른 곡이에요 (다이너마이트: 방탄소년단 말고 샤이니 곡이 있어요)."""
    _ALIAS = (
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
    )

    def tokens(x):
        x = (x or "").lower()
        x = re.sub(r"\s*\([^()]*\)", "", x)
        x = re.sub(r"[^0-9a-z가-힣]+", " ", x)
        return [t for t in re.sub(r"\s+", " ", x).split(" ") if t]

    def same(a, b):
        if a == b or a in b or b in a:
            return True
        for grp in _ALIAS:
            if a in grp and b in grp:
                return True
        return False

    wt, gt = tokens(want), tokens(got)
    if not wt or not gt:
        return False
    return any(same(a, b) for a in wt for b in gt)


def _lyr_search_lrclib(artist, title, duration=None):
    """LRCLIB 넓게 찾기(/api/search). 딱 맞는 이름이 없어도 비슷한 이름을 찾아줘요.
    한글 가사가 있는 것을 먼저 골라요 (로마자 가사보다 한글 가사가 먼저).
    duration(틀고 있는 곡 길이, 초)이 있으면 그 길이와 가장 가까운 가사를 먼저 골라요
    (롤린처럼 원본·새 버전·댄스 버전이 따로 있을 때, 버전 맞는 가사가 와요)."""
    try:
        # 길이가 있으면, 괄호 뺀 제목으로도 찾아봐요 (새 버전·댄스 버전이 따로 있을 때)
        # "롤린 (Rollin')"으로 찾으면 198초짜리만 나오고, "롤린"으로 찾아야 새 버전 202초가 나와요.
        queries = [(artist, title)]
        if duration and artist:
            core = re.sub(r"\s*\([^()]*\)", "", title or "").strip()
            core = re.sub(r"\s*\[[^\]]*\]", "", core).strip()
            if core and core != (title or "").strip():
                queries.append((artist, core))
        cands = []
        for (qa, qt) in queries:
            u = ("https://lrclib.net/api/search?artist_name=" + urllib.parse.quote(qa)
                 + "&track_name=" + urllib.parse.quote(qt))
            d = _lyr_fetch(u, timeout=8)
            if not isinstance(d, list):
                continue
            for x in d:
                plain = (x.get("plainLyrics") or "").strip()
                if not plain:
                    continue
                if not _lyr_title_match(qt, x.get("trackName") or ""):
                    continue
                if qa and not _lyr_artist_match(qa, x.get("artistName") or ""):
                    continue
                synced = (x.get("syncedLyrics") or "").strip()
                try:
                    dur = float(x.get("duration") or 0) or 0
                except Exception:
                    dur = 0
                cands.append((plain, synced, dur))
        if cands:
            # 한글 가사 먼저, 시간 정보 있는 것 먼저, 틀고 있는 곡 길이와 가까운 것 먼저
            def _cands_key(c):
                hang = 1 if _lyr_has_hangul(c[0]) else 0
                sync = 1 if c[1] else 0
                dscore = 0
                if duration and c[2]:
                    dscore = -abs(c[2] - duration)
                return (hang, sync, dscore)
            cands.sort(key=_cands_key, reverse=True)
            plain, synced = cands[0][0], cands[0][1]
            return plain, synced, "lrclib-search"
        return "", "", ""
    except Exception:
        return "", "", ""


def _parse_vtt(text):
    # VTT 자막을 [초, 글자] 목록으로 바꿔요 ([음악]·빈 줄 빼고)
    out = []
    cur_t = None
    buf = []

    def flush():
        nonlocal cur_t, buf
        if cur_t is None or not buf:
            return
        t = " ".join(buf).strip()
        t = re.sub(r"<[^>]+>", " ", t)
        t = re.sub(r"\[\s*(음악|노래|music|song|박수|웃음|applause|laughter)\s*\]", " ", t, flags=re.I)
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            out.append([cur_t, t])
        cur_t = None
        buf = []

    for line in (text or "").splitlines():
        line = line.strip()
        m = re.match(r"(\d+):(\d+):(\d+(?:\.\d+)?)\s*-->", line)
        if m:
            flush()
            cur_t = round(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), 2)
            continue
        if not line or line == "WEBVTT" or line.startswith("NOTE") or line.startswith("Kind:") or line.startswith("Language:"):
            continue
        if re.match(r"^\d+$", line):
            continue
        buf.append(line)
    flush()
    return out


def _lyr_clean_cue(s):
    """자막 가사 한 줄에서 화면에 보이면 안 되는 표시를 지워요.

    유튜브 자동 자막은 화자가 바뀐 자리에 ">>" 를 넣고, 그 글자가 &gt; 로 바뀌어
    오기도 해요. 음표(♪)와 [음악] 같은 머리말도 같이 지워요.
    """
    t = str(s or "")
    try:
        t = _html_mod.unescape(t)
    except Exception:
        pass
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace(">>", " ").replace("\u226b", " ")
    t = re.sub(r"[\u266a\u266b\u266c\u2669]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _lyr_deroll(lines, max_len=32):
    """유튜브 자동 자막을 읽기 좋은 가사 줄로 펴요.

    자동 자막은 앞 줄을 다시 보여 주고 뒤에 말을 붙이는 식이라, 그대로 쓰면
    "새끼 / 새끼 / 새끼 손가락 건 약속은 / 손가락 건 약속은 안 했지만"처럼
    같은 말이 두세 번 되풀이되고 토막이 나요. 겹친 줄을 이어 붙이고,
    한 줄이 너무 길어지면 말이 끊기는 자리에서 다음 줄로 넘겨요.
    """
    out = []
    state = {"t": None, "txt": ""}

    def push(t, txt):
        # 긴 줄은 말이 끊기는 자리(띄어쓰기)에서 나눠요
        txt = (txt or "").strip()
        while len(txt) > max_len:
            cut = txt.rfind(" ", 0, max_len + 2)
            if cut <= max_len * 0.4:
                cut = txt.find(" ", max_len)
            if cut <= 0:
                break
            head = txt[:cut].strip()
            if head:
                out.append([t, head])
            txt = txt[cut:].strip()
        if txt:
            out.append([t, txt])

    def flush():
        if state["txt"]:
            push(state["t"], state["txt"])
        state["t"] = None
        state["txt"] = ""

    prev_t = None
    for it in (lines or []):
        try:
            t = float(it[0])
        except Exception:
            continue
        tx = _lyr_clean_cue(it[1] if len(it) > 1 else "")
        if not tx:
            continue
        gap = (t - prev_t) if prev_t is not None else 0.0
        prev_t = t
        cur = state["txt"]
        if not cur:
            state["t"], state["txt"] = t, tx
            continue
        delta = None
        if tx == cur:
            continue                       # 같은 줄을 또 보여 줬어요
        if tx.startswith(cur):
            delta = tx[len(cur):]          # 같은 줄이 길어진 것
        elif cur.endswith(tx):
            continue                       # 앞 줄의 꼬리를 다시 보여 준 것
        else:
            for k in range(min(len(cur), len(tx)), 1, -1):
                if cur[-k:] == tx[:k]:     # 앞 줄 끝과 새 줄 앞이 겹치면 겹친 만큼만 남겨요
                    delta = tx[k:]
                    break
        if delta is None or (gap > 6.0 and not tx.startswith(cur)):
            flush()
            state["t"], state["txt"] = t, tx
            continue
        state["txt"] = cur + delta
        # 한 줄이 너무 길어지면 말이 끊기는 자리에서 다음 줄로 넘겨요
        while len(state["txt"]) > max_len:
            cut = state["txt"].rfind(" ", 0, max_len + 2)
            if cut <= max_len * 0.4:
                cut = state["txt"].find(" ", max_len)
            if cut <= 0:
                break
            head = state["txt"][:cut].strip()
            if head:
                out.append([state["t"], head])
            state["txt"] = state["txt"][cut:].strip()
            state["t"] = t
    flush()
    return out


def _lyr_subs(artist, title):
    # 두 곳에 가사가 없을 때만: 틀고 있는 영상의 한국어 자동 자막을 가사로 써요
    try:
        q = ((artist or "") + " " + (title or "")).strip()
        if not q:
            return "", [], ""
        res = _warmup_search_results(q)
        best = _pick_best_warmup(res)
        if not best or not best.get("id"):
            return "", [], ""
        vid = str(best["id"])
        tmp = "/tmp/mw_subs_%s" % re.sub(r"[^A-Za-z0-9_-]", "", vid)
        os.makedirs(tmp, exist_ok=True)
        try:
            cmd = [YTDLP] + _yt_base() + ["--write-auto-sub", "--write-sub",
                  "--sub-lang", "ko", "--sub-format", "vtt",
                  "--skip-download", "-o", tmp + "/%(id)s",
                  "https://www.youtube.com/watch?v=" + vid]
            subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            vtt = None
            for f in sorted(Path(tmp).glob("*.ko.vtt")):
                vtt = f
                break
            if vtt is None:
                return "", [], ""
            raw_lines = _parse_vtt(vtt.read_text(encoding="utf-8", errors="replace"))
            if len(raw_lines) < 5:
                return "", [], ""
            # 261212-307: 겹쳐 나온 자막 줄을 한 줄로 펴요
            lines = _lyr_deroll(raw_lines)
            if not lines:
                return "", [], ""
            plain = "\n".join(x[1] for x in lines)
            lrc = "\n".join("[%02d:%05.2f]%s" % (int(x[0]) // 60, x[0] % 60, x[1]) for x in lines)
            return plain, lrc, "youtube-subs"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    except Exception:
        return "", [], ""


def _lyr_first_real(syn):
    # 시간 있는 가사에서 진짜 첫 줄 시간 (빈 줄·음표만 있는 줄 빼고)
    try:
        for it in (syn or []):
            t = it[0]
            tx = str(it[1] if len(it) > 1 else "").strip()
            tx2 = (tx.replace("♩", "").replace("♪", "").replace("♫", "")
                     .replace("♬", "").replace("·", "").replace("…", "").strip())
            if isinstance(t, (int, float)) and t == t and tx2:
                return float(t)
    except Exception:
        pass
    return None


def _lyr_first_sung(syn):
    """자막에서 실제로 노래(목소리)가 시작하는 첫 줄 시간을 찾아요.

    유튜브 자동 자막은 앞부분에 "p", "으 으"처럼 잘못 인식된 조각이나
    박수·음악 표시가 붙어요. 그런 줄은 빼고, 글자가 4자 이상인 첫 줄을 써요.
    전주가 긴 곡의 싱크를 잴 때 악기 소리(첫 소리)가 아니라 목소리 시작을
    기준으로 삼기 위해서예요. (261212-190)
    """
    try:
        for it in (syn or []):
            t = it[0]
            tx = str(it[1] if len(it) > 1 else "").strip()
            if not isinstance(t, (int, float)) or t != t:
                continue
            hangul = sum(1 for ch in tx if "가" <= ch <= "힣")
            core = re.sub(r"[^0-9A-Za-z가-힣]", "", tx)
            if len(core) >= 4 and (hangul >= 2 or hangul == 0):
                return float(t)
    except Exception:
        pass
    return None


def _lyr_maybe_shift(artist, title, syn, duration, source):
    # 가사 버전이 음원보다 짧아서(앞에 간주가 길어서) 싱크가 어긋나면,
    # 유튜브 자막 첫 줄 시간으로 얼마나 밀렸는지 재서 가사 시간을 밀어요.
    # 밀었으면 (민 목록, 밀린 초)를, 못 밀면 None을 돌려줘요.
    # (자막 가사는 이미 영상 시간에 맞아서 안 밀어요. 로마자·글자만 가사도 안 밀어요.)
    try:
        if not syn or not duration:
            return None
        if not (source or "").startswith("lrclib"):
            return None
        times = []
        for it in syn:
            try:
                t = float(it[0])
                if t == t and t >= 0:
                    times.append(t)
            except Exception:
                continue
        if not times:
            return None
        first_lyr = _lyr_first_real(syn)
        if first_lyr is None:
            return None
        last_lyr = max(times)
        if duration - last_lyr <= 10:
            return None
        _plain, lrc, _src = _lyr_subs(artist, title)
        if not lrc:
            return None
        sub = _parse_lrc(lrc)
        first_sub = _lyr_first_sung(sub)
        if first_sub is None:
            first_sub = _lyr_first_real(sub)
        if first_sub is None:
            return None
        off = round(first_sub - first_lyr, 2)
        if off < 5 or off > 60:
            return None
        if last_lyr + off > duration + 5:
            return None
        out = [[round(float(t) + off, 2), tx] for t, tx in syn]
        return (out, off)
    except Exception:
        return None


def _lyr_measure_offset(artist, title, duration):
    """자막 첫 줄과 가사 첫 줄을 비교해서 밀린 초를 재요.

    (밀린 초, 상태)를 돌려줘요. 상태: "ok"(밀림 있음) / "zero"(이미 맞음) / "no"(못 잼).
    """
    try:
        if not artist or not title or not duration:
            return (None, "no")
        _plain, _syn_txt, _src = _lyr_search_lrclib(artist, title, duration)
        if not _syn_txt or not (_src or "").startswith("lrclib"):
            return (None, "no")
        _syn = _parse_lrc(_syn_txt)
        if not _syn:
            return (None, "no")
        _times = []
        for _it in _syn:
            try:
                _t = float(_it[0])
                if _t == _t and _t >= 0:
                    _times.append(_t)
            except Exception:
                continue
        if not _times:
            return (None, "no")
        _first_lyr = _lyr_first_real(_syn)
        if _first_lyr is None:
            return (None, "no")
        _last_lyr = max(_times)
        if duration - _last_lyr <= 10:
            return (0, "zero")
        _plain2, _lrc, _src2 = _lyr_subs(artist, title)
        if not _lrc:
            return (None, "no")
        _sub = _parse_lrc(_lrc)
        _first_sub = _lyr_first_sung(_sub)
        if _first_sub is None:
            _first_sub = _lyr_first_real(_sub)
        if _first_sub is None:
            return (None, "no")
        _off = round(_first_sub - _first_lyr, 2)
        if 5 <= _off <= 60 and _last_lyr + _off <= duration + 5:
            return (_off, "ok")
        return (None, "no")
    except Exception:
        return (None, "no")


def _lyr_measure_offset_bg(artist, title, duration):
    """받은 곡의 가사 밀림을 뒤에서 재서 노래 정보에 저장해요. (받을 때 한 번만.)"""
    try:
        if not artist or not title or not duration:
            return
        try:
            _bf = _music_meta_lib.lookup_by_title(title, artist, duration)
            if _bf:
                _a = str(_bf.get("artist") or "")
                _t = str(_bf.get("title") or "")
                if _a:
                    artist = _a
                if _t:
                    title = _t
        except Exception:
            pass
        _off, _st = _lyr_measure_offset(artist, title, duration)
        if _st in ("ok", "zero"):
            try:
                _music_meta_lib.set_lyrics_offset(artist, title, _off, duration)
            except Exception:
                pass
        else:
            try:
                _music_meta_lib.mark_lyrics_offset_unmeasurable(artist, title, duration)
            except Exception:
                pass
    except Exception:
        pass


def _lyrics(h, artist, title, duration=None):
    try:
        duration = float(duration or 0) or None
    except Exception:
        duration = None
    artist = _clean_lyr_text(artist)[:80]
    title = _clean_lyr_text(title)[:120]
    if not title:
        return _send_json(h, {"ok": False, "error": "bad_request"}, 400)
    # 백필 파일에 있는 깨끗한 가수·제목으로 가사를 가져와요 (롤린처럼 버전이 여러 개면
    # 틀고 있는 곡 길이와 맞는 쪽을 골라요). 못 찾으면 받은 이름 그대로 써요.
    try:
        _bf = _music_meta_lib.lookup_by_title(title, artist, duration)
        if _bf:
            _bf_art = str(_bf.get("artist") or "")
            # 메타데이터에서 찾은 가수가 요청한 가수와 안 맞으면 덮어쓰지 않아요
            # (샤이니 Dynamite를 물었는데 방탄소년단 곡으로 바뀌는 걸 막아요)
            if not artist or _lyr_artist_match(artist, _bf_art):
                title = _clean_lyr_text(str(_bf.get("title") or title))[:120] or title
                artist = _clean_lyr_text(_bf_art)[:80] or artist
    except Exception:
        pass
    key = _lyr_cache_key(artist, title)
    d = _LYR_CACHE.get(key)
    if d is not None:
        if d.get("miss"):
            # "없어요" 기록은 1일만 믿고, 지나면 다시 물어봐요
            if time.time() - d.get("ts", 0) < 86400:
                return _send_json(h, {"ok": False, "error": d.get("err", "not_found"), "providers": d.get("providers") or []})
            _LYR_CACHE.pop(key, None)
            d = None
        if d is not None:
            syn0 = d.get("synced") or []
            if d.get("source") == "youtube-subs" and not d.get("deroll"):
                # 261212-307: 예전에 받아 둔 자막 가사도 그 자리에서 한 줄로 펴요
                try:
                    _syn_d = _lyr_deroll(syn0)
                except Exception:
                    _syn_d = []
                if _syn_d:
                    syn0 = _syn_d
                    d["synced"] = syn0
                    d["lyrics"] = "\n".join(x[1] for x in syn0)
                d["deroll"] = 1
                _nas_cache_save_lyr()
            if duration:
                # 노래 정보에 저장된 밀림이 있으면 그걸 먼저 써요 (이미 잰 곡).
                _stored = None
                try:
                    _stored = _music_meta_lib.get_lyrics_offset(artist, title, duration)
                except Exception:
                    _stored = None
                if _stored is not None:
                    _cur = d.get("shift")
                    if _cur is None or _cur == 0:
                        try:
                            syn0 = [[round(float(t) + _stored, 2), tx] for t, tx in syn0]
                        except Exception:
                            syn0 = d.get("synced") or []
                        d["synced"] = syn0
                        d["shift"] = _stored
                        _nas_cache_save_lyr()
                    elif _stored != _cur:
                        # 예전에 다른 값으로 밀었어요 — 저장된 값으로 다시 맞춰요
                        try:
                            syn0 = [[round(float(t) - _cur + _stored, 2), tx] for t, tx in syn0]
                        except Exception:
                            syn0 = d.get("synced") or []
                        d["synced"] = syn0
                        d["shift"] = _stored
                        _nas_cache_save_lyr()
            if "shift" not in d and duration:
                _sh = _lyr_maybe_shift(artist, title, syn0, duration, d.get("source", ""))
                if _sh is not None:
                    syn0, _off = _sh
                    d["synced"] = syn0
                    d["shift"] = _off
                    try:
                        _music_meta_lib.set_lyrics_offset(artist, title, _off, duration)
                    except Exception:
                        pass
                else:
                    d["shift"] = 0
                _nas_cache_save_lyr()
            if d.get("shift") and duration:
                # 이미 가사 저장소에 있는 밀림을 노래 정보에도 적어요 (다음부터 바로 쓰게).
                try:
                    if _music_meta_lib.get_lyrics_offset(artist, title, duration) is None:
                        _music_meta_lib.set_lyrics_offset(artist, title, d["shift"], duration)
                except Exception:
                    pass
            return _send_json(h, {"ok": True, "track_id": _lyr_track_id(artist, title),
                                   "lyrics": d["lyrics"], "synced": syn0,
                                   "source": d.get("source"), "cached": True,
                                   "providers": d.get("providers") or [],
                                   "shift": d.get("shift", 0) or 0})
    lyrics = ""
    synced = ""
    source = ""
    # 로마자 가사는 바로 쓰지 않고, 한글 가사를 더 찾아봐요.
    # 어느 곳에도 한글 가사가 없으면, 나중에 따로 알려줘요.
    roman_fallback = ("", "", "")

    def _take(lyr, syn, src):
        # 한글 가사면 받고, 로마자면 따로 저장만 해요
        nonlocal lyrics, synced, source, roman_fallback
        if not lyr:
            return False
        if _lyr_is_romanized(lyr):
            if not roman_fallback[0]:
                roman_fallback = (lyr, syn, src)
            return False
        lyrics, synced, source = lyr, syn, src
        return True

    _prov_tries = []

    _SRC_OF = {"lrclib-exact": "lrclib", "lrclib-search": "lrclib-search",
               "lyrics.ovh": "lyrics.ovh", "youtube-subs": "youtube-subs"}

    def _try_rec(name, ok, why=""):
        # 어느 공급자를 몇 번째로 봤고 왜 넘어갔는지 남긴다 (응답·캐시에 같이 적음).
        # 앞 공급자가 이미 가사를 찾았으면 뒤 단계는 실제로 안 본 것이므로 남기지 않는다.
        try:
            if name not in _lyr_provider_order():
                _prov_tries.append({"p": name, "ok": False, "why": "skip(순서표에 없음)"})
                return
            if ok and source != _SRC_OF.get(name):
                return
            _prov_tries.append({"p": name, "ok": bool(ok), "why": str(why or "")[:60]})
        except Exception:
            pass

    # 1) LRCLIB 딱 맞는 이름으로 먼저 (시간 정보 있는 가사도 같이 와요)
    exact_fallback = ("", "", "")
    if artist and _lyr_prov_on("lrclib-exact"):
        try:
            u = "https://lrclib.net/api/get?artist_name=" + urllib.parse.quote(artist) + "&track_name=" + urllib.parse.quote(title)
            d = _lyr_fetch(u)
            lyr1 = (d.get("plainLyrics") or "").strip()
            syn1 = (d.get("syncedLyrics") or "").strip()
            try:
                dur1 = float(d.get("duration") or 0) or 0
            except Exception:
                dur1 = 0
            # 틀고 있는 곡 길이가 있고, 딱 맞는 가사 길이가 5초 넘게 다르면 다른 버전일 수 있어요
            # (롤린: 딱 맞는 가사는 198초짜리, 틀고 있는 새 버전은 203초)
            # → 넓게 찾기(2단계)에서 길이 맞는 가사를 먼저 찾아보고, 없으면 이걸 써요
            if duration and dur1 and abs(dur1 - duration) > 5:
                if lyr1 and not _lyr_is_romanized(lyr1):
                    exact_fallback = (lyr1, syn1, "lrclib")
            else:
                _take(lyr1, syn1, "lrclib")
        except Exception:
            pass
    _try_rec("lrclib-exact", bool(lyrics), "" if lyrics else ("exact_fallback" if exact_fallback[0] else ("roman" if roman_fallback[0] else "miss")))
    # 2) LRCLIB 넓게 찾기 (이름이 조금 달라도 찾아요 — 머무르처럼 저장된 이름이 다를 때)
    if not lyrics and _lyr_prov_on("lrclib-search"):
        arts, titles = _lyr_variants(artist, title)
        tried = set()
        for a in arts[:3]:
            for t in titles[:3]:
                if (a, t) in tried:
                    continue
                tried.add((a, t))
                lyr, syn, src = _lyr_search_lrclib(a, t, duration)
                if _take(lyr, syn, src):
                    break
            if lyrics:
                break
        if not lyrics and not artist:
            # 가수 이름이 없을 때만 제목만으로 찾아요 (가수가 있으면 제목만 찾기는 다른 가수 곡을 가져와요)
            lyr, syn, src = _lyr_search_lrclib("", title, duration)
            _take(lyr, syn, src)
            if not lyrics:
                for t in titles[1:]:
                    lyr, syn, src = _lyr_search_lrclib("", t, duration)
                    if _take(lyr, syn, src):
                        break
    _try_rec("lrclib-search", bool(lyrics), "" if lyrics else ("roman" if roman_fallback[0] else "miss"))
    if not lyrics and exact_fallback[0]:
        # 넓게 찾기에서 길이 맞는 한글 가사를 못 찾았으면, 딱 맞는 가사를 써요
        _take(exact_fallback[0], exact_fallback[1], exact_fallback[2])
    # 3) lyrics.ovh (글자만 있는 가사)
    if not lyrics and _lyr_prov_on("lyrics.ovh"):
        arts, titles = _lyr_variants(artist, title)
        for a in arts[:2]:
            for t in titles[:2]:
                if not a:
                    continue
                try:
                    u2 = "https://api.lyrics.ovh/v1/" + urllib.parse.quote(a) + "/" + urllib.parse.quote(t)
                    d2 = _lyr_fetch(u2, timeout=8)
                    if _take((d2.get("lyrics") or "").strip(), "", "lyrics.ovh"):
                        break
                except Exception:
                    pass
            if lyrics:
                break
    _try_rec("lyrics.ovh", bool(lyrics), "" if lyrics else ("roman" if roman_fallback[0] else "miss"))
    if not lyrics and roman_fallback[0] and not any("가" <= ch <= "힣" for ch in _lyr_core_title(title)):
        # 진짜 영어 가사가 있어요 — 자동 자막(번역 자막)보다 진짜 가사를 먼저 보여줘요
        lyrics, synced, source = roman_fallback
    if not lyrics and _lyr_prov_on("youtube-subs"):
        # 4) 유튜브 자동 자막 (한국어) — 두 곳에 없을 때만
        lyr, syn, src = _lyr_subs(artist, title)
        _take(lyr, syn, src)
    _try_rec("youtube-subs", bool(lyrics), "" if lyrics else "miss")
    if not lyrics:
        # 한글 가사가 어디에도 없고, 로마자 가사만 있어요
        if roman_fallback[0]:
            # 노래 제목이 한글이면 한글 노래예요 — 로마자를 보여주지 않아요
            if any("가" <= ch <= "힣" for ch in _lyr_core_title(title)):
                if len(_LYR_CACHE) >= _LYR_CACHE_MAX:
                    _LYR_CACHE.pop(next(iter(_LYR_CACHE)))
                _lyr_cache_put(key, {"lyrics": "", "synced": [], "source": "", "miss": True, "err": "hangul_not_found", "ts": time.time()})
                _nas_cache_save_lyr()
                _lyr_cache_put(key, {"lyrics": "", "synced": [], "source": "", "miss": True, "err": "hangul_not_found", "ts": time.time(), "providers": _prov_tries})
                return _send_json(h, {"ok": False, "error": "hangul_not_found", "providers": _prov_tries})
            # 제목이 영어면 영어 노래일 수 있어요 — 로마자(영어) 가사를 보여줘요
            lyrics, synced, source = roman_fallback
        else:
            if len(_LYR_CACHE) >= _LYR_CACHE_MAX:
                _LYR_CACHE.pop(next(iter(_LYR_CACHE)))
            _lyr_cache_put(key, {"lyrics": "", "synced": [], "source": "", "miss": True, "err": "not_found", "ts": time.time(), "providers": _prov_tries})
            _nas_cache_save_lyr()
            return _send_json(h, {"ok": False, "error": "not_found", "providers": _prov_tries})
    lyrics = _clean_lyr_lines(lyrics)
    if not lyrics:
        if len(_LYR_CACHE) >= _LYR_CACHE_MAX:
            _LYR_CACHE.pop(next(iter(_LYR_CACHE)))
        _lyr_cache_put(key, {"lyrics": "", "synced": [], "source": "", "miss": True, "err": "not_found", "ts": time.time(), "providers": _prov_tries})
        _nas_cache_save_lyr()
        return _send_json(h, {"ok": False, "error": "not_found", "providers": _prov_tries})
    syn = _parse_lrc(synced) if synced else []
    _shift = 0
    _stored = None
    try:
        _stored = _music_meta_lib.get_lyrics_offset(artist, title, duration)
    except Exception:
        _stored = None
    if _stored is not None:
        try:
            syn = [[round(float(t) + _stored, 2), tx] for t, tx in syn]
        except Exception:
            pass
        _shift = _stored
    else:
        _sh = _lyr_maybe_shift(artist, title, syn, duration, source)
        if _sh is not None:
            syn, _shift = _sh[0], _sh[1]
            try:
                _music_meta_lib.set_lyrics_offset(artist, title, _shift, duration)
            except Exception:
                pass
    if len(_LYR_CACHE) >= _LYR_CACHE_MAX:
        _LYR_CACHE.pop(next(iter(_LYR_CACHE)))
    _lyr_cache_put(key, {"lyrics": lyrics, "synced": syn, "source": source, "shift": _shift,
                       "providers": _prov_tries,
                       "dur": round(float(duration), 1) if duration else 0,
                       "deroll": 1 if (source or "").startswith("youtube-subs") else 0,
                       "_artist": artist, "_title": title})
    _nas_cache_save_lyr()
    return _send_json(h, {"ok": True, "track_id": _lyr_track_id(artist, title),
                           "lyrics": lyrics, "synced": syn, "source": source, "cached": False, "shift": _shift,
                           "providers": _prov_tries})
