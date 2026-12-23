from __future__ import annotations

"""Re-export canonical `generate_chart` from `chart_image.py`.

`chart_image.py` is the canonical implementation. This module exists only
so callers using `chart.image.generate_chart` continue to work during
the transition. Do NOT add feature logic here; edit `chart_image.py`
instead.
"""
from chart_image import generate_chart  # noqa: F401

__all__ = ["generate_chart"]
