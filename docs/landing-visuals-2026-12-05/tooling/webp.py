"""Saves a screenshot as WebP at 1200 and 2400 px wide, for the landing page's real-screen card.
Usage: python3 webp.py <in.png> <out-prefix>   (writes <out-prefix>-1200.webp and <out-prefix>-2400.webp)"""
import sys
from PIL import Image
src, prefix = sys.argv[1], sys.argv[2]
im = Image.open(src).convert("RGB")
for w in (1200, 2400):
    h = round(im.height * w / im.width)
    im.resize((w, h), Image.LANCZOS).save(f"{prefix}-{w}.webp", "WEBP", quality=80, method=6)
    print(f"{prefix}-{w}.webp", w, h)
