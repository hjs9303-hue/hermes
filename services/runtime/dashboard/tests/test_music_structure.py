# 음악 앱 복리 구조 시험: 모듈·이름 연결·점수·태그·제목·개인 기록·나스 숨기기·영상 탭이 깨지면 실패해요.
import json
import pathlib
import sys

D = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(D))
import music_meta  # noqa: E402

LIVE = (D / "music.html").read_text(encoding="utf-8", errors="ignore")
PROFILE = (D / "static/js/music-profile.js").read_text(encoding="utf-8", errors="ignore")


def test_bottom_tabs_six_with_video():
    for tab in ["home", "explore", "chart", "video", "ai", "mymusic"]:
        assert f'data-tab="{tab}"' in LIVE


def test_alias_table_at_least_68():
    data = json.loads((D / "data/music_artist_aliases.json").read_text(encoding="utf-8"))
    assert len(data["artists"]) >= 68


def test_video_types_and_programs():
    assert len(music_meta.VIDEO_TYPES) == 7
    assert len(music_meta.PROGRAM_PATTERNS) >= 9


def test_official_score_and_title_clean():
    row = music_meta.apply_row({"title": "[최초공개] 아이유 - 밤편지 (Official MV)", "channel": "이지금 [IU Official]", "thumbnail": "https://x/a.jpg", "artist": "아이유"})
    assert "최초공개" not in row["title"]
    assert row["official_score"] >= 50


def test_sort_labels():
    for label in ["조회수순", "추천순", "가수순"]:
        assert label in LIVE


def test_admin_button_not_hidden_and_nas_hidden():
    # 관리자 켜기 버튼을 숨기거나 관리자 표시를 지우면 안 돼요 (켜야 나스가 보여요)
    assert "rawRemove.call(localStorage, 'mw_admin_v1')" not in PROFILE
    assert "hideNas" in PROFILE
    assert "개인 기록만 보여요" in PROFILE


def test_artist_video_tabs_and_failure_notice():
    assert "mw-artist-video-tabs" in PROFILE
    assert "mw-fail-note" in PROFILE
    assert "다시 시도" in PROFILE


def test_artist_sort_structure_ten():
    # 가수 묶기·곡 이름만·한글 먼저·큰 사진·조회수·태그 한 번·제목 전체·가수별·같은 곡 비교·더보기
    for marker in ["vid-group", "videoDisplay", "VIDEO_ARTIST_KO", "width:96px;height:54px",
                   "조회수 \" + fmtViews", "tags: [tag]", "-webkit-line-clamp:unset",
                   "vid-artists", "video-compare", "vid-load-more"]:
        assert marker in LIVE, marker


def test_agency_program_quality_structure():
    # 소속사 고르기·구체 프로그램 칩·품질 관문이 화면에 있어야 해요.
    for marker in ["VIDEO_AGENCIES", "video-agency", "vid-agencies", "agency_tags",
                   "슈퍼스타K", "쇼미더머니", "K팝스타", "나는가수다", "quality_pass"]:
        assert marker in LIVE, marker
    data = json.loads((D / "data/music_artist_aliases.json").read_text(encoding="utf-8"))
    filled = [k for k, v in data["artists"].items() if v.get("agency")]
    assert len(filled) >= 89
    videos = json.loads((D / "data/music_videos.json").read_text(encoding="utf-8"))["videos"]
    assert videos and all(v.get("quality_pass") for v in videos)
    assert sum(1 for v in videos if v.get("agency_tags")) >= 96
