"""Рекламная плашка Reed VPN для роликов: ~3,6 с, по центру кадра, анимированная, с прозрачным фоном.

Три варианта:
  1 — «Призрак-курьер»: призрак влетает и тащит карточку, строки с галочками, уносит её вправо.
  2 — «Уведомление»: пуш падает сверху, раскрывается в карточку, сигнал LTE заполняется, схлопывается.
  3 — «Глитч»: карточка собирается из помех, текст печатается как в терминале, призрак пролетает сквозь.

Озвучка одна на все варианты: файл передаётся в render, тишина по краям срезается, голос стартует с 0,3 с;
если речь длиннее — плашка сама удлиняется (пауза с покачиванием перед уходом).

  python banner/banner.py sheet V out.jpg          — лист из 8 кадров на тёмном фоне
  python banner/banner.py frame V T out.png        — один кадр (RGBA)
  python banner/banner.py render V outdir/ [voice.mp3 _A] — banner_vV_A.webm/.mov (альфа) + _green.mp4 + audio.wav
"""
import glob, math, os, random, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
os.environ.setdefault("REED_CONTENT_ROOT", REPO)
sys.path.insert(0, REPO)
from engine import *  # noqa
from PIL import Image, ImageDraw, ImageFilter

BASE = 3.6                         # длина анимации без удлинения
HOLD = 2.9                         # с этой секунды плашка «стоит», пока говорит голос
DUR = BASE                         # итоговая длина (удлиняется под озвучку)
RT = 0.0                           # реальное время кадра — для покачиваний во время паузы
VOICE_AT = 0.3
CX, CY = 540, 860                  # центр безопасной зоны TikTok (x 80..940, y 240..1480)
CW, CH = 800, 520                  # размер карточки
MONO = "jetbrains_mono_medium.ttf"

TITLE = "Reed"
LINES = ["Своё приложение", "LTE-серверы"]
CTA = "Ссылка в профиле"


# ── альфа-композиция (paste с маской портит альфу прозрачного холста) ─────────
def comp(dst, sp, cx, cy, scale=1.0, alpha=1.0, anchor="c"):
    if alpha <= 0.01 or scale <= 0.01:
        return
    if abs(scale - 1) > .005:
        sp = sp.resize((max(1, int(sp.width * scale)), max(1, int(sp.height * scale))), Image.BILINEAR)
    if alpha < .995:
        sp = sp.copy(); a = sp.getchannel("A").point(lambda v: int(v * alpha)); sp.putalpha(a)
    x = int(round(cx - (sp.width / 2 if anchor == "c" else 0))); y = int(round(cy - sp.height / 2))
    l, t = max(0, -x), max(0, -y)
    r, b = min(sp.width, dst.width - x), min(sp.height, dst.height - y)
    if r <= l or b <= t:
        return
    dst.alpha_composite(sp.crop((l, t, r, b)), (x + l, y + t))


def canvas():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


# ── элементы ─────────────────────────────────────────────────────────────
_cache = {}


def cached(key, fn):
    if key not in _cache:
        _cache[key] = fn()
    return _cache[key]


def card_bg(w, h, r=46, style="dark"):
    def mk():
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=(14, 16, 17, 246), outline=(70, 86, 40), width=3)
        # лаймовый отсвет сверху
        g = Image.new("L", (w, h), 0)
        ImageDraw.Draw(g).ellipse((w * .1, -h * .55, w * .9, h * .35), fill=60)
        g = g.filter(ImageFilter.GaussianBlur(50))
        mask = Image.new("L", (w, h), 0); ImageDraw.Draw(mask).rounded_rectangle((3, 3, w - 4, h - 4), radius=r - 3, fill=255)
        g = Image.composite(g, Image.new("L", (w, h), 0), mask)
        lay = Image.new("RGBA", (w, h), LIME + (0,)); lay.putalpha(g)
        im.alpha_composite(lay)
        if style == "term":
            d = ImageDraw.Draw(im)
            for i, c in enumerate([(255, 95, 87), (254, 188, 46), LIME]):
                d.ellipse((34 + i * 34, 28, 54 + i * 34, 48), fill=c)
        return im
    return cached(("card", w, h, r, style), mk)


def title_sprite():
    def mk():
        a = text_sprite(TITLE, "unbounded_bold.ttf", 96, "chrome", 0, (0, 0, 0), 6)
        b = pill_sprite("VPN", 44)
        im = Image.new("RGBA", (a.width + 18 + b.width, max(a.height, b.height)), (0, 0, 0, 0))
        im.alpha_composite(a, (0, (im.height - a.height) // 2))
        im.alpha_composite(b, (a.width + 18, (im.height - b.height) // 2 + 6))
        return im
    return cached("title", mk)


def check_sprite(sz=56):
    def mk():
        im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.ellipse((0, 0, sz - 1, sz - 1), fill=LIME)
        d.line([(sz * .27, sz * .52), (sz * .44, sz * .68), (sz * .74, sz * .34)], fill=INK, width=max(4, sz // 9), joint="curve")
        return im
    return cached(("check", sz), mk)


def line_sprite(txt):
    def mk():
        c = check_sprite()
        tx = text_sprite(txt, "golos_semibold.ttf", 54, "white")
        im = Image.new("RGBA", (c.width + 22 + tx.width, max(c.height, tx.height)), (0, 0, 0, 0))
        im.alpha_composite(c, (0, (im.height - c.height) // 2))
        im.alpha_composite(tx, (c.width + 22 - 8, (im.height - tx.height) // 2 - 2))
        return im
    return cached(("line", txt), mk)


def cta_sprite():
    def mk():
        f = LBL(36); tw = int(f.getlength(CTA))
        h = 88; w = tw + 80 + 56
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=LIME)
        d.text((40, h / 2), CTA, font=f, fill=INK, anchor="lm")
        return im
    return cached("cta", mk)


def arrow_sprite():
    def mk():
        im = Image.new("RGBA", (40, 48), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.polygon([(20, 0), (40, 22), (27, 22), (27, 48), (13, 48), (13, 22), (0, 22)], fill=INK)
        return im
    return cached("arrow", mk)


def cta_draw(dst, cx, cy, t, t0, alpha=1.0):
    """CTA-кнопка: поп в t0, стрелка подпрыгивает."""
    k = seg(t, t0, t0 + .3)
    if k <= 0:
        return
    sp = cta_sprite()
    sc = back_out(k, 2.4)
    comp(dst, sp, cx, cy, sc, alpha * min(1, k * 3))
    bounce = abs(math.sin((RT - t0) * 7)) * 10 if t > t0 + .3 else 0
    comp(dst, arrow_sprite(), cx + sp.width * sc / 2 - 52 * sc, cy - bounce, sc, alpha * min(1, k * 3))


def ghost_sp(size=230):
    return ghost("ghost_welcome", size)


def ghost_draw(dst, x, y, t, size=230, alpha=1.0, tilt=0.0, flip=False):
    sp = ghost_sp(size)
    key = ("gr", size, int(round(tilt)), flip)
    if key not in _cache:
        s = sp.transpose(Image.FLIP_LEFT_RIGHT) if flip else sp
        _cache[key] = s.rotate(tilt, resample=Image.BICUBIC, expand=True) if int(round(tilt)) else s
    g = glow_sprite(int(size * .55), LIME, 70)
    comp(dst, g, x, y, 1, alpha * .8)
    comp(dst, _cache[key], x, y + math.sin(RT * 6) * 8, 1, alpha)


# ── вариант 1: «Призрак-курьер» ───────────────────────────────────────────
def v1(t):
    fr = canvas()
    exit_k = ease_in(seg(t, 3.05, 3.55))
    dx = exit_k * 1100
    # карточка: вылетает за призраком из левого края и пружинит в центр
    k = seg(t, .12, .55)
    if k > 0:
        cx = lerp(250, CX, ease_out(k)) + dx
        sc = lerp(.35, 1, back_out(k, 1.6))
        card = card_bg(CW, CH).copy()
        # содержимое
        tk = seg(t, .45, .75)
        comp(card, title_sprite(), CW / 2, 92 + (1 - ease_out(tk)) * 30, 1, tk)
        for i, (txt, t0) in enumerate(zip(LINES, (.95, 1.45))):
            lk = seg(t, t0, t0 + .28)
            if lk > 0:
                comp(card, line_sprite(txt), 70, 218 + i * 86, back_out(lk, 2) if lk < 1 else 1, min(1, lk * 3), "l")
        cta_draw(card, CW / 2, CH - 92, t, 2.1)
        comp(fr, glow_sprite(330, LIME, 40), cx, CY, sc, k * (1 - exit_k))
        comp(fr, card, cx, CY, sc, min(1, k * 2.5) * (1 - seg(t, 3.45, 3.6)))
    # призрак: влетает слева, садится на левый верхний угол, машет, утаскивает карточку вправо
    gk = ease_out(seg(t, 0, .5))
    gx = lerp(-260, CX - CW / 2 + 40, gk) + exit_k * 1250
    gy = lerp(CY - 40, CY - CH / 2 - 50, gk)
    tilt = 8 * math.sin(RT * 9) if .5 < t < 3.0 else (-14 if t >= 3.0 else 12 * (1 - gk))
    ghost_draw(fr, gx, gy, t, 280, 1 - seg(t, 3.45, 3.6), tilt)
    return fr


V1_SFX = [(0, "whoosh", .8), (.3, "pop", .9), (.95, "tick", .7), (1.45, "tick", .7), (2.1, "select", .8), (3.05, "whoosh", .8)]


# ── вариант 2: «Уведомление» ─────────────────────────────────────────────
NW, NH = 840, 150


def notif_header():
    def mk():
        im = Image.new("RGBA", (NW, NH), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        ic = 96
        icon = Image.new("RGBA", (ic, ic), (0, 0, 0, 0))
        ImageDraw.Draw(icon).rounded_rectangle((0, 0, ic - 1, ic - 1), radius=26, fill=(10, 12, 8), outline=LIME, width=3)
        g = ghost("ghost_welcome", 74); icon.alpha_composite(g, ((ic - g.width) // 2, (ic - g.height) // 2 + 2))
        im.alpha_composite(icon, (30, (NH - ic) // 2))
        d.text((150, 50), "Reed", font=BOLD(50), fill=TEXT, anchor="lm")
        d.ellipse((152, 94, 170, 112), fill=LIME)
        d.text((182, 103), "Подключено", font=BODY(40), fill=MUTED, anchor="lm")
        d.text((NW - 36, 50), "сейчас", font=BODY(34), fill=MUTED, anchor="rm")
        return im
    return cached("nhead", mk)


def lte_sprite(n_fill, part):
    """Индикатор сигнала: «LTE» + 4 столбика, заполнено n_fill (+part от следующего)."""
    im = Image.new("RGBA", (260, 90), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.text((0, 45), "LTE", font=H1(46), fill=TEXT, anchor="lm")
    for i in range(4):
        x = 130 + i * 32; h = 26 + i * 18; y1 = 80; y0 = y1 - h
        d.rounded_rectangle((x, y0, x + 22, y1), radius=6, fill=(48, 54, 58))
        f = 1 if i < n_fill else (part if i == n_fill else 0)
        if f > 0:
            d.rounded_rectangle((x, y1 - h * f, x + 22, y1), radius=6, fill=LIME)
    return im


def v2(t):
    fr = canvas()
    # высота: 150 → 560 (0.75–1.1), обратно (3.0–3.3)
    hk = ease_io(seg(t, .75, 1.1)) * (1 - ease_io(seg(t, 3.0, 3.3)))
    h = int(lerp(NH, 560, hk))
    drop = ease_out(seg(t, 0, .4))
    lift = ease_in(seg(t, 3.3, 3.6))
    cy = lerp(-120, CY, drop) - lift * 1100
    alpha = min(1, drop * 2) * (1 - seg(t, 3.45, 3.6))
    # призрак выглядывает из-за верхнего правого края (рисуется ДО карточки)
    pk = ease_out(seg(t, 1.3, 1.6)) * (1 - ease_in(seg(t, 2.85, 3.05)))
    if pk > 0:
        ghost_draw(fr, CX + NW / 2 - 130, cy - h / 2 + 70 - pk * 120, t, 230, alpha, -10 + 6 * math.sin(RT * 8))
    card = card_bg(NW, max(h, NH), 40).copy() if h != NH else card_bg(NW, NH, 40).copy()
    comp(card, notif_header(), NW / 2, NH / 2)
    ck = hk * (1 - seg(t, 2.95, 3.1)) if t < 3.1 else 0
    if ck > .02:
        inner = Image.new("RGBA", (NW, 560), (0, 0, 0, 0))
        d = ImageDraw.Draw(inner); d.line((36, NH, NW - 36, NH), fill=LINE, width=2)
        # сигнал заполняется по столбику с 1.1
        bt = (t - 1.1) / .13
        comp(inner, lte_sprite(int(clamp(bt, 0, 4)), clamp(bt - int(clamp(bt, 0, 4)), 0, 1)), 50, NH + 70, 1, seg(t, 1.0, 1.2), "l")
        for i, (txt, t0) in enumerate(zip(LINES, (1.5, 1.9))):
            lk = seg(t, t0, t0 + .28)
            if lk > 0:
                comp(inner, line_sprite(txt), 50 + (1 - ease_out(lk)) * 40, NH + 165 + i * 80, 1, lk, "l")
        cta_draw(inner, NW / 2, 560 - 70, t, 2.3)
        inner = inner.crop((0, 0, NW, h))
        comp(card, inner, NW / 2, h / 2, 1, ck)
    comp(fr, glow_sprite(320, LIME, 34), CX, cy, 1, alpha * hk)
    comp(fr, card, CX, cy, 1, alpha)
    return fr


V2_SFX = [(.05, "notify", .7), (.75, "whoosh", .45), (1.1, "blip", .35), (1.23, "blip", .35), (1.36, "blip", .35),
          (1.49, "blip", .4), (1.5, "tick", .6), (1.9, "tick", .6), (2.3, "select", .8), (3.3, "swipe", .8)]


# ── вариант 3: «Глитч» ───────────────────────────────────────────────────
def glitchify(sp, amt, seed, tint=True):
    """Режем спрайт на горизонтальные полосы и сдвигаем; часть полос красим в лайм."""
    rnd = random.Random(seed)
    out = Image.new("RGBA", (sp.width + 240, sp.height), (0, 0, 0, 0))
    y = 0
    while y < sp.height:
        hh = rnd.randint(8, 46)
        strip = sp.crop((0, y, sp.width, min(sp.height, y + hh)))
        off = int(rnd.uniform(-1, 1) * 120 * amt) if rnd.random() < .7 else 0
        if tint and rnd.random() < .25 * amt:
            col = Image.new("RGBA", strip.size, (LIME if rnd.random() < .6 else (255, 255, 255)) + (0,))
            col.putalpha(strip.getchannel("A").point(lambda v: int(v * .85)))
            strip = col
        out.alpha_composite(strip, (120 + off, y))
        y += hh
    if amt > .2:   # случайные лаймовые плашки-помехи
        d = ImageDraw.Draw(out)
        for _ in range(int(6 * amt)):
            x0 = rnd.randint(0, out.width - 60); y0 = rnd.randint(0, out.height - 10)
            d.rectangle((x0, y0, x0 + rnd.randint(40, 360), y0 + rnd.randint(4, 14)), fill=LIME + (int(200 * amt),))
    return out


def rgb_split(sp, off):
    if off < 1:
        return sp
    r = Image.new("RGBA", sp.size, (255, 40, 90, 0)); r.putalpha(sp.getchannel("A").point(lambda v: v * 6 // 10))
    c = Image.new("RGBA", sp.size, (0, 230, 255, 0)); c.putalpha(sp.getchannel("A").point(lambda v: v * 6 // 10))
    im = Image.new("RGBA", (sp.width + 2 * off, sp.height), (0, 0, 0, 0))
    im.alpha_composite(r, (0, 0)); im.alpha_composite(c, (2 * off, 0)); im.alpha_composite(sp, (off, 0))
    return im


def term_line(txt, n, cursor):
    f = font(MONO, 50)
    im = Image.new("RGBA", (CW - 100, 70), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.text((0, 35), ">", font=f, fill=LIME, anchor="lm")
    s = txt[:n]
    d.text((50, 35), s, font=f, fill=TEXT, anchor="lm")
    if cursor:
        x = 50 + f.getlength(s) + 4
        d.rectangle((x, 12, x + 26, 58), fill=LIME)
    return im


def v3(t):
    fr = canvas()
    card = card_bg(CW, CH, 30, "term").copy()
    sk = seg(t, .3, .7)
    comp(card, rgb_split(title_sprite(), int(18 * (1 - ease_out(sk)))), CW / 2, 140, 1, 1 if t > .3 else .7)
    for i, (txt, t0, t1) in enumerate(zip(LINES, (.8, 1.35), (1.25, 1.75))):
        if t >= t0:
            n = int(len(txt) * clamp((t - t0) / (t1 - t0)))
            last = (i == 1 and t < 2.4) or (i == 0 and t < 1.35)
            cur = last and (t < t1 or int(RT * 4) % 2 == 0)
            comp(card, term_line(txt.lower() if i == 0 else txt, n, cur), 60, 250 + i * 76, 1, 1, "l")
    cta_draw(card, CW / 2, CH - 78, t, 2.4)
    fi = int(t * 30)
    gin = 1 - ease_out(seg(t, 0, .38))
    gout = ease_in(seg(t, 3.15, 3.6))
    amt = max(gin, gout)
    # короткий «приступ» помех в середине
    if 1.95 < t < 2.05:
        amt = max(amt, .35)
    if amt > .01:
        g = glitchify(card, amt, fi * 31 + 7)
        comp(fr, g, CX, CY, 1, 1 - gout * .9 if t > 3.15 else min(1, .4 + seg(t, 0, .15)))
    else:
        comp(fr, glow_sprite(320, LIME, 30), CX, CY, 1, 1)
        comp(fr, card, CX, CY)
    # призрак пролетает сквозь карточку со следом
    pk = seg(t, 1.85, 2.45)
    if 0 < pk < 1:
        for j in range(6, -1, -1):
            kk = clamp(pk - j * .035)
            x = lerp(-200, W + 200, ease_io(kk))
            ghost_draw(fr, x, CY + 20 + math.sin(kk * 9) * 40, t, 210, .85 if j == 0 else .28 * (1 - j / 7), -12)
    return fr


V3_SFX = [(0, "glitch", .8), (.3, "blip_low", .5), (.8, "type", .55), (1.0, "type", .5), (1.35, "type", .55),
          (1.55, "type", .5), (1.85, "whoosh", .8), (1.95, "glitch", .35), (2.4, "select", .8), (3.15, "glitch", .7)]

VARIANTS = {1: (v1, V1_SFX), 2: (v2, V2_SFX), 3: (v3, V3_SFX)}


# ── звук и рендер ────────────────────────────────────────────────────────
def anim_t(rt):
    """Реальное время → время анимации: после HOLD плашка стоит лишние (DUR - BASE) секунд."""
    extra = DUR - BASE
    return rt if rt < HOLD else (HOLD if rt < HOLD + extra else rt - extra)


def frame(var, rt):
    global RT
    RT = rt
    return VARIANTS[var][0](anim_t(rt))


def probe_dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True).stdout.strip() or 0)


def prep_voice(src, out_wav):
    """Срезаем тишину в начале и в конце, возвращаем длину речи."""
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af",
                    f"aresample=48000,{trim},areverse,{trim},areverse,aformat=channel_layouts=stereo",
                    "-c:a", "pcm_s16le", out_wav], check=True)
    return probe_dur(out_wav)


def make_audio(var, out_wav, voice=None):
    global DUR
    sfx = VARIANTS[var][1]
    vw = None
    if voice:
        vw = out_wav + ".voice.wav"
        d = prep_voice(voice, vw)
        DUR = max(BASE, round(VOICE_AT + d + .45, 2))
        print(f"озвучка {d:.2f} с (без тишины) → плашка {DUR:.2f} с", file=sys.stderr)
    else:
        DUR = BASE
    extra = DUR - BASE
    k = .5 if vw else 1.0            # под голосом эффекты тише
    ins, filt, labels = [], [], []
    for i, (tt, name, g) in enumerate(sfx):
        tt = tt + extra if tt >= HOLD else tt
        ins += ["-i", SFX + name + ".wav"]
        filt.append(f"[{i}:a]volume={g * k:.3f},adelay={int(tt * 1000)}:all=1[s{i}]"); labels.append(f"[s{i}]")
    if vw:
        i = len(sfx); ins += ["-i", vw]
        filt.append(f"[{i}:a]volume=1.0,adelay={int(VOICE_AT * 1000)}:all=1[v]")
        labels.append("[v]")
    filt.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,apad,atrim=0:{DUR:.2f},"
                f"afade=t=out:st={DUR - .12:.2f}:d=0.12,alimiter=limit=0.95,aresample=48000[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(filt), "-map", "[a]",
                    "-ac", "2", "-c:a", "pcm_s16le", out_wav], check=True)
    if vw:
        os.remove(vw)


def render(var, outdir, voice=None, tag=""):
    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, f"banner_v{var}{tag}")
    wav = base + "_audio.wav"
    make_audio(var, wav, voice)
    enc = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", wav,
           "-filter_complex", f"[0:v]split=3[a][b][c];color=0x00ff00:s={W}x{H}:r={FPS}:d={DUR:.2f}[g];"
                              f"[g][c]overlay=shortest=1,format=yuv420p[gv]",
           "-map", "[a]", "-map", "1:a", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "26",
           "-row-mt", "1", "-auto-alt-ref", "0", "-c:a", "libopus", "-b:a", "160k", base + ".webm",
           "-map", "[b]", "-map", "1:a", "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
           "-c:a", "pcm_s16le", base + ".mov",
           "-map", "[gv]", "-map", "1:a", "-c:v", "libx264", "-crf", "16", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", base + "_green.mp4"]
    p = subprocess.Popen(enc, stdin=subprocess.PIPE)
    for i in range(int(round(DUR * FPS))):
        p.stdin.write(frame(var, i / FPS).tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg упал")
    print("готово:", base, f"{DUR:.2f} с", file=sys.stderr)


SHEET_T = [.15, .4, .8, 1.3, 1.8, 2.3, 2.9, 3.35]


def sheet(var, out, ts=SHEET_T):
    fn = VARIANTS[var][0]
    bg = background().convert("RGBA")
    cols = 4; rows = math.ceil(len(ts) / cols)
    sh = Image.new("RGB", (cols * 360, rows * 680), (0, 0, 0))
    d = ImageDraw.Draw(sh)
    for i, tt in enumerate(ts):
        f = bg.copy(); f.alpha_composite(frame(var, tt))
        x, y = (i % cols) * 360, (i // cols) * 680
        sh.paste(f.convert("RGB").resize((360, 640), Image.LANCZOS), (x, y))
        d.text((x + 10, y + 648), f"v{var}  t={tt:.2f}", font=BODY(24), fill=(200, 200, 200))
    sh.save(out, quality=88)


if __name__ == "__main__":
    cmd, var = sys.argv[1], int(sys.argv[2])
    if cmd == "sheet":
        sheet(var, sys.argv[3])
    elif cmd == "frame":
        frame(var, float(sys.argv[3])).save(sys.argv[4])
    elif cmd == "render":   # render V outdir [voice.mp3 TAG]
        render(var, sys.argv[3], *(sys.argv[4:6]))
