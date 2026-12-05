#!/usr/bin/env python3
"""Draw the sample photos used by the keyless demo (K09): two HMI error displays and a nameplate.

  uv run python scripts/make_demo_photos.py

They are drawings, not photos of real equipment; the mock vision reader recognises them by
SHA-256, so re-running this changes the hashes (the mock reads them from the files at start).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parents[1] / "kaam_saathi" / "web" / "static" / "demo"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size=size)


def hmi(name: str, header: str, alarm: str, detail: str, value: str) -> None:
    img = Image.new("RGB", (800, 520), (58, 62, 66))  # machine panel
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((40, 40, 760, 440), 18, fill=(28, 30, 32))  # bezel
    d.rectangle((80, 80, 720, 400), fill=(8, 22, 14))  # screen
    d.rectangle((80, 80, 720, 128), fill=(18, 60, 34))
    d.text((100, 92), header, font=font(MONO_BOLD, 24), fill=(170, 255, 190))
    d.rectangle((100, 150, 700, 250), outline=(255, 70, 50), width=4)
    d.text((124, 166), alarm, font=font(MONO_BOLD, 52), fill=(255, 92, 70))
    d.text((100, 272), detail, font=font(MONO, 28), fill=(255, 196, 64))
    d.text((100, 322), value, font=font(MONO, 28), fill=(150, 235, 170))
    for i, label in enumerate(("RESET", "MUTE", "MENU")):
        x = 120 + i * 200
        d.rounded_rectangle((x, 460, x + 160, 500), 8, fill=(92, 96, 100))
        d.text((x + 38, 468), label, font=font(SANS_BOLD, 20), fill=(235, 235, 235))
    img = img.rotate(-3, resample=Image.Resampling.BICUBIC, fillcolor=(40, 44, 48))
    img.filter(ImageFilter.GaussianBlur(0.6)).save(OUT / name, optimize=True)


def nameplate() -> None:
    img = Image.new("RGB", (800, 520), (96, 110, 122))  # painted housing
    d = ImageDraw.Draw(img)
    d.rectangle((70, 50, 730, 470), fill=(206, 208, 200), outline=(120, 120, 112), width=3)
    for x, y in ((90, 70), (690, 70), (90, 430), (690, 430)):
        d.ellipse((x, y, x + 20, y + 20), fill=(150, 150, 140))
    d.text((110, 80), "GODAVARI AIR SYSTEMS", font=font(SANS_BOLD, 34), fill=(30, 40, 90))
    rows = [
        ("MODEL", "GAS-SC 37"),
        ("TYPE", "OIL-INJECTED SCREW"),
        ("MOTOR", "37 kW  415 V  50 Hz"),
        ("MAX PRESSURE", "7.5 bar"),
        ("S/N", "GAS37-2019-0412"),
        ("ASSET", "AC-2"),
    ]
    for i, (k, v) in enumerate(rows):
        y = 150 + i * 48
        d.text((110, y), k, font=font(MONO, 24), fill=(60, 60, 60))
        d.text((370, y), v, font=font(MONO_BOLD, 28), fill=(20, 20, 20))
    img = img.rotate(2, resample=Image.Resampling.BICUBIC, fillcolor=(80, 92, 100))
    img.filter(ImageFilter.GaussianBlur(0.5)).save(OUT / "nameplate-ac2.png", optimize=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    hmi("error-display-p301.png", "P-301  COOLANT PUMP  LINE 3", "ALARM E-42",
        "HIGH VIBRATION", "DE bearing 5.9 mm/s  RMS")  # fmt: skip
    hmi("error-display-hp1.png", "HP-1  HYDRAULIC PRESS 150 t", "ALARM H-21",
        "OIL TEMP HIGH", "Tank oil 64 C  (limit 60 C)")  # fmt: skip
    nameplate()
    for p in sorted(OUT.glob("*.png")):
        print(p.relative_to(OUT.parents[3]), p.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
