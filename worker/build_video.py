#!/usr/bin/env python3
"""scenes.json -> mp4 (portrait reel 720x1280). Usage: build_video.py scenes.json out.mp4

scenes.json:
{
  "voice": "ar-EG-SalmaNeural",        # or ar-EG-ShakirNeural (male)
  "title": "عنوان يظهر في كارت البداية",  # optional title card
  "scenes": [
    {"text": "جملة المشهد", "kicker": "كلمة صغيرة فوق النص (اختياري)", "image": "optional.jpg"}
  ]
}

Free-tier pipeline: edge-tts narration + PIL-designed frames + ffmpeg motion.
Design: gradient + bokeh + vignette backgrounds, accent scrim card, Kufi title card,
brand end card, rotating pan/zoom motion, xfade transitions, loudnorm audio.
"""
import asyncio, json, math, os, random, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import edge_tts

W, H = 720, 1280
FPS = 25
XFADE = 0.5  # transition seconds between scenes
FONT_DIR = "/usr/share/fonts/truetype/noto"
def font_path(name):
    p = os.path.join(FONT_DIR, name)
    if os.path.exists(p): return p
    return next(os.path.join(r, f) for r, _, fs in os.walk("/usr/share/fonts") for f in fs if "Arabic" in f and f.endswith(".ttf"))
F_TITLE = font_path("NotoKufiArabic-Black.ttf")
F_BODY = font_path("NotoSansArabic-Bold.ttf")
F_KICKER = font_path("NotoSansArabicUI-Regular.ttf")
F_LATIN = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
if not os.path.exists(F_LATIN):
    F_LATIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

PALETTES = [
    ((16, 20, 44), (88, 72, 214), (168, 150, 255)),   # indigo night
    ((8, 38, 56), (0, 160, 130), (150, 235, 210)),    # teal sea
    ((48, 18, 38), (214, 78, 130), (255, 170, 200)),  # magenta dusk
    ((42, 30, 8), (212, 150, 40), (255, 214, 130)),   # amber
    ((14, 34, 20), (60, 160, 90), (170, 230, 180)),   # green
]

def wrap(draw, text, font, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font, direction="rtl", language="ar") <= maxw:
            cur = t
        else:
            if cur: lines.append(cur)
            cur = w
    if cur: lines.append(cur)
    return lines

def gradient_bg(a, b):
    im = Image.new("RGB", (W, H)); px = im.load()
    for y in range(H):
        t = y / H
        c = tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))
        for x in range(W): px[x, y] = c
    return im

def bokeh(im, accent, seed):
    rnd = random.Random(seed)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    for _ in range(9):
        r = rnd.randint(60, 200)
        x = rnd.randint(-r, W); y = rnd.randint(-r, H)
        alpha = rnd.randint(14, 38)
        d.ellipse((x, y, x + 2 * r, y + 2 * r), fill=accent + (alpha,))
    ov = ov.filter(ImageFilter.GaussianBlur(60))
    return Image.alpha_composite(im.convert("RGBA"), ov)

def vignette(im):
    m = Image.new("L", (W, H), 0); d = ImageDraw.Draw(m)
    d.ellipse((-W * 0.35, -H * 0.2, W * 1.35, H * 1.2), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(120))
    black = Image.new("RGBA", (W, H), (0, 0, 0, 110))
    return Image.composite(im, Image.alpha_composite(im, black), m)

def shadowed(d, xy, text, font, fill, **kw):
    x, y = xy
    d.text((x + 2, y + 3), text, font=font, fill=(0, 0, 0, 200), **kw)
    d.text((x, y), text, font=font, fill=fill, **kw)

def scene_frame(text, kicker, idx, path, image=None):
    a, b, accent = PALETTES[idx % len(PALETTES)]
    if image and os.path.exists(image):
        im = Image.open(image).convert("RGB")
        r = max(W / im.width, H / im.height)
        im = im.resize((int(im.width * r) + 1, int(im.height * r) + 1))
        im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
        im = Image.alpha_composite(im.convert("RGBA"), Image.new("RGBA", (W, H), (0, 0, 0, 70)))
    else:
        im = vignette(bokeh(gradient_bg(a, b), accent, seed=idx * 7 + 1))
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    body = ImageFont.truetype(F_BODY, 48)
    lines = wrap(d, text, body, W - 140)
    lh, pad = 76, 34
    total = lh * len(lines)
    kicker_h = 44 if kicker else 0
    y0 = H - 130 - total - pad * 2 - kicker_h
    d.rounded_rectangle((36, y0, W - 36, y0 + total + pad * 2 + kicker_h), 26, fill=(10, 10, 18, 165))
    d.rounded_rectangle((W - 46, y0 + 22, W - 36, y0 + total + pad * 2 + kicker_h - 22), 5, fill=accent + (255,))
    ty = y0 + pad
    if kicker:
        kf = ImageFont.truetype(F_KICKER, 30)
        kw_ = d.textlength(kicker, font=kf, direction="rtl", language="ar")
        shadowed(d, ((W - kw_) / 2, ty - 6), kicker, kf, accent + (255,), direction="rtl", language="ar")
        ty += kicker_h
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=body, direction="rtl", language="ar")
        shadowed(d, ((W - tw) / 2, ty + i * lh), ln, body, (255, 255, 255, 255), direction="rtl", language="ar")
    Image.alpha_composite(im, ov).convert("RGB").save(path, quality=92)

def title_frame(title, path):
    a, b, accent = PALETTES[0]
    im = vignette(bokeh(gradient_bg(a, b), accent, seed=999))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(F_TITLE, 64)
    lines = wrap(d, title, f, W - 120)
    lh = 100; y0 = (H - lh * len(lines)) / 2 - 40
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f, direction="rtl", language="ar")
        shadowed(d, ((W - tw) / 2, y0 + i * lh), ln, f, (255, 255, 255, 255), direction="rtl", language="ar")
    yb = y0 + lh * len(lines) + 26
    d.rounded_rectangle((W / 2 - 70, yb, W / 2 + 70, yb + 8), 4, fill=accent + (255,))
    im.convert("RGB").save(path, quality=92)

def end_frame(path):
    a, b, accent = PALETTES[0]
    im = vignette(bokeh(gradient_bg(a, b), accent, seed=555))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(F_LATIN, 96)
    t = "filmak"
    tw = d.textlength(t, font=f)
    shadowed(d, ((W - tw) / 2, H / 2 - 90), t, f, (255, 255, 255, 255))
    f2 = ImageFont.truetype(F_KICKER, 36)
    t2 = "اكتب فكرة وشوفها فيديو"
    tw2 = d.textlength(t2, font=f2, direction="rtl", language="ar")
    shadowed(d, ((W - tw2) / 2, H / 2 + 30), t2, f2, accent + (255,), direction="rtl", language="ar")
    im.convert("RGB").save(path, quality=92)

async def tts(text, voice, out):
    await edge_tts.Communicate(text, voice).save(out)

def tts_cli(text, voice, out):
    """Robust TTS via the edge-tts CLI with retries (the python lib flakes with NoAudioReceived)."""
    import time
    t = text.rstrip()
    if not t.endswith((".", "!", "?", ":")):
        t += "."
    exe = os.path.expanduser("~/.local/bin/edge-tts")
    for attempt in range(12):
        subprocess.run([exe, "--voice", voice, "--text", t, "--write-media", out], capture_output=True)
        if os.path.exists(out) and os.path.getsize(out) > 0:
            return
        time.sleep(2 + attempt * 2)
    raise RuntimeError("TTS failed after retries: " + text[:40])

def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).strip())

# motion modes rotate per clip: zoom-in, pan right->left, zoom-out, pan left->right
def motion(mode, frames):
    if mode == 0:
        return "zoompan=z='min(zoom+0.0007,1.18)':d=%d:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d" % (frames, W, H, FPS)
    if mode == 1:
        return "zoompan=z='1.15':d=%d:x='(iw-iw/zoom)*on/%d':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d" % (frames, max(frames - 1, 1), W, H, FPS)
    if mode == 2:
        return "zoompan=z='if(eq(on,0),1.18,max(zoom-0.0007,1.0))':d=%d:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d" % (frames, W, H, FPS)
    return "zoompan=z='1.15':d=%d:x='(iw-iw/zoom)*(1-on/%d)':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=%d" % (frames, max(frames - 1, 1), W, H, FPS)

def clip_from(png, audio, d, mode, out):
    frames = int(math.ceil(d * FPS))
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", png, "-i", audio,
        "-vf", motion(mode, frames), "-t", f"{d:.2f}",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,apad",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", out])

def concat_xfade(clips, durs, out):
    if len(clips) == 1:
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", clips[0], "-c", "copy", "-movflags", "+faststart", out])
        return
    inputs = sum([["-i", c] for c in clips], [])
    fc, off, prev_v, prev_a = [], 0.0, "0:v", "0:a"
    for i in range(1, len(clips)):
        off += durs[i - 1] - (XFADE if i > 1 else 0)
        v, a = f"v{i}", f"a{i}"
        fc.append(f"[{prev_v}][{i}:v]xfade=transition=fade:duration={XFADE}:offset={off:.3f}[{v}]")
        fc.append(f"[{prev_a}][{i}:a]acrossfade=d={XFADE}[{a}]")
        prev_v, prev_a = v, a
        off -= XFADE
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", *inputs,
        "-filter_complex", ";".join(fc), "-map", f"[{prev_v}]", "-map", f"[{prev_a}]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out])

def main(spec_path, out):
    spec = json.load(open(spec_path))
    voice = spec.get("voice", "ar-EG-SalmaNeural")
    tmp = tempfile.mkdtemp(); clips, durs = [], []
    items = []
    if spec.get("title"):
        items.append(("title", spec["title"]))
    for i, sc in enumerate(spec["scenes"]):
        items.append(("scene", sc))
    items.append(("end", None))
    for n, (kind, payload) in enumerate(items):
        png, mp4 = f"{tmp}/{n}.png", f"{tmp}/{n}.mp4"
        if kind == "title":
            title_frame(payload, png)
            aud, d = f"{tmp}/{n}.mp3", 2.6
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{d:.2f}", aud])
        elif kind == "end":
            end_frame(png)
            aud, d = f"{tmp}/{n}.mp3", 2.2
            subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{d:.2f}", aud])
        else:
            aud = f"{tmp}/{n}.mp3"
            tts_cli(payload["text"], voice, aud)
            scene_frame(payload["text"], payload.get("kicker"), n - (1 if spec.get("title") else 0), png, payload.get("image"))
            d = dur(aud) + 0.35
        clip_from(png, aud, d, n % 4, mp4)
        clips.append(mp4); durs.append(d)
    concat_xfade(clips, durs, out)
    print(out, round(dur(out), 1), "s", round(os.path.getsize(out) / 1e6, 2), "MB")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
