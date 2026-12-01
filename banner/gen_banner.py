"""Плашка из сгенерированного клипа (Flow/Veo на зелёном фоне) → наш формат.

  python banner/gen_banner.py gen/clip.mp4 voice/voice_B.mp3 out/ NAME [--skip 4.72:5.22] [--voice-at 0.9]

Что делает:
- убирает зелёный фон (chromakey, мягко — призрак лаймовый, сильнее нельзя);
- вырезает кусок брака (--skip a:b — например, случайный курсор);
- находит рамку плашки по всем кадрам, масштабирует до ширины BANNER_W и ставит по центру безопасной зоны 1080×1920;
- держит плашку, пока идёт голос, в конце — исчезновение «поп» (кодом);
- звук: эффекты клипа тише + озвучка с VOICE_AT.
Выход как у banner.py: NAME.webm/.mov (альфа), NAME_green.mp4, NAME_audio.wav.
"""
import argparse, math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import banner as B  # noqa  (шрифты/движок, prep_voice, probe_dur)
from PIL import Image, ImageChops

W, H, FPS = 1080, 1920, 30
BANNER_W = 1000                  # как в примерах: почти во всю ширину кадра
CX, CY = 540, 860
KEY = "0x15DE17:0.10:0.06"       # цвет зелёного у Veo + мягкость; 0.14 уже ест призрака
EXIT = 0.32


def ease_in(k): k = max(0, min(1, k)); return k ** 3


def read_keyed(src, sw, sh):
    """Кадры клипа 30 fps в RGBA с вырезанным зелёным (генератор — в память не копим)."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-vf", f"fps={FPS},chromakey={KEY},format=rgba",
                          "-f", "rawvideo", "-pix_fmt", "rgba", "-"], stdout=subprocess.PIPE)
    n = sw * sh * 4
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        yield Image.frombytes("RGBA", (sw, sh), b)
    p.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clip"); ap.add_argument("voice"); ap.add_argument("outdir"); ap.add_argument("name")
    ap.add_argument("--skip", default=""); ap.add_argument("--voice-at", type=float, default=0.9)
    ap.add_argument("--fx-gain", type=float, default=0.45)
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    base = os.path.join(a.outdir, a.name)

    sw, sh = (int(x) for x in subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0",
         a.clip], capture_output=True, text=True).stdout.strip().split(","))
    # проход 1: рамка плашки по устоявшимся кадрам (после 4 с): максимум альфы, затем столбцы/строки,
    # где непрозрачных пикселей больше порога — так пылинки и шум ключа по краям не раздувают рамку
    acc, nfr = None, 0
    for f in read_keyed(a.clip, sw, sh):
        if nfr >= int(4.0 * FPS) and nfr % 3 == 0:
            m = f.getchannel("A").point(lambda v: 255 if v > 160 else 0)
            acc = m if acc is None else ImageChops.lighter(acc, m)
        nfr += 1
    small = acc.resize((sw // 4, sh // 4), Image.BOX).point(lambda v: 255 if v > 128 else 0)
    px = small.load(); w4, h4 = small.size
    cols = [x for x in range(w4) if sum(1 for y in range(h4) if px[x, y]) >= 6]
    rows = [y for y in range(h4) if sum(1 for x in range(w4) if px[x, y]) >= 6]
    box = (cols[0] * 4, rows[0] * 4, cols[-1] * 4 + 4, rows[-1] * 4 + 4)
    src_len = nfr / FPS
    s0, s1 = (float(x) for x in a.skip.split(":")) if a.skip else (1e9, 1e9)

    def src_t(t):                   # время ролика → время клипа (с вырезанным браком)
        return t if t < s0 else t + (s1 - s0)

    # озвучка
    vw = base + ".voice.wav"
    vd = B.prep_voice(a.voice, vw)
    hold_end = a.voice_at + vd + 0.15
    dur = round(hold_end + EXIT, 2)
    if src_t(hold_end) > src_len:
        print(f"ВНИМАНИЕ: клип короче нужного ({src_len:.2f} с), последний кадр держится", file=sys.stderr)
    print(f"клип {src_len:.2f} с, голос {vd:.2f} с → плашка {dur:.2f} с", file=sys.stderr)

    pad = 24
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(sw, box[2] + pad), min(sh, box[3] + pad))
    sc = BANNER_W / (box[2] - box[0])
    bw, bh = BANNER_W, int((box[3] - box[1]) * sc)
    print(f"рамка {box} → {bw}×{bh} в кадре", file=sys.stderr)
    # проход 2: вырезаем и уменьшаем каждый кадр (≈1000×400 — в память влезает)
    frames = [f.crop(box).resize((bw, bh), Image.LANCZOS) for f in read_keyed(a.clip, sw, sh)]

    # звук: эффекты клипа (со сдвигом из-за вырезки) + голос
    fx = base + ".fx.wav"
    flt = (f"atrim=0:{s0},asetpts=PTS-STARTPTS[x0];[0:a]atrim={s1},asetpts=PTS-STARTPTS[x1];[x0][x1]concat=n=2:v=0:a=1"
           if a.skip else "anull")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.clip, "-filter_complex",
                    f"[0:a]{flt},aresample=48000,aformat=channel_layouts=stereo[a]", "-map", "[a]", fx], check=True)
    wav = base + "_audio.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", fx, "-i", vw, "-filter_complex",
                    f"[0:a]volume={a.fx_gain}[f];[1:a]adelay={int(a.voice_at * 1000)}:all=1[v];"
                    f"[f][v]amix=inputs=2:duration=longest:normalize=0,apad,atrim=0:{dur:.2f},"
                    f"afade=t=out:st={dur - .15:.2f}:d=0.15,alimiter=limit=0.95[a]",
                    "-map", "[a]", "-ac", "2", "-c:a", "pcm_s16le", wav], check=True)
    os.remove(fx); os.remove(vw)

    enc = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", wav,
           "-filter_complex", f"[0:v]split=3[a][b][c];color=0x00ff00:s={W}x{H}:r={FPS}:d={dur:.2f}[g];"
                              f"[g][c]overlay=shortest=1,format=yuv420p[gv]",
           "-map", "[a]", "-map", "1:a", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "24",
           "-row-mt", "1", "-auto-alt-ref", "0", "-c:a", "libopus", "-b:a", "160k", base + ".webm",
           "-map", "[b]", "-map", "1:a", "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
           "-c:a", "pcm_s16le", base + ".mov",
           "-map", "[gv]", "-map", "1:a", "-c:v", "libx264", "-crf", "16", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", base + "_green.mp4"]
    p = subprocess.Popen(enc, stdin=subprocess.PIPE)
    for i in range(int(round(dur * FPS))):
        t = i / FPS
        k = 0.0
        if t > hold_end:            # исчезновение: чуть раздувается и схлопывается
            k = (t - hold_end) / EXIT
        ti = min(len(frames) - 1, int(round(src_t(min(t, hold_end)) * FPS)))
        sp = frames[ti]
        s = (1 + 0.08 * math.sin(min(1, k * 2.2) * math.pi)) * (1 - ease_in(k)) if k else 1.0
        cv = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if s > 0.02:
            spx = sp if s == 1.0 else sp.resize((max(1, int(bw * s)), max(1, int(bh * s))), Image.BILINEAR)
            cv.alpha_composite(spx, (int(CX - spx.width / 2), int(CY - spx.height / 2)))
        p.stdin.write(cv.tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg упал")
    print("готово:", base, f"{dur:.2f} с", file=sys.stderr)


if __name__ == "__main__":
    main()
