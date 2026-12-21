"""Render the demo video from a real run log plus the Sentry screenshots."""
import json
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
BG = (16, 18, 24)
FG = (232, 234, 240)
DIM = (150, 156, 170)
ACCENT = (124, 92, 255)
OK = (86, 200, 130)

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
ARABIC = "/workspace/pdf-arabic-fix/src/pdf_arabic_fix/fonts/Amiri-Regular.ttf"
OUT = "frames"


def f(path, size):
    return ImageFont.truetype(path, size)


def new():
    img = Image.new("RGB", (W, H), BG)
    return img, ImageDraw.Draw(img)


def wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def title_card():
    img, d = new()
    d.text((80, 250), "Arabic PDF Doctor", font=f(FONT_B, 64), fill=FG)
    d.text((80, 340), "An agent that finds out which PDF extractor is lying,", font=f(FONT, 28), fill=DIM)
    d.text((80, 378), "repairs the text, and proves the repair.", font=f(FONT, 28), fill=DIM)
    d.line([(80, 440), (200, 440)], fill=ACCENT, width=6)
    d.text((80, 465), "Sentry Agent Tracing Challenge 2026", font=f(FONT, 24), fill=ACCENT)
    return img


def problem_card(shown):
    """Draw exactly what each extractor returned, in RTL, so the breakage is visible."""
    img, d = new()
    d.text((80, 70), "One PDF. Four extractors. Four different answers.", font=f(FONT_B, 34), fill=FG)
    rows = [
        ("pdfminer", "٢٠٢٦ ﺮﺒﻤﺴﻳﺩ — ﺮﺠﺘﻤﻟﺍ ءﺍﺩﺃ ﺮﻳﺮﻘﺗ", "line reversed"),
        ("pypdf", "٢٠٢٦ ﺗﻘﺮﻳﺮ ﺃﺩﺍء ﺍﻟﻤﺘﺠﺮ — ﺩﻳﺴﻤﺒﺮ", "presentation forms, number first"),
        ("pdftotext", "تقرير أداء المتجر — ديسمبر ٢٠٢٦", "logical, wrapped in bidi controls"),
        ("pdfium", "تقرير أداء المتجر — ديسمبر ٢٠٢٦", "logical, base letters"),
    ]
    y = 165
    for i, (engine, text, note) in enumerate(rows):
        if i >= shown:
            break
        d.text((80, y + 8), engine, font=f(MONO, 26), fill=ACCENT)
        try:
            d.text((1190, y), text, font=f(ARABIC, 36), fill=FG, anchor="ra", direction="rtl")
        except Exception:
            d.text((1190, y), text, font=f(FONT, 26), fill=FG, anchor="ra")
        d.text((1190, y + 52), note, font=f(FONT, 21), fill=DIM, anchor="ra")
        y += 118
    return img


def terminal(lines, header="$ python run.py --case pure_arabic --mode v2"):
    img, d = new()
    d.rectangle([40, 40, W - 40, H - 40], fill=(11, 12, 16), outline=(45, 48, 60))
    d.text((60, 58), header, font=f(MONO, 22), fill=OK)
    y = 100
    for text, colour in lines[-16:]:
        d.text((60, y), text, font=f(MONO, 19), fill=colour)
        y += 30
    return img


def shot(path, caption):
    img = Image.open(path).convert("RGB")
    img = img.resize((W, int(img.height * W / img.width)))
    canvas = Image.new("RGB", (W, H), BG)
    canvas.paste(img.crop((0, 0, W, min(img.height, H - 60))), (0, 0))
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, H - 60, W, H], fill=(8, 9, 12))
    d.text((40, H - 42), caption, font=f(FONT, 24), fill=FG)
    return canvas


def _agg(mode):
    rows = [json.loads(l) for l in open("results.jsonl")]
    r = [x for x in rows if x["mode"] == mode]
    return {"runs": len(r),
            "errors": sum(x["tools"]["tool_errors"] for x in r),
            "extracts": sum(x["tools"]["by_tool"].get("extract_text", 0) for x in r),
            "tokens": sum(x["total_tokens"] for x in r),
            "seconds": round(sum(x["seconds"] for x in r))}


def numbers_card():
    a, b = _agg("v1"), _agg("v2")
    img, d = new()
    d.text((80, 70), "What the traces showed", font=f(FONT_B, 40), fill=FG)
    d.text((80, 130), f"{a['runs']} runs per version, same three PDFs", font=f(FONT, 22), fill=DIM)
    rows = [
        ("", "v1 buggy", "v2 fixed"),
        ("tool errors", str(a["errors"]), str(b["errors"])),
        ("extract calls", str(a["extracts"]), str(b["extracts"])),
        ("tokens", f"{a['tokens']:,}", f"{b['tokens']:,}"),
        ("wall time", f"{a['seconds']}s", f"{b['seconds']}s"),
    ]
    y = 210
    for i, row in enumerate(rows):
        font = f(FONT_B, 26) if i == 0 else f(MONO, 26)
        colour = DIM if i == 0 else FG
        d.text((80, y), row[0], font=font, fill=colour)
        d.text((700, y), row[1], font=font, fill=(235, 130, 130) if i else colour)
        d.text((960, y), row[2], font=font, fill=OK if i else colour)
        y += 70
    return img


def end_card(repo, live):
    img, d = new()
    d.text((80, 230), "Arabic PDF Doctor", font=f(FONT_B, 56), fill=FG)
    d.text((80, 320), "Code:  " + repo, font=f(MONO, 24), fill=ACCENT)
    d.text((80, 365), "Demo:  " + live, font=f(MONO, 24), fill=ACCENT)
    d.text((80, 430), "Traces: Sentry Agent Tracing, project pdf-arabic-doctor", font=f(FONT, 24), fill=DIM)
    return img


def main():
    os.makedirs(OUT, exist_ok=True)
    logs = [json.loads(l) for l in open("demo_run.jsonl")]
    result = json.load(open("demo_result.json"))
    t0 = logs[0]["t"]
    frames = []  # (image, duration)

    frames.append((title_card(), 4.5))
    for i in range(1, 5):
        frames.append((problem_card(i), 2.2))

    lines = []
    prev = 0.0
    for entry in logs:
        gap = min(max(entry["t"] - t0 - prev, 0.35), 2.2)
        args = ", ".join(f"{k}={v!r}" for k, v in entry["args"].items())[:70]
        status = "ok" if entry["ok"] else "ERROR"
        colour = OK if entry["ok"] else (235, 130, 130)
        lines.append((f"-> {entry['tool']}({args})", FG))
        lines.append((f"   {status}", colour))
        frames.append((terminal(lines), gap))
        prev = entry["t"] - t0
    report = (result.get("report") or "").strip()
    for chunk in wrap(ImageDraw.Draw(Image.new("RGB", (10, 10))), report, f(MONO, 19), W - 160):
        lines.append((chunk, ACCENT))
    lines.append((f"[done] {result['steps']} steps, {result['total_tokens']} tokens, {result['seconds']}s", OK))
    frames.append((terminal(lines), 4.0))

    frames.append((shot("/downloads/cloud-browser-20261221-202414.png",
                        "Sentry: one run, 32 spans. Model calls, tool calls, the pdftotext subprocess."), 6.0))
    frames.append((shot("/downloads/cloud-browser-20261221-202426.png",
                        "Sentry: LLM calls grouped by model, with token counts and cost."), 5.0))
    frames.append((numbers_card(), 6.0))
    frames.append((end_card("github.com/abdobostawe97/pdf-arabic-doctor", "see the post"), 5.0))

    manifest = []
    for i, (img, dur) in enumerate(frames):
        path = f"{OUT}/f{i:04d}.png"
        img.save(path)
        manifest.append((path, dur))
    with open(f"{OUT}/list.txt", "w") as fh:
        for path, dur in manifest:
            fh.write(f"file '{os.path.abspath(path)}'\nduration {dur}\n")
        fh.write(f"file '{os.path.abspath(manifest[-1][0])}'\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", f"{OUT}/list.txt", "-vsync", "vfr", "-pix_fmt", "yuv420p",
                    "-vf", "scale=1280:720", "/downloads/arabic-pdf-doctor-demo.mp4"], check=True)
    print("frames:", len(manifest))


if __name__ == "__main__":
    main()
