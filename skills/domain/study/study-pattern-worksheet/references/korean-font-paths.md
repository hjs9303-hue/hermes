# Korean Font Paths

These are tested paths for Korean text rendering in Pillow.

Preferred order:
1. `/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc`
2. `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc`
3. `/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf`

Fallback: `ImageFont.load_default()`

Common failure mode:
- `reportlab`/`matplotlib` Korean font registration often fails in `execute_code` because those envs use a stripped interpreter.
- `Pillow` truetype loading from system font paths usually succeeds.

Quick test snippet:
```python
from PIL import ImageFont
for p in [
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf',
]:
    try:
        ImageFont.truetype(p, 18)
        print('ok', p)
        break
    except Exception as e:
        print('miss', p, e)
```
