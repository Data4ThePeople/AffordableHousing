"""Charts and cover for rentals-within-reach, redrawn in the new site design.

Follows ~/.claude/d4tp-process/CHARTS.md, "Rebuilding an older chart": only the look changes. The old
pictures (scripts/11_post_images.py) were shots of the interactive map. These are drawn from the same saved
data, data/processed/map_data.json, with the calculation in src/core.js repeated here: taxOn, shareOf and
the bubble sizes. The three shares and ceilings must match data/processed/post_facts.json, which the old
script read off the page, or this stops.

Writes a PNG, a CSV (date, value, series) and a .meta.json per chart, plus the cover, to
posts/rentals-within-reach/images/v2/. Needs matplotlib and numpy.

    python scripts/13_charts_v2.py
"""
import csv
import json
import math
import os
import sys
from bisect import bisect_right
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.colors import to_hex, to_rgb  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, os.path.expanduser("~/.claude/d4tp-process"))
import d4tp_chart_style as d4  # noqa: E402

SLUG = "rentals-within-reach"
OUT = ROOT / "posts" / SLUG / "images" / "v2"
METHOD = "https://github.com/Data4ThePeople/AffordableHousing/blob/main/DATASETS.md"
SOURCE = "U.S. Census Bureau, American Community Survey 5-year estimates; NBER TAXSIM; Social Security Administration"
BLUE, GRAY = d4.ACCENT, d4.CONTEXT
BINS = [30, 40, 50, 65, 80]


def mix(color, share):
    """A step between the neutral gray and one end of the diverging pair."""
    a, b = to_rgb(d4.DIVERGING[1]), to_rgb(color)
    return to_hex([x + (y - x) * share for x, y in zip(a, b)])


LOW, HIGH = d4.DIVERGING[0], d4.DIVERGING[2]
RAMP = [LOW, mix(LOW, 0.62), mix(LOW, 0.3), mix(HIGH, 0.3), mix(HIGH, 0.62), HIGH]
d4.use()

DATA = json.loads((ROOT / "data" / "processed" / "map_data.json").read_text())
FACTS = json.loads((ROOT / "data" / "processed" / "post_facts.json").read_text())
FRAMES, UNITS = DATA["frames"], DATA["units"]
BY_ID = {u["id"]: u for u in UNITS}
STATE_INDEX = {s: i for i, s in enumerate(sorted(DATA["states"]))}
MEDIAN_RENTER = 5


# ---- The calculation, as in src/core.js -------------------------------------
def tax_on(fi, household, state, inc):
    t, x = DATA["tax"]["t"][fi][household][STATE_INDEX[state]], DATA["tax"]["inc"]
    if inc <= 0:
        return 0
    if inc >= x[-1]:
        return t[-1] / x[-1] * inc
    lo = bisect_right(x, inc) - 1
    return t[lo] + (t[lo + 1] - t[lo]) * (inc - x[lo]) / (x[lo + 1] - x[lo])


def share_of(r, edges, c):
    tot, cum = sum(r), 0
    if not tot:
        return None
    for i, n in enumerate(r):
        a, b = edges[i], edges[i + 1] if i + 1 < len(edges) else None
        if b is None or c <= a:
            return dict(v=cum / tot, lo=cum / tot, hi=1 if b is None and c >= a else cum / tot, bi=i, frac=0, tot=tot)
        if c >= b:
            cum += n
            continue
        f = (c - a) / (b - a)
        return dict(v=(cum + n * f) / tot, lo=cum / tot, hi=(cum + n) / tot, bi=i, frac=f, tot=tot)
    return None


def calc(u, fi, pct, inc=None, household=0):
    """inc = an income in 2024 dollars, or None for the county's median renter household."""
    f = u["f"][fi]
    if f.get("x"):
        return None
    money = f["p"][MEDIAN_RENTER] if inc is None else inc * FRAMES[fi]["cpi"]
    if money is None:
        return None
    tax = tax_on(fi, household, u["s"], money)
    ceiling = pct / 100 * (money - tax) / 12
    sh = share_of(f["r"], FRAMES[fi]["re"], ceiling)
    return None if sh is None else dict(sh, inc=money, tax=tax, net=money - tax, ceiling=ceiling, r=f["r"])


def must(name, got, want):
    if got != want:
        raise SystemExit(f"{name}: got {got}, published {want}")


# ---- Drawing ----------------------------------------------------------------
class Sheet:
    """A picture drawn in pixels, with y counted down from the top."""

    def __init__(self, width, height):
        self.w, self.h = width, height
        self.fig = plt.figure(figsize=(width / d4.DPI, height / d4.DPI), dpi=d4.DPI)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, width)
        self.ax.set_ylim(height, 0)
        self.ax.axis("off")

    def text(self, x, y, s, size=d4.TICK_PT, color=d4.TEXT, ha="left", va="center", bold=False, **kw):
        kw.setdefault("fontweight", "semibold" if bold else "normal")
        return self.ax.text(x, y, s, fontsize=size, color=color, ha=ha, va=va, linespacing=1.2, zorder=9, **kw)

    def line(self, x0, y0, x1, y1, color=d4.GRID, lw=0.8, **kw):
        self.ax.plot([x0, x1], [y0, y1], color=color, lw=lw, solid_capstyle="butt", zorder=kw.pop("zorder", 1), **kw)

    def bar(self, x0, x1, y0, y1, color):
        self.ax.add_patch(plt.Rectangle((x0, y0), x1 - x0, y1 - y0, facecolor=color, edgecolor="none", zorder=2))


def out(fig, stem, rows, **meta):
    d4.save(fig, OUT / f"{stem}.png")
    plt.close(fig)
    with open(OUT / f"{stem}.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["date", "value", "series"])
        w.writerows(rows)
    d4.write_meta(OUT / stem, source=SOURCE, method_link=METHOD, data_through="2024-12-31",
                  cadence="5-year periods", **meta)


def rings(polys):
    return [np.cumsum(np.array(a, float).reshape(-1, 2), axis=0) for poly in polys for a in poly]


SHAPES = {u["id"]: rings(DATA["geo"][u["id"]]) for u in UNITS}
BORDERS = [r for b in DATA["borders"] for r in rings(b)]
MAX_UNITS = max(sum(f["r"]) if f.get("r") else 0 for u in UNITS for f in u["f"])


def box(ids):
    p = np.vstack([r for i in ids for r in SHAPES[i]])
    return p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()


def fit(bb, w, h, pad):
    return min(w * (1 - 2 * pad) / (bb[2] - bb[0]), h * (1 - 2 * pad) / (bb[3] - bb[1]))


def bubbles(sheet, frame, css_w, bb, pad, values, state=None, outline=None, edge=GRAY, scale=30, counties=True):
    """The interactive map's bubble view inside frame = (x, y, width, height) in pixels."""
    x, y, w, h = frame
    px = w / css_w                                   # picture pixels per screen pixel of the old shot
    home = fit(box(BY_ID), css_w, h / px, 0.03)
    k = fit(bb, css_w, h / px, pad)
    at = lambda p: np.column_stack([x + w / 2 + (p[:, 0] - (bb[0] + bb[2]) / 2) * k * px,  # noqa: E731
                                    y + h / 2 + (p[:, 1] - (bb[1] + bb[3]) / 2) * k * px])
    clip = plt.Rectangle((x, y), w, h, transform=sheet.ax.transData)

    def lines(rr, color, lw, z):
        near = [q for q in map(at, rr) if q[:, 0].max() > x and q[:, 0].min() < x + w and q[:, 1].max() > y and q[:, 1].min() < y + h]
        c = LineCollection([np.vstack([q, q[:1]]) for q in near], colors=color, linewidths=lw, zorder=z)
        sheet.ax.add_collection(c, autolim=False)
        c.set_clip_path(clip)
    if counties:
        lines([r for i in SHAPES for r in SHAPES[i]], d4.GRID, 0.5, 1)
    lines(BORDERS, GRAY, 0.9, 2)
    shown = []
    for u in UNITS:
        c = values.get(u["id"])
        if not c:
            continue
        rad = max(1.2, scale * math.sqrt(c["tot"] / MAX_UNITS) * math.sqrt(k / home)) * px
        (cx, cy), = at(np.array([u["c"]], float))
        if x - rad < cx < x + w + rad and y - rad < cy < y + h + rad:
            shown.append((rad, cx, cy, u, c))
    for rad, cx, cy, u, c in sorted(shown, key=lambda s: -s[0]):
        mine = state in (None, u["s"])
        p = plt.Circle((cx, cy), rad, facecolor=RAMP[bisect_right(BINS, 100 * c["v"])], edgecolor=edge,
                       linewidth=0.5, alpha=1 if mine else 0.18, zorder=3)
        sheet.ax.add_patch(p)
        p.set_clip_path(clip)
        if u["id"] == outline:
            sheet.ax.add_patch(plt.Circle((cx, cy), rad, fill=False, edgecolor=d4.TEXT, linewidth=2, zorder=4))
    if outline:
        lines(SHAPES[outline], d4.TEXT, 2, 4)
    return [s[3] for s in shown]


def scale_bar(s, x, y, w, size=d4.NOTE_PT, h=34, gap=34):
    step = w / 6
    for i, c in enumerate(RAMP):
        s.bar(x + i * step, x + (i + 1) * step, y, y + h, c)
    for i, b in enumerate(BINS):
        s.text(x + (i + 1) * step, y + h + gap, f"{b}%", size=size, color=d4.TEXT_MUTED, ha="center")


def state_map(stem, pct, **meta):
    fi = len(FRAMES) - 1
    values = {u["id"]: calc(u, fi, pct, 53000) for u in UNITS}
    s = Sheet(1600, 1160)
    az = [u["id"] for u in UNITS if u["s"] == "04"]
    bubbles(s, (0, 10, 1600, 916), 814, box(az), 0.06, values, state="04", outline="04013")
    s.text(800, 975, "Share of rentals within reach, 2020-2024", ha="center", bold=True)
    s.text(380, 1036, "Fewer", ha="right", size=d4.NOTE_PT, color=d4.TEXT_MUTED)
    s.text(1220, 1036, "More", size=d4.NOTE_PT, color=d4.TEXT_MUTED)
    scale_bar(s, 400, 1019, 800)
    out(s.fig, stem, [("2020-2024", v, f"{BY_ID[i]['n']}: {n}") for i in az for v, n in
                      ((round(100 * values[i]["v"], 1), "percent of rentals within reach"), (values[i]["tot"], "rentals"))],
        width="wide", **meta)
    return values


def ladder(s, c, x0, x1, y0, y1, size=d4.TICK_PT):
    """Rentals in each Census rent bucket, with the ceiling drawn across them."""
    edges = FRAMES[-1]["re"]
    n = len(c["r"])
    bw, top = (x1 - x0) / n, max(c["r"])
    for i, r in enumerate(c["r"]):
        a, b, y = x0 + i * bw + 4, x0 + (i + 1) * bw - 4, y1 - max(2, (y1 - y0) * r / top)
        f = 1 if i < c["bi"] else c["frac"] if i == c["bi"] else 0
        s.bar(a, b, y, y1, GRAY)
        if f:
            s.bar(a, a + (b - a) * f, y, y1, BLUE)
    s.line(x0, y1, x1, y1, color=d4.TEXT_MUTED, lw=1, zorder=3)
    cx = x0 + (c["bi"] + c["frac"]) * bw
    s.line(cx, y0 - 60, cx, y1, color=d4.TEXT, lw=1.6, ls=(0, (4, 3)), zorder=4)
    s.text(cx - 16, y0 - 42, f"${c['ceiling']:,.0f} ceiling", ha="right", bold=True, size=size)
    s.text(cx - 16, y0 + 20, "Within reach", ha="right", bold=True, color=BLUE, size=size)
    s.text(x1, y0 - 42, "Above the ceiling", ha="right", bold=True, color=d4.TEXT_MUTED, size=size)
    step = math.ceil(n / 5)
    for i in range(step, n, step):
        s.text(x0 + i * bw, y1 + 42, f"${edges[i]:,}", ha="center", color=d4.TEXT_MUTED, size=size)


def bucket_rows(c):
    e = FRAMES[-1]["re"]
    return [("2020-2024", r, f"${e[i]:,} to ${e[i + 1] - 1:,} a month" if i + 1 < len(e) else f"${e[i]:,} or more a month")
            for i, r in enumerate(c["r"])]


BUCKETS = "The bars are the Census Bureau’s rent groups, which are wider at higher rents."


def maricopa():
    fi = len(FRAMES) - 1
    c = calc(BY_ID["04013"], fi, 30, 53000)
    must("Maricopa at 30%", [round(100 * c["v"]), round(c["ceiling"]), c["tot"]], FACTS["maricopa_30"])
    s = Sheet(1600, 1000)
    ladder(s, c, 40, 1560, 170, 880)
    out(s.fig, "02-maricopa-rents-by-price", bucket_rows(c), title="14% of Maricopa County rentals are under the ceiling",
        caption="Rentals by monthly gross rent, 2020-2024. The dashed line is the $1,087 a month that a $53,000 income "
                "supports, at 30% after taxes. " + BUCKETS,
        alt="Bar chart of Maricopa County rentals by monthly gross rent, 2020-2024. A dashed line marks a $1,087 monthly "
            "ceiling. Only the short bars to the left of the line are blue. The tallest bars, between about $1,250 and "
            "$2,500 a month, are gray and to the right of the line. 14% of 583,955 rentals fall under the ceiling.")

    a = calc(BY_ID["04013"], 0, 30, 53000)
    reach = [x["v"] * x["tot"] for x in (a, c)]
    d_all, d_reach = c["tot"] - a["tot"], reach[1] - reach[0]
    must("Maricopa change", [a["tot"], c["tot"], round(reach[0]), round(reach[1]), d_all, round(d_reach)],
         [421579, 583955, 121440, 82056, 162376, -39384])
    s = Sheet(1600, 1000)
    zero, k = 660, 460 / d_all
    s.bar(280, 640, zero - d_all * k, zero, GRAY)
    s.bar(960, 1320, zero, zero - d_reach * k, BLUE)
    s.line(60, zero, 1540, zero, color=d4.TEXT_MUTED, lw=1, zorder=3)
    s.text(460, zero - d_all * k - 105, f"+{d_all:,}", size=24, ha="center", bold=True)
    s.text(460, zero - d_all * k - 40, f"+{100 * d_all / a['tot']:.0f}%", size=18, ha="center", color=d4.TEXT_MUTED)
    s.text(460, zero + 45, "All rentals", size=17, ha="center", bold=True, color=d4.TEXT_MUTED)
    s.text(1140, zero - 45, "Priced within reach", size=17, ha="center", bold=True, color=BLUE)
    s.text(1140, zero - d_reach * k + 58, f"−{-d_reach:,.0f}", size=24, ha="center", bold=True)
    s.text(1140, zero - d_reach * k + 125, f"−{-100 * d_reach / reach[0]:.0f}%", size=18, ha="center", color=d4.TEXT_MUTED)
    out(s.fig, "03-maricopa-change-in-rentals",
        [("2005-2009", a["tot"], "All rentals"), ("2020-2024", c["tot"], "All rentals"),
         ("2005-2009", round(reach[0]), "Priced within reach"), ("2020-2024", round(reach[1]), "Priced within reach")],
        title="Maricopa County: more rentals, fewer within reach",
        caption="Change in rentals paying cash rent, 2005-2009 to 2020-2024. All rentals went from 421,579 to 583,955. Those "
                "within reach of a $53,000 income, held in 2024 dollars, went from 121,440 to 82,056.",
        alt="Two columns for Maricopa County, 2005-2009 to 2020-2024. All rentals, in gray, rose by 162,376, or 39%, from "
            "421,579 to 583,955. Rentals priced within reach of a $53,000 income, in blue, held in 2024 dollars, fell by "
            "39,384, or 32%, from 121,440 to 82,056.")


def santa_cruz():
    c = calc(BY_ID["04023"], len(FRAMES) - 1, 30, 45000)
    must("Santa Cruz at 30%", [round(100 * c["v"]), round(c["ceiling"]), c["tot"]], FACTS["santa_cruz_30"])
    must("Santa Cruz steps", [round(c["tax"]), round(c["net"]), round(100 * c["lo"]), round(100 * c["hi"])], [7701, 37299, 58, 68])
    s = Sheet(1600, 1500)
    s.text(40, 80, f"{100 * c['v']:.0f}% of rentals priced within reach", size=24, bold=True, color=BLUE)
    rows = [("Income entered, in 2024 dollars", f"${c['inc']:,.0f}"), ("Less income and payroll taxes", f"−${c['tax']:,.0f}"),
            ("Income after taxes", f"${c['net']:,.0f}"), ("Rent ceiling (30%, per month)", f"${c['ceiling']:,.0f}")]
    for i, (n, v) in enumerate(rows):
        y, last = 205 + 82 * i, i == 3
        s.text(40, y, n, size=17, bold=last)
        s.text(1560, y, v, size=17, bold=last, ha="right")
        s.line(40, y + 41, 1560, y + 41, color=d4.TEXT if i == 2 else d4.GRID, lw=1.2 if i == 2 else 0.8)
    s.text(40, 610, "Rentals by monthly rent, 2020-2024", size=17, bold=True)
    ladder(s, c, 40, 1560, 810, 1390)
    out(s.fig, "05-santa-cruz-45k", [("2020-2024", round(v, 1), n) for n, v in (
        ("Income entered", c["inc"]), ("Income and payroll taxes", c["tax"]), ("Income after taxes", c["net"]),
        ("Rent ceiling per month", c["ceiling"]), ("Percent of rentals within reach", 100 * c["v"]))] + bucket_rows(c),
        title="Santa Cruz County, Arizona, on a $45,000 income",
        caption="30% of after-tax income, taxed as single with no children. 58% of rentals are in rent groups fully under the "
                "ceiling, and 68% counting the group the ceiling falls in. 61% is our estimate between them.",
        alt="Table and bar chart for Santa Cruz County, Arizona, 2020-2024, on a $45,000 income: $7,701 in income and payroll "
            "taxes, $37,299 after taxes, a rent ceiling of $932 a month, and 61% of rentals priced within reach. In the bar "
            "chart of rentals by monthly rent, most bars are blue and to the left of the ceiling line.")


def cover():
    fi = len(FRAMES) - 1
    # the interactive's default view: the median renter household, taxed as household type 1
    values = {u["id"]: calc(u, fi, 30, household=1) for u in UNITS}
    ok = [v for v in values.values() if v]
    must("counties under half", [sum(v["v"] < 0.5 for v in ok), len(ok)], [1960, 3141])
    s = Sheet(1680, 1080)
    s.bar(140, 204, 330, 338, BLUE)
    s.text(140, 378, "INTERACTIVE MAP", size=10.8, color=BLUE, va="top", bold=True)
    for i, w in enumerate(["Rentals", "Within Reach"]):
        s.text(140, 432 + 76 * i, w, size=64 * 0.36, va="top", family="Schibsted Grotesk", fontweight="bold")
    for i, w in enumerate(["Every U.S. county,", "2005-2009 to 2020-2024"]):
        s.text(140, 610 + 48 * i, w, size=36 * 0.36, color=d4.TEXT_MUTED, va="top")
    s.text(140, 970, "Data 4 The People", size=28 * 0.36, va="top", bold=True)
    bubbles(s, (690, 180, 860, 540), 1030, box(BY_ID), 0.01, values, edge=d4.BG, counties=False)
    s.text(1120, 785, "Share of rentals the median renter\nhousehold can afford, 2020-2024", size=11, ha="center", bold=True)
    scale_bar(s, 890, 845, 460, size=10.5, h=24, gap=26)
    s.text(874, 857, "Fewer", size=10.5, ha="right", color=d4.TEXT_MUTED)
    s.text(1366, 857, "More", size=10.5, color=d4.TEXT_MUTED)
    d4.save(s.fig, OUT / f"{SLUG}-hero-1680x1080.png")
    plt.close(s.fig)


SHADES = "Orange: fewer than half the rentals are within reach. Blue: half or more."


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    state_map("01-arizona-map-53k", 30, title="Arizona rentals within reach on a $53,000 income",
              caption="One bubble per county, sized by its rentals, at 30% of after-tax income for a single person. Maricopa "
                      "County is outlined. " + SHADES,
              alt="Map of Arizona counties as bubbles sized by number of rentals and colored by the share a $53,000 income can "
                  "afford in 2020-2024 at 30% of after-tax income. Maricopa County, outlined, is the largest bubble and is "
                  "dark orange, meaning under 30% within reach. Pima County is a lighter orange, 30% to 40%. Smaller counties "
                  "range from dark orange to dark blue.")
    v = state_map("04-arizona-map-53k-at-50-percent", 50, title="Arizona: the same income, spending 50% on rent",
                  caption="$53,000 income at 50% of after-tax pay, 2020-2024. One bubble per county, sized by its rentals. "
                          + SHADES,
                  alt="The same map of Arizona counties with the share of income for rent raised to 50%. Maricopa County’s "
                      "bubble changes from dark orange to light blue, meaning between 50% and 65% of rentals are within "
                      "reach, and most other Arizona counties turn a darker blue.")
    must("Maricopa at 50%", [round(100 * v["04013"]["v"]), round(v["04013"]["ceiling"])], FACTS["maricopa_50"])
    maricopa()
    santa_cruz()
    cover()


if __name__ == "__main__":
    main()
