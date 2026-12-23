"""티켓 글 읽기 규칙 시험. server.py 에서 떼어 낸 routes/ticket_text.py 를 고정한다."""
from routes.ticket_text import (_bl_lifecycle, _bl_parse, _bl_pretty, _bl_priority,
                                _bl_priority_kr, _bl_ticket_label, _bl_title)


def test_parse_frontmatter():
    meta, body = _bl_parse("---\ntitle: 시험 일\npriority: high # 주석\n---\n본문이다")
    assert meta["title"] == "시험 일"
    assert meta["priority"] == "high"
    assert "본문이다" in body


def test_parse_plain_text():
    meta, body = _bl_parse("머리말 없는 글")
    assert meta == {}
    assert body == "머리말 없는 글"


def test_priority_words_and_numbers():
    assert _bl_priority("high") == 2
    assert _bl_priority("보통") == 5
    assert _bl_priority("3") == 3
    assert _bl_priority("") == 9
    assert _bl_priority_kr(2) == "높음"
    assert _bl_priority_kr(9) == "낮음"


def test_title_fallbacks():
    assert _bl_title({"title": "제목"}, "", "파일명") == "제목"
    assert _bl_title({}, "# 본문 제목\n내용", "파일명") == "본문 제목"
    assert _bl_pretty("auto_AP004_공부방_정리") == "공부방 정리"


def test_lifecycle_stages():
    assert _bl_lifecycle("대기", "대기", {}) == "대기"
    assert _bl_lifecycle("진행중", "진행중", {}) == "진행"
    assert _bl_lifecycle("완료", "완료", {}) == "완료보고"
    assert _bl_lifecycle("완료", "완료", {"verify_result": "pass"}) == "최종완료"
    assert _bl_lifecycle("보류", "대기", {}) == "보류"
    assert _bl_lifecycle("취소", "대기", {}) == "취소"


def test_ticket_label():
    assert _bl_ticket_label("261213-46_어떤_일") == "261213-46"
    assert _bl_ticket_label("auto_ap091_일") == "AP091"
    assert _bl_ticket_label("이름만") == ""
