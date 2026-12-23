"""공통 독서 리포트 기능.

모든 Telegram 프로필은 이 패키지의 계약과 파이프라인을 사용해야 한다.
프로필별 book 구현을 추가하지 않는다.
"""

from .contract import BOOK_PROFILES, BOOK_COMMANDS, BOOK_MODES, BOOK_INLINE_ACTIONS, load_contract

__all__ = ["BOOK_PROFILES", "BOOK_COMMANDS", "BOOK_MODES", "BOOK_INLINE_ACTIONS", "load_contract"]
