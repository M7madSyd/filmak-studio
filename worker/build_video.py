#!/usr/bin/env python3
"""scenes.json -> mp4. Usage: build_video.py scenes.json out.mp4
scenes.json: {"voice":"ar-EG-SalmaNeural","scenes":[{"text":"...","image":"optional.jpg"}]}"""
import asyncio, json, os, subprocess, sys, tempfile, random
from PIL import Image, ImageDraw, ImageFont
import edge_tts
W, H = 720, 1280
FONT = "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"
if not os.path.exists(FONT):
    FONT = next(os.path.join(r, f) for r, _, fs in os.walk("/usr/share/fonts") for f in fs if "NotoSansArabic" in f and f.endswith(".ttf"))
PALETTES = [((20,24,48),(108,92,231)),((10,40,60),(0,184,148)),((50,20,40),(253,121,168)),((40,30,10),(253,203,110))]

def wrap(draw, text, font, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font, direction="rtl", language="ar") <= maxw: cur = t
        else:
            if cur: lines.append(cur)
            cur = w
    if cur: lines.append(cur)
    return lines

def frame(text, idx, path, image=None):
    a, b = PALETTES[idx % len(PALETTES)]
    if image and os.path.exists(image):
        im = Image.open(image).convert("RGB")
        r = max(W / im.width, H / im.height); im = im.resize((int(im.width*r)+1, int(im.height*r)+1))
        im = im.crop(((im.width-W)//2, (im.height-H)//2, (im.width-W)//2+W, (im.height-H)//2+H))
    else:
        im = Image.new("RGB", (W, H)); px = im.load()
        for y in range(H):
            t = y / H
            c = tuple(int(a[i]*(1-t)+b[i]*t) for i in range(3))
            for x in range(W): px[x, y] = c
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    font = ImageFont.truetype(FONT, 46)
    lines = wrap(d, text, font, W - 120)
    lh = 80; total = lh * len(lines); y0 = H - 140 - total
    d.rounded_rectangle((40, y0 - 30, W - 40, y0 + total + 20), 24, fill=(0, 0, 0, 150))
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=font, direction="rtl", language="ar")
        d.text(((W - tw) / 2, y0 + i * lh), ln, font=font, fill=(255, 255, 255, 255), direction="rtl", language="ar")
    Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB").save(path, quality=90)

async def tts(text, voice, out):
    await edge_tts.Communicate(text, voice).save(out)

def dur(p):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p]).strip())

def main(spec_path, out):
    spec = json.load(open(spec_path)); voice = spec.get("voice", "ar-EG-SalmaNeural")
    tmp = tempfile.mkdtemp(); clips = []
    for i, sc in enumerate(spec["scenes"]):
        mp3, png, mp4 = f"{tmp}/{i}.mp3", f"{tmp}/{i}.png", f"{tmp}/{i}.mp4"
        asyncio.run(tts(sc["text"], voice, mp3)); frame(sc["text"], i, png, sc.get("image"))
        d = dur(mp3) + 0.4; fr = int(d * 25)
        zoom = "zoompan=z='min(zoom+0.0006,1.15)':d=%d:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=%dx%d:fps=25" % (fr, W, H)
        subprocess.check_call(["ffmpeg","-y","-loglevel","error","-loop","1","-i",png,"-i",mp3,"-vf",zoom,"-t",f"{d:.2f}",
            "-af","apad","-c:v","libx264","-preset","veryfast","-crf","28","-pix_fmt","yuv420p","-c:a","aac","-b:a","96k","-shortest",mp4])
        clips.append(mp4)
    lst = f"{tmp}/list.txt"; open(lst, "w").write("".join(f"file '{c}'\n" for c in clips))
    subprocess.check_call(["ffmpeg","-y","-loglevel","error","-f","concat","-safe","0","-i",lst,"-c","copy","-movflags","+faststart",out])
    print(out, round(dur(out), 1), "s", round(os.path.getsize(out)/1e6, 2), "MB")

if __name__ == "__main__": main(sys.argv[1], sys.argv[2])
