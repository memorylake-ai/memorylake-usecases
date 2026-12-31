#!/usr/bin/env python3
"""Regenerate the survey figures in data/ from data/survey.json (needs Pillow; the demo itself does not).

For every figure it writes four files:

  fig-<x>.png         the bar chart as published: the value on every bar, nothing where there is no bar
  fig-<x>-marked.png  the same chart with "not asked" / "no data" printed in the empty place
  fig-<x>-rows.png    one row per bar, each label holding name, wave and value: "Installer wait, Wave 2 (2026): 29.3"
  fig-<x>.csv         the numbers behind the chart, the empty place included

The Fernhill Institute and its survey are fictional.

    pip install pillow && python3 data/make_figures.py
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
COLOURS = [(70, 110, 180), (230, 140, 40)]


def font(size: int):
    for p in FONTS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.load_default()


def legend(g, fig: dict, f, y: int) -> None:
    if len(fig["series"]) > 1:
        for s, name in enumerate(fig["series"]):
            g.rectangle((700 + s * 180, y + 2, 716 + s * 180, y + 18), fill=COLOURS[s])
            g.text((722 + s * 180, y), name, fill="black", font=f)


def columns(fig: dict, path: Path, marked: bool) -> None:
    im = Image.new("RGB", (1100, 660), "white")
    g = ImageDraw.Draw(im)
    f, ft, fs = font(17), font(22), font(14)
    g.text((60, 18), fig["title"], fill="black", font=ft)
    x0, y0, x1, y1, ymax = 90, 90, 1060, 560, fig["axis"][-1]
    for t in fig["axis"]:
        y = y1 - (y1 - y0) * t / ymax
        g.line((x0, y, x1, y), fill=(225, 225, 225))
        g.text((50, y - 10), str(t), fill="black", font=f)
    g.line((x0, y0, x0, y1), fill="black")
    g.line((x0, y1, x1, y1), fill="black")
    gw = (x1 - x0) / len(fig["values"])
    bw = (gw - 30) / len(fig["series"])
    for i, (name, vals) in enumerate(fig["values"].items()):
        for s, v in enumerate(vals):
            bx = x0 + i * gw + 15 + s * bw
            mid = bx + (bw - 4) / 2
            if v is None:
                if marked:
                    g.text((mid, y1 - 12), fig["gap"]["mark"], fill="black", font=fs, anchor="mm")
                continue
            by = y1 - (y1 - y0) * v / ymax
            g.rectangle((bx, by, bx + bw - 4, y1), fill=COLOURS[s])
            g.text((mid, by - 13), f"{v:.1f}", fill="black", font=f, anchor="mm")
        g.text((x0 + (i + .5) * gw, y1 + 20), name, fill="black", font=f, anchor="mm")
    legend(g, fig, f, 58)
    im.save(path, optimize=True)


def label(fig: dict, name: str, s: int, v: float | None) -> str:
    who = f"{name}, {fig['series'][s]}" if len(fig["series"]) > 1 else name
    return f"{who}: " + (fig["gap"]["mark"] if v is None else f"{v:.1f}")


def rows(fig: dict, path: Path) -> None:
    bars = [(name, s, v) for name, vals in fig["values"].items() for s, v in enumerate(vals)]
    im = Image.new("RGB", (1100, 110 + 46 * len(bars)), "white")
    g = ImageDraw.Draw(im)
    f, ft = font(17), font(22)
    g.text((60, 18), fig["title"], fill="black", font=ft)
    for i, (name, s, v) in enumerate(bars):
        y = 80 + i * 46
        w = 640 * (v or 0) / fig["axis"][-1]
        g.rectangle((60, y, 60 + max(w, 2), y + 30), fill=COLOURS[s])
        g.text((60 + w + 12, y + 15), label(fig, name, s, v), fill="black", font=f, anchor="lm")
    im.save(path, optimize=True)


def csv(fig: dict, path: Path) -> None:
    many = len(fig["series"]) > 1
    first = "Barrier" if many else "Region"
    out = [f"{first},Wave,Share (%)"]
    for name, vals in fig["values"].items():
        out += [f"{name},{fig['series'][s]}," + (fig["gap"]["mark"] if v is None else f"{v:.1f}") for s, v in enumerate(vals)]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> None:
    d = json.loads((HERE / "survey.json").read_text(encoding="utf-8"))
    for fig in d["figures"]:
        columns(fig, HERE / f"{fig['file']}.png", False)
        columns(fig, HERE / f"{fig['file']}-marked.png", True)
        rows(fig, HERE / f"{fig['file']}-rows.png")
        csv(fig, HERE / f"{fig['file']}.csv")
        print(f"wrote {fig['file']}.png, -marked.png, -rows.png, .csv")


if __name__ == "__main__":
    main()
