#!/usr/bin/env python3
"""Zero-dependency Korean choseong search & josa helper (inspired by toss/es-hangul)."""
_CHOS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"

def choseong(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            out.append(_CHOS[(code - 0xAC00) // 588])
        else:
            out.append(ch)
    return "".join(out)

def match_choseong(target: str, query: str) -> bool:
    t, q = target.replace(" ", "").lower(), query.replace(" ", "").lower()
    return (q in t) or (q in choseong(t))

def josa(word: str, pair: str) -> str:
    """josa('지우님', '은/는') -> '지우님은', josa('사과', '이/가') -> '사과가'."""
    a, b = pair.split("/")
    if not word:
        return word
    code = ord(word[-1])
    has_batchim = (0xAC00 <= code <= 0xD7A3) and (((code - 0xAC00) % 28) != 0)
    return word + (a if has_batchim else b)

if __name__ == "__main__":
    assert match_choseong("주주야비휴휴", "ㅈㅈㅇㅂ") is True
    assert match_choseong("부산교통공사", "ㅂㅅㄱㅌ") is True
    assert josa("지우님", "은/는") == "지우님은"
    assert josa("사과", "이/가") == "사과가"
    print("KO_HANGUL_OK")
