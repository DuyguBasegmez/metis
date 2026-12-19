"""Owner: C. Render the typed check-my-work samples as SYNTHETIC handwriting images.

They let the end-to-end suite (vision -> Verifier, and the vision-only ablation) run before the team's
real handwritten samples exist. Results on them are reported separately as "synthetic".

    uv run --with pillow python -m eval.tools.make_synthetic <fonts_dir>

<fonts_dir> holds OFL handwriting fonts from github.com/google/fonts (Caveat, Kalam, PatrickHand,
IndieFlower). Fonts are not committed; only the PNGs are. Deterministic (seeded per sample).
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parents[1]
DATA = HERE / "data"
OUT = DATA / "handwritten"
INKS = [(20, 30, 90), (25, 25, 25), (10, 40, 120), (40, 40, 60)]


def tokenize(line: str) -> list[tuple[str, str]]:
    """-> [(kind, text)] with kind in text | sup | sqrt | dot | check."""
    out, i = [], 0
    while i < len(line):
        if line.startswith("sqrt(", i):
            depth, j = 0, i + 4
            while j < len(line):
                depth += line[j] == "("
                depth -= line[j] == ")"
                if depth == 0:
                    break
                j += 1
            out.append(("sqrt", line[i + 5:j]))
            i = j + 1
        elif line[i] == "^":
            m = re.match(r"\^(\([^)]*\)|\d+|[a-z])", line[i:])
            sup = m.group(1) if m else ""
            out.append(("sup", sup))
            i += len(m.group(0)) if m else 1
        elif line[i] == "·":
            out.append(("dot", ""))
            i += 1
        elif line[i] == "✓":
            out.append(("check", ""))
            i += 1
        else:
            out.append(("text", line[i]))
            i += 1
    return out


def draw_line(line: str, font_path: Path, size: int, ink, rng: random.Random) -> Image.Image:
    font = ImageFont.truetype(str(font_path), size)
    small = ImageFont.truetype(str(font_path), int(size * 0.62))
    img = Image.new("RGBA", (size * (len(line) + 4), int(size * 2.2)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x, base = size * 0.3, size * 1.4  # baseline y

    def put(ch, f, dy=0.0):
        nonlocal x
        jitter = rng.uniform(-size * 0.04, size * 0.04)
        d.text((x, base + dy + jitter), ch, font=f, fill=ink, anchor="ls")
        x += f.getlength(ch) * rng.uniform(0.92, 1.05)

    for kind, text in tokenize(line):
        if kind == "text":
            if text == " ":
                x += size * rng.uniform(0.18, 0.3)
            else:
                put(text, font)
        elif kind == "sup":
            for ch in text:
                put(ch, small, dy=-size * 0.42)
        elif kind == "dot":
            r = size * 0.06
            cx, cy = x + size * 0.15, base - size * 0.28
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ink)
            x += size * 0.3
        elif kind == "check":
            w = max(2, size // 14)
            d.line([(x + size * 0.1, base - size * 0.3), (x + size * 0.3, base - size * 0.05),
                    (x + size * 0.7, base - size * 0.75)], fill=ink, width=w)
            x += size * 0.8
        elif kind == "sqrt":
            w = max(2, size // 16)
            top = base - size * 0.85
            start = x
            d.line([(x, base - size * 0.35), (x + size * 0.12, base - size * 0.42), (x + size * 0.28, base + size * 0.05),
                    (x + size * 0.45, top)], fill=ink, width=w)
            x += size * 0.5
            for ch in text:
                put(ch, font)
            d.line([(start + size * 0.45, top), (x + size * 0.05, top + rng.uniform(-2, 2))], fill=ink, width=w)
            x += size * 0.1
    img = img.crop((0, 0, int(x + size * 0.3), img.height))
    return img.rotate(rng.uniform(-2.0, 2.0), resample=Image.BICUBIC, expand=True)


def paper(width: int, height: int, rng: random.Random) -> Image.Image:
    tint = rng.randint(246, 255)
    img = Image.new("RGB", (width, height), (tint, tint, max(230, tint - 8)))
    d = ImageDraw.Draw(img)
    for y in range(60, height, 64):
        d.line([(0, y), (width, y)], fill=(205, 220, 240), width=1)
    d.line([(70, 0), (70, height)], fill=(240, 190, 190), width=1)
    return img


def render(sample: dict, fonts: list[Path]) -> Image.Image:
    rng = random.Random(sample["id"])
    font = fonts[rng.randrange(len(fonts))]
    size = rng.randint(46, 58)
    ink = INKS[rng.randrange(len(INKS))]
    lines = [draw_line(l, font, size, ink, rng) for l in sample["lines"]]
    gap = int(size * rng.uniform(1.55, 1.85))
    width = max(900, max(l.width for l in lines) + 200)
    height = 80 + gap * len(lines) + 60
    page = paper(width, height, rng)
    y = 40
    for l in lines:
        page.paste(l, (90 + rng.randint(-10, 30), y), l)
        y += gap
    return page


def main() -> None:
    fonts = sorted(Path(sys.argv[1]).glob("*.ttf"))
    if not fonts:
        sys.exit("no .ttf fonts in " + sys.argv[1])
    path = DATA / "check_my_work.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    OUT.mkdir(exist_ok=True)
    for s in data["samples"]:
        if s.get("image") and not s.get("synthetic"):
            continue  # never overwrite a real handwritten sample
        name = f"syn-{s['id']}.png"
        render(s, fonts).save(OUT / name, optimize=True)
        s["image"], s["synthetic"] = name, True
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {sum(1 for s in data['samples'] if s.get('synthetic'))} synthetic images to {OUT}")


if __name__ == "__main__":
    main()
