"""Движок видео Reed: вертикаль 1080×1920, 30 fps, фирменный стиль (чёрный #08090a, сетка точек, лайм #aaff00,
хромовые заголовки Unbounded, текст Golos, 3D-призраки). Кадры рисует Pillow, кодирует ffmpeg (пайп rawvideo),
звук — пак 8-бит из /root/reed_content/sfx/pack.

Идея: ролик = список слоёв Layer(start, end, draw). draw(fr, t, lt, k) рисует на кадре fr (RGB) —
t: время ролика, lt: время от начала слоя, k: 0..1 прогресс слоя. Всё тяжёлое (текст, призраки, телефон)
рендерится один раз в спрайты и кешируется — кадр собирается из готовых кусков.

Безопасные зоны TikTok: текст держать в x 80..940, y 240..1480 (низ занят подписью, справа — кнопки)."""
import math, os, subprocess, sys, time
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

ROOT = os.environ.get("REED_CONTENT_ROOT", "/root/reed_content")
FONTS = ROOT + "/brand/fonts/"
GHOSTS = ROOT + "/brand/ghosts/"
SFX = ROOT + "/sfx/pack/"
W, H, FPS = 1080, 1920, 30

BG = (8, 9, 10); SURF = (17, 19, 20); SURF2 = (24, 27, 29); LINE = (38, 42, 45)
LIME = (170, 255, 0); TEXT = (242, 244, 243); MUTED = (138, 145, 141); INK = (10, 12, 8); RED = (255, 77, 77)


# ── утилиты ──────────────────────────────────────────────────────────────
def clamp(x, a=0.0, b=1.0): return a if x < a else b if x > b else x
def lerp(a, b, k): return a + (b - a) * k
def ease_out(k): k = clamp(k); return 1 - (1 - k) ** 3
def ease_in(k): k = clamp(k); return k ** 3
def ease_io(k): k = clamp(k); return 4 * k ** 3 if k < .5 else 1 - (-2 * k + 2) ** 3 / 2
def back_out(k, s=1.7): k = clamp(k); k -= 1; return 1 + k * k * ((s + 1) * k + s)
def seg(t, a, b): return clamp((t - a) / max(1e-6, b - a))


def trim_caches(keep=("font", "background", "ghost", "glow_sprite")):
    """Чистит lru-кэши спрайтов (позы персонажей почти не повторяются, кэш только копит память)."""
    import gc
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", "") or ""
        if not f.startswith(ROOT):
            continue
        for name, fn in list(vars(mod).items()):
            if name in keep or not hasattr(fn, "cache_clear"):
                continue
            fn.cache_clear()
    _SC.clear()
    gc.collect()


@lru_cache(None)
def font(name, size): return ImageFont.truetype(FONTS + name, size)


def H1(s): return font("unbounded_bold.ttf", s)
def LBL(s): return font("unbounded_semibold.ttf", s)
def BODY(s): return font("golos_medium.ttf", s)
def BOLD(s): return font("golos_semibold.ttf", s)


# ── спрайты ──────────────────────────────────────────────────────────────
def chrome_fill(size):
    """Вертикальный хромовый градиент как у заголовков кабинета."""
    w, h = size
    g = Image.new("RGB", (1, h))
    for y in range(h):
        k = y / max(1, h - 1)
        c = (255, 255, 255) if k < .45 else tuple(int(255 - (255 - v) * ((k - .45) / .55)) for v in (150, 158, 164))
        g.putpixel((0, y), c)
    return g.resize((w, h))


@lru_cache(160)
def text_sprite(txt, fname, size, color="white", stroke=0, stroke_color=(0, 0, 0), shadow=0):
    """RGBA-спрайт строки. color: 'chrome' | 'lime' | RGB-кортеж | 'white'."""
    f = font(fname, size)
    pad = stroke + shadow + 8
    # высота — по метрикам шрифта, а не по буквам слова: у всех слов одного кегля общая базовая линия
    # (иначе «стоит» и «Reed» в одной строке субтитра стоят на разных уровнях)
    l, _, r, _ = f.getbbox(txt, stroke_width=stroke)
    asc, desc = f.getmetrics()
    w, h = r - l + pad * 2, asc + desc + pad * 2
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    o = (pad - l, pad)
    if shadow:
        sh = Image.new("L", (w, h), 0)
        ImageDraw.Draw(sh).text((o[0], o[1] + shadow), txt, font=f, fill=200, stroke_width=stroke)
        sh = sh.filter(ImageFilter.GaussianBlur(shadow * .8))
        im.paste((0, 0, 0, 255), (0, 0), sh)
    if stroke:
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).text(o, txt, font=f, fill=255, stroke_width=stroke)
        im.paste(stroke_color + (255,), (0, 0), m)
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).text(o, txt, font=f, fill=255)
    if color == "chrome":
        im.paste(chrome_fill((w, h)), (0, 0), m)
    else:
        c = LIME if color == "lime" else TEXT if color == "white" else color
        im.paste(c + (255,), (0, 0), m)
    return im


@lru_cache(64)
def glow_sprite(r, color=LIME, alpha=90):
    s = int(r * 4)
    m = Image.new("L", (s // 4, s // 4), 0)          # блюр в 1/4 размера — быстро и без квадратных краёв
    q = r / 4
    ImageDraw.Draw(m).ellipse((s / 8 - q, s / 8 - q, s / 8 + q, s / 8 + q), fill=alpha)
    m = m.filter(ImageFilter.GaussianBlur(q * .5)).resize((s, s), Image.BILINEAR)
    im = Image.new("RGBA", (s, s), color + (0,))
    im.putalpha(m)
    return im


@lru_cache(32)
def ghost(name, size):
    im = Image.open(GHOSTS + name + ".png").convert("RGBA")
    bb = im.getbbox()
    im = im.crop(bb)
    k = size / max(im.size)
    return im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)


_SC: dict = {}


def _scaled(sprite, q):
    # ключ по id + проверка, что это тот же объект: иначе динамические спрайты (новые каждый кадр)
    # получали чужую картинку из кеша, когда Python переиспользовал id.
    key = (id(sprite), q)
    hit = _SC.get(key)
    if hit is not None and hit[0] is sprite:
        return hit[1]
    if len(_SC) > 80:
        _SC.clear()
    s = q / 100
    sp = sprite.resize((max(1, int(sprite.width * s)), max(1, int(sprite.height * s))), Image.BILINEAR)
    _SC[key] = (sprite, sp)
    return sp


def put(fr, sprite, cx, cy, scale=1.0, alpha=1.0, anchor="c"):
    """Положить спрайт центром (или левым краем anchor='l') в (cx, cy) с масштабом и прозрачностью."""
    if alpha <= 0.01 or scale <= 0.01:
        return
    q = int(round(scale * 100))
    sp = sprite if q == 100 else _scaled(sprite, q)
    x = int(cx - (sp.width / 2 if anchor == "c" else 0)); y = int(cy - sp.height / 2)
    if alpha < .99:
        a = sp.getchannel("A").point(lambda v: int(v * alpha))
        fr.paste(sp, (x, y), a)
    else:
        fr.paste(sp, (x, y), sp)


def rrect(size, r, fill, outline=None, width=0):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=r, fill=fill, outline=outline,
                                         width=width)
    return im


# ── фон ──────────────────────────────────────────────────────────────────
@lru_cache(4)
def background(glow_xy=(780, 620)):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for x in range(18, W, 36):
        for y in range(18, H, 36):
            d.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(30, 33, 35))
    g = glow_sprite(420, LIME, 34)
    im.paste(g, (glow_xy[0] - g.width // 2, glow_xy[1] - g.height // 2), g)
    # виньетка
    v = Image.new("L", (W // 8, H // 8), 0)
    ImageDraw.Draw(v).ellipse((-W // 16, -H // 32, W // 8 + W // 16, H // 8 + H // 32), fill=255)
    v = v.filter(ImageFilter.GaussianBlur(18)).resize((W, H))
    return Image.composite(im, Image.new("RGB", (W, H), (0, 0, 0)), v)


# ── фирменные элементы ───────────────────────────────────────────────────
def eyebrow_sprite(txt, size=30):
    f = LBL(size)
    tw = int(f.getlength(txt))
    w, h = tw + 74, int(size * 1.9)
    im = rrect((w, h), h // 2, (17, 19, 20, 230), LINE, 3)
    d = ImageDraw.Draw(im)
    d.ellipse((24, h / 2 - 7, 38, h / 2 + 7), fill=LIME)
    d.text((50, h / 2), txt, font=f, fill=MUTED, anchor="lm")
    return im


def pill_sprite(txt, size=34, solid=True):
    f = LBL(size)
    tw = int(f.getlength(txt))
    w, h = tw + 80, int(size * 2.2)
    if solid:
        im = rrect((w, h), h // 2, LIME + (255,))
        ImageDraw.Draw(im).text((w / 2, h / 2), txt, font=f, fill=INK, anchor="mm")
    else:
        im = rrect((w, h), h // 2, SURF + (255,), LINE, 3)
        ImageDraw.Draw(im).text((w / 2, h / 2), txt, font=f, fill=TEXT, anchor="mm")
    return im


# ── субтитры ─────────────────────────────────────────────────────────────
SUB_FONT = "unbounded_bold.ttf"
SUB_STYLE = "brand"   # "brand" | "tiktok"


@lru_cache(48)
def subtitle_sprite(txt, size=84):
    """Субтитр фирменным шрифтом: белый, толстая чёрная обводка, *слово* — лаймом. Перенос по ширине 900."""
    f = font(SUB_FONT, size)
    words = []
    for w_ in txt.split():
        hl = w_.startswith("*") or w_.endswith("*")
        words.append((w_.strip("*"), hl))
    lines, cur, cw = [], [], 0
    space = f.getlength(" ")
    for w_, hl in words:
        ww = f.getlength(w_)
        if cur and cw + space + ww > 900:
            lines.append(cur); cur, cw = [], 0
        cur.append((w_, hl)); cw += (space if cw else 0) + ww
    if cur: lines.append(cur)
    if SUB_STYLE == "brand":   # фирменно (14.11): хромовый Unbounded, лаймовый акцент, тонкая обводка + мягкая тень
        stroke, shadow, scol = max(3, size // 26), 10, (8, 9, 10)
    else:                      # «как в TikTok»: белый с толстой чёрной обводкой
        stroke, shadow, scol = max(6, size // 10), 4, (0, 0, 0)
    lh = int(size * 1.22)
    sprites = []
    for ln in lines:
        parts = [text_sprite(w_, SUB_FONT, size, "lime" if hl else ("chrome" if SUB_STYLE == "brand" else "white"),
                             stroke, scol, shadow) for w_, hl in ln]
        gap = int(space) - 2 * (stroke + shadow + 8)
        w = sum(p.width for p in parts) + gap * (len(parts) - 1)
        row = Image.new("RGBA", (max(1, w), max(p.height for p in parts)), (0, 0, 0, 0))
        x = 0
        for p in parts:
            row.paste(p, (x, (row.height - p.height) // 2), p); x += p.width + gap
        sprites.append(row)
    w = max(s.width for s in sprites); h = lh * (len(sprites) - 1) + sprites[-1].height
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for i, s in enumerate(sprites):
        im.paste(s, ((w - s.width) // 2, i * lh), s)
    return im


def subtitles(cues, y=1330, size=84):
    """cues: [(start, end, 'текст с *акцентом*')]. Поп-анимация 85→100% за 90 мс, как в «Reed объясняет»."""
    def draw(fr, t, lt, k):
        for a, b, txt in cues:
            if a <= t < b:
                sp = subtitle_sprite(txt, size)
                p = seg(t, a, a + .09)
                sc = lerp(.85, 1.0, ease_out(p))
                al = min(1.0, (b - t) / .06)
                put(fr, sp, W / 2, y, sc, al)
    return draw


# ── таймлайн и рендер ────────────────────────────────────────────────────
class Layer:
    def __init__(self, start, end, draw):
        self.start, self.end, self.draw = start, end, draw


class Video:
    def __init__(self, duration, bg=None):
        self.duration = duration
        self.layers: list[Layer] = []
        self.sfx: list[tuple] = []     # (time, name, gain)
        self.music: list[tuple] = []   # (name, start, end, gain, fade)
        self.bg = bg or background()
        self.shake: list[tuple] = []   # (start, end, amplitude)
        self.flashes: list[tuple] = [] # (time, dur, color)

    def add(self, start, end, draw):
        self.layers.append(Layer(start, end, draw)); return self

    def at(self, t, name, gain=1.0):
        self.sfx.append((t, name, gain)); return self

    def bed(self, name, start, end, gain=.35, fade=.6):
        self.music.append((name, start, end, gain, fade)); return self

    def frame(self, t):
        fr = self.bg.copy()
        for L in self.layers:
            if L.start <= t < L.end:
                lt = t - L.start
                L.draw(fr, t, lt, lt / max(1e-6, L.end - L.start))
        for a, d, col in self.flashes:
            if a <= t < a + d:
                k = 1 - (t - a) / d
                fr = Image.blend(fr, Image.new("RGB", (W, H), col), .55 * k)
        for a, b, amp in self.shake:
            if a <= t < b:
                k = 1 - (t - a) / (b - a)
                dx = int(math.sin(t * 90) * amp * k); dy = int(math.cos(t * 70) * amp * k * .6)
                fr = ImageChops.offset(fr, dx, dy)
        return fr

    def _audio_args(self, out_wav):
        ins, filt, labels = [], [], []
        idx = 0
        for name, a, b, g, fade in self.music:
            ins += ["-stream_loop", "-1", "-i", SFX + name + ".wav"]
            d = b - a
            filt.append(f"[{idx}:a]atrim=0:{d:.3f},asetpts=PTS-STARTPTS,afade=t=in:d={fade}:st=0,"
                        f"afade=t=out:d={fade}:st={max(0, d - fade):.3f},volume={g},adelay={int(a * 1000)}:all=1[m{idx}]")
            labels.append(f"[m{idx}]"); idx += 1
        for tt, name, g in self.sfx:
            ins += ["-i", SFX + name + ".wav"]
            filt.append(f"[{idx}:a]volume={g},adelay={int(tt * 1000)}:all=1[s{idx}]")
            labels.append(f"[s{idx}]"); idx += 1
        filt.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
                    f"atrim=0:{self.duration:.3f},alimiter=limit=0.95,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
        return ["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(filt), "-map", "[a]",
                "-ac", "2", out_wav]

    def render(self, out_mp4, preview=False, frames_dir=None):
        """preview=True — 540×960 15 fps для быстрой проверки. frames_dir — сохранить кадры раз в 5 с."""
        os.makedirs(os.path.dirname(out_mp4) or ".", exist_ok=True)
        # Покусочный рендер (render_chunked.py): REED_INFO — напечатать число кадров; REED_AUDIO_ONLY — только звук
        # в out_mp4 (wav); REED_RANGE=a:b — только кадры [a, b) без звука. Каждый кусок в свежем процессе — память не копится.
        if os.environ.get("REED_INFO"):
            print(int(self.duration * FPS)); return None
        if os.environ.get("REED_AUDIO_ONLY"):
            if self.music or self.sfx:
                subprocess.run(self._audio_args(out_mp4), check=True)
            return out_mp4
        rng = os.environ.get("REED_RANGE")
        wav = out_mp4 + ".audio.wav"
        if (self.music or self.sfx) and not rng:
            subprocess.run(self._audio_args(wav), check=True)
        fps = 15 if preview else FPS
        size = (540, 960) if preview else (W, H)
        enc = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
               "-r", str(fps), "-i", "-"]
        if os.path.exists(wav):
            enc += ["-i", wav, "-c:a", "aac", "-b:a", "192k"]
        enc += ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-threads", "1", "-x264-params", "rc-lookahead=10:sync-lookahead=0:threads=1",
                "-movflags", "+faststart", "-shortest", out_mp4]
        p = subprocess.Popen(enc, stdin=subprocess.PIPE)
        n = int(self.duration * fps); t0 = time.time()
        fa, fb = (int(x) for x in rng.split(":")) if rng else (0, n)
        for i in range(fa, min(fb, n)):
            t = i / fps
            fr = self.frame(t)
            if frames_dir and not rng and i % (fps * 5) == 0:
                os.makedirs(frames_dir, exist_ok=True); fr.save(f"{frames_dir}/f{int(t):02d}.jpg", quality=85)
            if preview:
                fr = fr.resize(size, Image.BILINEAR)
            p.stdin.write(fr.tobytes())
            if i % 45 == 0:
                trim_caches()
            if i % (fps * 5) == 0:
                print(f"  кадр {i}/{n}  {time.time() - t0:.0f} с", file=sys.stderr, flush=True)
        p.stdin.close(); p.wait()
        if os.path.exists(wav): os.remove(wav)
        print(f"готово: {out_mp4} за {time.time() - t0:.0f} с", file=sys.stderr)
        return out_mp4
