# 공식 음원 점수·영상 종류·프로그램 태그·제목 정리 시험이에요.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import music_meta as m

DATA = {
    "channels": {"SMTOWN": "SM", "KBS Kpop": "KBS", "Beginagain 비긴어게인": "비긴어게인"},
    "official_channels": ["SMTOWN", "HYBE LABELS"],
    "songs": {},
}


def norm(raw, channel, thumb="", artist=""):
    return m.normalize("", raw, channel, DATA, thumbnail=thumb, artist=artist)


def test_existing_fields_kept_and_new_fields_added():
    r = norm("aespa 에스파 'Whiplash' MV", "SMTOWN", "https://x/a.jpg", "aespa")
    assert r["title"] == "Whiplash" and r["tag"] == "SM" and r["official"] is True
    assert r["raw_title"] == "aespa 에스파 'Whiplash' MV"
    assert 0 <= r["official_score"] <= 100 and r["official_score"] >= 70
    assert r["video_type"] == "공식 뮤직비디오" and "공식 뮤직비디오" in r["tags"]
    assert "공식 채널" in r["official_tags"] and "사진 있음" in r["official_tags"]


def test_official_audio_scores_higher_than_cover_and_fancam():
    good = norm("아이유 '밤편지' (Official Audio)", "이지금 [IU Official]", "https://x/a.jpg", "아이유")
    cover = norm("아이유 밤편지 커버 (Official Audio)", "아무개 Official", "", "아이유")
    fancam = norm("카리나 직캠 Whiplash", "GirlGroupGallery", "", "카리나")
    assert good["video_type"] == "공식 음원" and good["official_score"] >= 80
    assert cover["video_type"] == "커버·리액션" and cover["official"] is False
    assert fancam["video_type"] == "직캠" and fancam["official"] is False
    assert good["official_score"] > cover["official_score"] + 40
    assert good["official_score"] > fancam["official_score"] + 40


def test_video_types_and_program_tags():
    cases = [
        ("성시경 - 거리에서 | 유희열의 스케치북", "KBS Kpop", "방송 공연", "스케치북"),
        ("박효신 - 야생화 (Begin Again 비긴어게인)", "Beginagain 비긴어게인", "방송 공연", "비긴어게인"),
        ("조용필 - 모나리자 열린음악회", "KBS", "방송 공연", "열린음악회"),
        ("나훈아 - 테스형! 복면가왕", "MBC", "방송 공연", "복면가왕"),
        ("[최초공개] NewJeans - Super Shy @인기가요 inkigayo 20230716", "SBS 인기가요", "방송 공연", "인기가요"),
        ("IVE - LOVE DIVE 뮤직뱅크", "KBS Kpop", "방송 공연", "뮤직뱅크"),
        ("바다 - MAD 라디오 라이브", "SBS 라디오", "방송 공연", "라디오"),
        ("장원영 - 곡 오디션 무대", "Mnet TV", "방송 공연", "오디션"),
        ("백예린 - Square Live at 축제", "Yerin Baek", "공연", "축제 공연"),
        ("IVE - LOVE DIVE 안무 연습 영상", "IVE", "연습·안무", None),
        ("곡 제목", "가수 - Topic", "공식 음원", None),
    ]
    for raw, channel, vtype, prog in cases:
        r = norm(raw, channel)
        assert r["video_type"] == vtype, (raw, r)
        if prog:
            assert prog in r["program_tags"] and prog in r["tags"], (raw, r)
    assert set(m.VIDEO_TYPES) == {"공식 음원", "공식 뮤직비디오", "공연", "방송 공연",
                                  "직캠", "연습·안무", "커버·리액션"}


def test_clean_title_removes_noise_keeps_distinction():
    assert m.clean_title("[최초공개] 태연 'Weekend' (Japanese Ver.) #태연 고화질",
                         "TAEYEON Official") == "Weekend (Japanese Ver.)"
    assert m.clean_title("가수 - 곡 (Remix) (Official Audio) #가수") == "가수 - 곡 (Remix)"
    assert m.clean_title("IU - 밤편지 | IU", "IU") == "IU - 밤편지"
    assert m.clean_title("SMTOWN - SMTOWN - 곡 | SMTOWN", "SMTOWN") == "SMTOWN - 곡"
    assert m.clean_title("임영웅 - 사랑은 늘 도망가 [고화질]") == "임영웅 - 사랑은 늘 도망가"
    r = norm("태연 - Weekend (Japanese Ver.) [최초공개]", "TAEYEON Official", "", "태연")
    assert r["title"] == "Weekend (Japanese Ver.)"
    assert r["raw_title"].endswith("[최초공개]")  # 원본 제목은 버리지 않아요


def test_apply_row_passes_thumbnail_and_artist():
    r = m.apply_row({"title": "임영웅 - 사랑은 늘 도망가", "channel": "임영웅",
                     "artist": "임영웅", "thumbnail": "https://x/a.jpg"})
    assert r["official_score"] >= 50 and "사진 있음" in r["official_tags"]
    assert r["video_type"] == "공식 음원"


def test_fan_channel_gets_no_official_bonus():
    fan = norm("아이유 - 밤편지 (Official Audio)", "IU Official Fan", "", "아이유")
    real = norm("아이유 - 밤편지 (Official Audio)", "IU Official", "", "아이유")
    assert "팬 채널 감점" in fan["official_tags"]
    assert "공식 채널" not in fan["official_tags"] and "공식 표시 채널" not in fan["official_tags"]
    assert real["official_score"] > fan["official_score"] + 30
    # 팬텀싱어는 팬 채널이 아니에요.
    phantom = norm("포레스텔라 - 곡 (Official Audio)", "팬텀싱어 Official", "", "포레스텔라")
    assert "팬 채널 감점" not in phantom["official_tags"]


def test_artist_match_is_not_substring_only():
    # 이름이 부분으로 들어간 다른 채널은 가수 일치로 보지 않아요.
    wrong = norm("진 - 곡 (Official Audio)", "Jinwoo Official", "", "진")
    right = norm("태연 - Weekend (Official Audio)", "TAEYEON Official", "", "태연")
    both = norm("임영웅 - 사랑은 늘 도망가", "임영웅 Lim Young Woong", "", "임영웅")
    assert "가수 일치" not in wrong["official_tags"]
    assert "가수 일치" in right["official_tags"]
    assert "가수 일치" in both["official_tags"]


def test_program_tags_do_not_misread_names():
    # 라디오헤드는 라디오 방송이 아니에요.
    r = norm("라디오헤드 - Creep", "Radiohead")
    assert r["program_tags"] == [] and r["video_type"] != "방송 공연"
    g = norm("아이브 - LOVE DIVE 가요대제전", "MBC")
    assert "가요대제전" in g["program_tags"] and g["video_type"] == "방송 공연"
    b = norm("성시경 - 거리에서 불후의명곡", "KBS")
    assert "불후의명곡" in b["program_tags"]
    assert len(m.PROGRAM_PATTERNS) == 24
    # 쇼미 약자와 킬링보이스도 구체 프로그램으로 잡아요. (261213 영상 검수)
    assert "쇼미더머니" in norm("[SMTM11/풀버전] ♬ 위하여 - 블라세", "Mnet TV")["program_tags"]
    assert "킬링보이스" in norm("아이유 킬링보이스 라이브", "dingo music")["program_tags"]
    assert m.clean_title("[ENG] [#SMTM11/풀버전] ♬ 위하여 (Feat. 릴보이) - 블라세 @팀 음원미션 #쇼미더머니11 EP.6", "Mnet TV") == "위하여 (Feat. 릴보이) - 블라세"
    assert m.clean_title("[예능연구소 직캠] 뉴진스 민지 직캠", "MBC") == "뉴진스 민지 직캠"


def test_clean_title_keeps_live_and_feat_distinction():
    assert m.clean_title("아이유 '밤편지' (Live)", "IU Official") == "밤편지 (Live)"
    assert m.clean_title("아이유 '밤편지' (feat. 누군가)", "IU Official") == "밤편지 (feat. 누군가)"
    assert m.clean_title("태연 「Weekend」 Official MV", "TAEYEON Official") == "Weekend"
    assert norm("【최초공개】태연 - Weekend", "TAEYEON Official", "", "태연")["title"] == "Weekend"
    assert m.clean_title("가수 '곡' (Inst.)", "채널") == "곡 (Inst.)"


def test_practice_needs_video_mark():
    # 곡 제목이 '연습'인 것과 연습 영상을 나눠요.
    song = norm("가수 - 연습", "가수")
    dance = norm("IVE - LOVE DIVE 안무 연습 영상", "IVE")
    assert song["video_type"] != "연습·안무"
    assert dance["video_type"] == "연습·안무"


def test_alias_table_loads_validates_and_grew():
    table = m.load_artist_aliases()
    assert len(table) >= 96
    assert table["아이들"]["official"] == "(G)I-DLE"
    assert table["있지"]["official"] == "ITZY"
    assert m.artist_alias_problems() == []
    # 그룹 이름은 개인 이름 집합에 넣지 않아요.
    assert "blackpink" not in m._artist_alias_norms("로제")
    assert "gidle" in m._artist_alias_norms("아이들")


def test_alias_loader_skips_broken_rows(tmp_path):
    import json as _json
    p = tmp_path / "aliases.json"
    p.write_text(_json.dumps({"artists": {
        "가수": {"official": "Singer", "aliases": "Solo", "group": "", "tags": []},
        "깨진줄": "문자열",
        "": {"official": "X"},
    }}, ensure_ascii=False), encoding="utf-8")
    table = m.load_artist_aliases(p)
    assert list(table) == ["가수"] and table["가수"]["aliases"] == ["Solo"]
    problems = m.artist_alias_problems({"가수": {"official": "", "aliases": []},
                                        "다른가수": {"official": "가수", "aliases": []}})
    assert len(problems) == 2


def test_agency_artist_tags_and_trust():
    # 와이지 태그로 블랙핑크·빅뱅이 함께 찾아져야 해요.
    for raw, ch, art in [("BLACKPINK - Pink Venom M/V", "BLACKPINK", "블랙핑크"),
                         ("BIGBANG - 봄여름가을겨울 M/V", "BIGBANG", "빅뱅"),
                         ("제니 - You & Me (Official Video)", "JENNIE", "제니")]:
        r = m.normalize("", raw, ch, artist=art, thumbnail="https://x/a.jpg")
        assert r["agency_tags"] == ["와이지"], r
        assert art in r["artist_tags"] and "와이지" in r["tags"]
        assert r["trust_score"] >= 70 and r["quality_pass"] is True
    # 멤버는 그룹 소속사를 물려받아요.
    assert m.agency_tags("카리나") == ["에스엠"]
    assert m.agency_tags("장원영") == ["스타쉽"]
    # 방송사·유통 채널은 소속사가 아니에요.
    assert m.agency_tags("", "KBS Kpop") == []
    assert m.agency_tags("", "1theK (원더케이)") == []
    assert m.agency_tags("", "YG ENTERTAINMENT") == ["와이지"]


def test_specific_program_tags_replace_generic():
    cases = [("쇼미더머니 11회 - 곡", "Mnet TV", "쇼미더머니"),
             ("슈퍼스타K - 버스커버스커 벚꽃 엔딩", "Mnet TV", "슈퍼스타K"),
             ("K팝스타 - 악뮤", "SBS", "K팝스타"),
             ("나는 가수다 - 임재범 여러분", "MBC", "나는가수다"),
             ("IVE - LOVE DIVE 인기가요", "SBS 인기가요", "인기가요"),
             ("IVE - LOVE DIVE 음악중심", "MBCkpop", "음악중심")]
    for raw, ch, prog in cases:
        r = norm(raw, ch)
        assert prog in r["program_tags"], (raw, r)
        assert "음악방송" not in r["program_tags"] and "오디션" not in r["program_tags"]
        assert r["video_type"] == "방송 공연"
    # 버스커버스커의 '커버'는 커버 영상이 아니에요.
    assert norm("슈퍼스타K - 버스커버스커 벚꽃 엔딩", "Mnet TV")["video_type"] != "커버·리액션"


def test_quality_gate_rejects_wrong_tags():
    # '회' 같은 제목 조각은 가수도 태그도 아니에요.
    assert m.verified_artist("회") == ""
    assert m.artist_tags("회") == []
    kept, rejected = m.clean_tags(["회", "13회", "방송", "공식 뮤직비디오", "와이지", "와이지", "SM"])
    assert kept == ["공식 뮤직비디오", "와이지", "에스엠"]
    assert "회" in rejected and "13회" in rejected
    # 검증할 근거가 없는 영상은 품질 관문을 통과하지 못해요.
    r = norm("아무 제목", "아무 채널")
    assert r["quality_pass"] is False and r["trust_score"] < 50
    # 프로그램 이름은 가수 이름으로 뽑지 않아요.
    assert m.artist_hint("나는 가수다 - 임재범 여러분", "MBC") != "나는 가수다"
