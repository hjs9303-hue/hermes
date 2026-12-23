"""Shared overlay helpers."""
from __future__ import annotations

import os
import matplotlib.font_manager as fm


FONT_PATH = "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"
FONT_NAME = "NanumGothic"
if os.path.exists(FONT_PATH):
    fm.fontManager.addfont(FONT_PATH)
    fm._load_fontmanager(try_read_cache=False)


def korean_fontprops(size: int = 9, weight: str = "bold"):
    if os.path.exists(FONT_PATH):
        fp = fm.FontProperties(fname=FONT_PATH)
        fp.set_size(size)
        fp.set_weight(weight)
        return fp
    return dict(family=FONT_NAME, size=size, weight=weight)
