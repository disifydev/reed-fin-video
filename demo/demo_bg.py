"""Кадр-заглушка «как будто серия финансового сериала» — фон для превью плашки."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("REED_CONTENT_ROOT", REPO); sys.path.insert(0, REPO)
from engine import *  # noqa
from PIL import Image, ImageDraw

im = background((300, 1500)).convert("RGBA")
d = ImageDraw.Draw(im)
im.alpha_composite(eyebrow_sprite("СЕРИЯ 3 · ДЕНЬ 12 ИЗ 60"), (80, 260))
im.alpha_composite(text_sprite("Кофейня за 1 ₽", "unbounded_bold.ttf", 86, "chrome", 0, (0, 0, 0), 6), (70, 340))
d.rounded_rectangle((80, 1180, 1000, 1440), radius=40, fill=(17, 19, 20), outline=(38, 42, 45), width=3)
d.text((120, 1240), "Гостей в день", font=BODY(40), fill=MUTED, anchor="lm")
d.text((960, 1240), "87 / 300", font=H1(56), fill=LIME, anchor="rm")
d.rounded_rectangle((120, 1300, 960, 1330), radius=15, fill=(38, 42, 45))
d.rounded_rectangle((120, 1300, 120 + int(840 * 87 / 300), 1330), radius=15, fill=LIME)
d.text((120, 1390), "Вклад", font=BODY(40), fill=MUTED, anchor="lm")
d.text((960, 1390), "214 000 ₽", font=H1(48), fill=TEXT, anchor="rm")
im.convert("RGB").save(sys.argv[1])
