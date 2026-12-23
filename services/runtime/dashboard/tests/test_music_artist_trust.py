# 가수 신뢰도 점수제 시험: 이름만으로 무명 가수를 고르지 않는지 봐요.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import study_audio_api as m


def test_parse_count():
    assert m._parse_count("20.4M") == 20400000
    assert m._parse_count("50.8K") == 50800
    assert m._parse_count("27") == 27
    assert m._parse_count("1.2억") == 120000000
    assert m._parse_count(None) == 0


def test_alias_table_has_korean_official_pairs():
    table = m._artist_alias_table()
    assert table["로제"]["official"] == "ROSÉ"
    assert table["윤미래"]["official"] == "yoonmirae"
    assert len(table) >= 50


def test_famous_official_beats_unknown_same_korean_name():
    famous, tags, _s, _mo = m._artist_candidate_score(
        "로제", {"artist": "ROSÉ", "shuffleId": "x", "thumbnails": [{"url": "https://x/a.jpg", "width": 120}]},
        {"name": "ROSÉ", "subscribers": "20.4M", "monthlyListeners": "224M"}, 0)
    unknown, utags, _s2, _mo2 = m._artist_candidate_score(
        "로제", {"artist": "LOZÉ - 로제", "shuffleId": "x", "thumbnails": [{"url": "https://x/b.jpg", "width": 120}]},
        {"name": "LOZÉ - 로제", "subscribers": "27", "monthlyListeners": None}, 2)
    assert famous > unknown + 50
    assert "공식 이름 연결" in tags and "구독자 적음" in utags


def test_group_does_not_get_member_alias_bonus():
    score, tags, _s, _mo = m._artist_candidate_score(
        "슈가", {"artist": "BTS", "shuffleId": "x", "thumbnails": [{"url": "https://x/a.jpg", "width": 120}]},
        {"name": "BTS", "subscribers": "86.7M", "monthlyListeners": "191M"}, 0)
    assert "이름 안 맞음" in tags


def test_identity_only_when_selected_name_matches():
    wrong = m._artist_identity("LOZÉ - 로제", "로제")
    right = m._artist_identity("ROSÉ", "로제")
    assert wrong["matched"] is False and "로제" not in wrong["bio"]
    assert right["matched"] is True and "로제" in right["songs"] and "blackpink" in right["bio"]


def test_alias_table_covers_previously_missed_names():
    table = m._artist_alias_table()
    expected = {
        "민지": "Minji", "가을": "GAEUL", "태연": "TAEYEON", "카리나": "KARINA",
        "장원영": "Jang Won-young", "해린": "Haerin", "바다": "BADA",
        "사쿠라": "Sakura", "임영웅": "Lim Young Woong", "나훈아": "Na Hoon-a",
        "조용필": "Cho Yong Pil", "백예린": "Yerin Baek",
        "성시경": "Sung Si Kyung", "박효신": "Park Hyo Shin",
    }
    for ko, official in expected.items():
        assert table[ko]["official"] == official, ko
    assert len(table) >= 96


def test_member_search_does_not_pick_group():
    # 개인 채널이 없어도 그룹을 대신 고르면 안 돼요.
    for query, group in [("민지", "NewJeans"), ("가을", "IVE"), ("카리나", "aespa"),
                         ("장원영", "IVE"), ("해린", "NewJeans"), ("사쿠라", "LE SSERAFIM"),
                         ("태연", "Girls' Generation"), ("바다", "S.E.S.")]:
        _score, tags, _s, _mo = m._artist_candidate_score(
            query, {"artist": group, "shuffleId": "x",
                    "thumbnails": [{"url": "https://x/a.jpg", "width": 120}]},
            {"name": group, "subscribers": "10M", "monthlyListeners": "10M"}, 0)
        assert "이름 안 맞음" in tags, (query, group, tags)


def test_official_solo_name_gets_alias_bonus():
    for query, official in [("태연", "TAEYEON"), ("임영웅", "Lim Young Woong"),
                            ("백예린", "Yerin Baek"), ("박효신", "Park Hyo Shin")]:
        score, tags, _s, _mo = m._artist_candidate_score(
            query, {"artist": official, "shuffleId": "x",
                    "thumbnails": [{"url": "https://x/a.jpg", "width": 120}]},
            {"name": official, "subscribers": "1M", "monthlyListeners": "1M"}, 0)
        assert "공식 이름 연결" in tags and score >= 90, (query, score, tags)


def test_alias_table_covers_added_groups_and_soloists():
    table = m._artist_alias_table()
    expected = {
        "아이들": "(G)I-DLE", "있지": "ITZY", "엔믹스": "NMIXX", "아일릿": "ILLIT",
        "라이즈": "RIIZE", "에이티즈": "ATEEZ", "동방신기": "TVXQ",
        "선미": "SUNMI", "청하": "CHUNG HA", "화사": "HWASA", "지코": "ZICO",
    }
    for ko, official in expected.items():
        assert table[ko]["official"] == official, ko
