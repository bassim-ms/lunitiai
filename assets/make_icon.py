"""Draws the lunitiAI app icon (enamel white tile, ink "L", baby blue / green / orange dots) as a multi-size .ico."""
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((32, 32, S - 32, S - 32), radius=290, fill=(255, 255, 255, 255), outline=(210, 205, 193, 255), width=24)
ink, w = (30, 34, 39, 255), 92
d.line([(336, 272), (336, 752)], fill=ink, width=w)
d.line([(336, 752), (624, 752)], fill=ink, width=w)
for cx, cy in ((336, 272), (336, 752), (624, 752)):
    d.ellipse((cx - w // 2, cy - w // 2, cx + w // 2, cy + w // 2), fill=ink)
for (cx, cy), col in (((544, 320), (191, 221, 247)), ((720, 432), (199, 235, 213)), ((720, 640), (255, 221, 185))):
    d.ellipse((cx - 78, cy - 78, cx + 78, cy + 78), fill=col + (255,))
out = Path(__file__).with_name("lunitiai.ico")
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((512, 512), Image.LANCZOS).save(Path(__file__).with_name("lunitiai.png"))
print("wrote", out)
