"""Draws charts with Matplotlib, in the colours of the website.

A chart is plain data made by results.choose_chart. It is drawn at the width it will be shown at,
so the text stays readable on a phone.
"""

import io
import logging
import textwrap

import matplotlib

matplotlib.use("Agg")
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # a font without a bold style is fine

import numpy as np  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.ticker import FuncFormatter, MaxNLocator  # noqa: E402

from web.results import number, period  # noqa: E402

SURFACE, TEXT, MUTED, LINE = "#16181B", "#F4F1E8", "#A9ABB0", "#2E3238"
MARK, QUIET = "#FFDD2D", "#7A818C"  # the highest value is marked, the rest stay quiet
SERIES = ["#BD9000", "#338CED", "#E24D8B"]  # checked for colour-blind readers on this background
STYLE = {"font.family": ["Helvetica Neue", "Arial Unicode MS", "Arial", "DejaVu Sans"], "text.parse_math": False, "axes.unicode_minus": False}


def short(value, _=None):
    """1500000 -> 1.5M, for the axis."""
    for size, letter in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= size:
            return f"{value / size:.1f}".rstrip("0").rstrip(".") + letter
    return number(float(value))


def clip(text, most):
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def draw(chart, width=760, solid=False):
    """Return the chart as PNG bytes. solid=True adds the background, for downloads."""
    width = min(max(int(width), 280), 1400)
    small = width < 520
    kind, series = chart["type"], chart.get("series", [])
    sideways = kind == "bars" and not chart.get("time") and (len(chart["labels"]) > 6 or small or max(map(len, chart["labels"])) > 14)
    if sideways:
        height = 116 + len(chart["labels"]) * max(30, 17 * len(series) + 12) + (24 if len(series) > 1 else 0)
    else:
        height = 290 if small else min(400, max(320, width * 0.42))
    title = "\n".join(textwrap.wrap(chart["title"], max(24, width // 9)))
    height += 18 * title.count("\n")

    with matplotlib.rc_context(STYLE):
        fig = Figure(figsize=(width / 100, height / 100), dpi=200, facecolor=SURFACE if solid else "none", layout="constrained")
        fig.get_layout_engine().set(w_pad=0.08, h_pad=0.08)
        ax = fig.add_subplot(facecolor="none")
        ax.set_title(title, loc="left", color=TEXT, fontsize=10.5 if small else 12, fontweight="bold", pad=26 if len(series) > 1 else 12)
        for side in ax.spines.values():
            side.set_visible(False)
        ax.tick_params(colors=MUTED, labelsize=8, length=0, pad=6)
        {"bars": bars, "line": line, "histogram": histogram}[kind](ax, chart, sideways, width)
        ax.xaxis.label.set(color=MUTED, fontsize=8.5)
        ax.yaxis.label.set(color=MUTED, fontsize=8.5)
        if len(series) > 1:
            ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=3, frameon=False, fontsize=8.5, labelcolor=TEXT, handlelength=1, handleheight=1, borderaxespad=0.1, columnspacing=1.4)
        out = io.BytesIO()
        fig.savefig(out, format="png", facecolor=fig.get_facecolor())
    return out.getvalue()


def bars(ax, chart, sideways, width):
    labels, series = chart["labels"], chart["series"]
    spots = np.arange(len(labels))
    size = 0.62 if len(series) == 1 else 0.78 / len(series)
    everything = [v for s in series for v in s["values"] if v is not None]
    for n, one in enumerate(series):
        values = [0 if v is None else v for v in one["values"]]
        where = spots + (n - (len(series) - 1) / 2) * size
        colors = SERIES[n]
        if len(series) == 1:
            top = max(values)
            colors = [MARK if v == top and values.count(top) == 1 else QUIET for v in values]
        thick = size * (1 if len(series) == 1 else 0.9)
        drawn = (ax.barh if sideways else ax.bar)(where, values, thick, color=colors, label=clip(one["name"], 28), zorder=2)
        if len(labels) * len(series) <= 30 and (sideways or len(labels) * len(series) <= 10):
            ax.bar_label(drawn, ["" if v is None else number(v) for v in one["values"]], padding=5, color=TEXT, fontsize=8)
    names = [clip(period(x) if chart.get("time") else x, 22 if width < 520 else 34) for x in labels]
    if sideways:
        ax.set_yticks(spots, names)
        ax.tick_params(axis="y", labelcolor=TEXT)
        ax.invert_yaxis()
        ax.set(xlabel=chart["y"], ylabel=chart["x"] if width >= 520 else "")
        ax.margins(x=0.16)
        value_axis = ax.xaxis
    else:
        ax.set_xticks(spots, names)
        ax.tick_params(axis="x", labelcolor=TEXT)
        ax.set(ylabel=chart["y"], xlabel=chart["x"])
        ax.margins(y=0.14)
        value_axis = ax.yaxis
    if min(everything, default=0) >= 0:
        (ax.set_xlim if sideways else ax.set_ylim)(0)
    value_axis.set_major_formatter(FuncFormatter(short))
    value_axis.set_major_locator(MaxNLocator(4))
    value_axis.grid(True, color=LINE, linewidth=0.8, zorder=0)


def line(ax, chart, _, width):
    labels, series = chart["labels"], chart["series"]
    spots = np.arange(len(labels))
    for n, one in enumerate(series):
        values = np.array([np.nan if v is None else v for v in one["values"]], dtype=float)
        color = MARK if len(series) == 1 else SERIES[n]
        ax.plot(spots, values, color=color, linewidth=2, label=clip(one["name"], 28), zorder=3, solid_capstyle="round", marker="o" if len(labels) <= 14 else None, markersize=4.5)
        if len(series) == 1:
            ax.fill_between(spots, values, 0, color=color, alpha=0.09, linewidth=0, zorder=1)
            top = int(np.nanargmax(values))
            ax.plot([top], [values[top]], "o", color=color, markersize=7, markeredgecolor=SURFACE, markeredgewidth=2, zorder=4)
            side = "left" if top < len(labels) * 0.2 else "right" if top > len(labels) * 0.8 else "center"
            ax.annotate(number(float(values[top])), (top, values[top]), xytext=(0, 9), textcoords="offset points", ha=side, color=TEXT, fontsize=8.5, fontweight="bold")
    step = max(1, -(-len(labels) // max(3, width // 95)))
    ax.set_xticks(spots[::step], [period(x) for x in labels[::step]])
    ax.set(xlabel=chart["x"], ylabel=chart["y"])
    lowest = min((v for s in series for v in s["values"] if v is not None), default=0)
    ax.margins(x=0.02, y=0.16)
    if lowest >= 0:
        ax.set_ylim(0)
    ax.yaxis.set_major_formatter(FuncFormatter(short))
    ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.grid(True, axis="y", color=LINE, linewidth=0.8, zorder=0)


def histogram(ax, chart, _, width):
    values = np.array(chart["values"], dtype=float)
    weights = None if chart.get("weights") is None else np.array(chart["weights"], dtype=float)
    whole = bool(np.all(values == np.round(values)))
    different = np.unique(values)
    step = np.diff(different).min() if len(different) > 1 else 1
    places = (different - different[0]) / step  # values such as 55000, 56000, 57000 get one bar each
    regular = places[-1] <= 40 and np.allclose(places, np.round(places), atol=0.01)
    if chart.get("edges"):  # already counted in steps by the database
        edges = np.array(chart["edges"], dtype=float)
        values = values + (edges[1] - edges[0]) / 2
    elif regular:
        edges = different[0] + step * (np.arange(round(places[-1]) + 2) - 0.5)
    else:
        edges = np.linspace(values.min(), values.max(), min(20, max(6, len(set(values.tolist())))) + 1)
    counts, _, drawn = ax.hist(values, bins=edges, weights=weights, color=QUIET, rwidth=0.92, zorder=2)
    if list(counts).count(counts.max()) == 1:
        drawn[int(np.argmax(counts))].set_facecolor(MARK)
    ax.set(xlabel=chart["x"], ylabel=chart["y"])
    ax.xaxis.set_major_locator(MaxNLocator(min(10, max(4, width // 90)), integer=whole))
    ax.xaxis.set_major_formatter(FuncFormatter(short))
    ax.yaxis.set_major_formatter(FuncFormatter(short))
    ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.grid(True, axis="y", color=LINE, linewidth=0.8, zorder=0)
    ax.margins(x=0.02, y=0.1)
