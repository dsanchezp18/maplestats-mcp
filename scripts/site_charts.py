"""Inline-SVG charts for the website's case studies (scripts/build_site.py).

Every function returns one ``<svg class="chart" data-chart ...>`` string to
paste into a page. The markup carries classes only, never a colour, so the
page's light and dark themes restyle it: site/assets/charts.css draws and
animates the classes, and site/assets/charts.js adds ``play`` to each chart
as it scrolls into view. Without JavaScript (or with reduced motion) the
charts render in their final state.

Width is set by CSS, so the viewBox is a fixed 640 units wide; text sizes in
charts.css are in the same units. Coordinates are rounded to one decimal to
keep the markup small. Text widths are estimated from character counts (there
is no font metrics library here), which is why the margins are generous.
"""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Sequence
from datetime import date
from itertools import pairwise

__all__ = [
    "NARROW",
    "bar_rows",
    "ci_chart",
    "ci_rows",
    "grouped_bars",
    "hbar_chart",
    "line_chart",
    "responsive",
    "scatter_chart",
    "scatter_rows",
    "square_chart",
    "square_rows",
    "step_chart",
    "time_rows",
    "with_table",
    "yearly_rows",
]

WIDTH = 640
# A phone's chart column is 288-360 px; drawn 640 units wide it shows the
# 11-unit text at about 6 px. responsive() adds a second drawing this wide,
# which charts.css shows instead on small screens.
NARROW = 400

# Font sizes (viewBox units) must match charts.css; widths are estimates.
_MONO_PX = 11.0  # .c-axis, .c-value, .c-legend
_LABEL_PX = 12.5  # .c-label
_MONO_CHAR = 0.6  # a monospace glyph is ~0.6em wide
_TEXT_CHAR = 0.56  # a generous average for the proportional label font


def responsive[**P](draw: Callable[P, str]) -> Callable[P, str]:
    """``draw`` returning its chart twice: at WIDTH, and at NARROW for phones.

    The two ``<svg>``s are marked ``chart-wide`` and ``chart-narrow`` and
    charts.css displays one of them, so the other is out of the page and
    the accessibility tree. Only the narrow drawing's ``<svg>`` is added: any
    markup ``draw`` returns after it (a data table) appears once.
    """

    def both(*args: P.args, **kwargs: P.kwargs) -> str:
        global WIDTH
        wide = draw(*args, **kwargs)
        saved, WIDTH = WIDTH, NARROW
        try:
            narrow = draw(*args, **kwargs)
        finally:
            WIDTH = saved
        narrow_svg = narrow[: narrow.index("</svg>") + len("</svg>")]
        end = wide.index("</svg>") + len("</svg>")
        return (
            wide[:end].replace('<svg class="chart"', '<svg class="chart chart-wide"', 1)
            + narrow_svg.replace('<svg class="chart"', '<svg class="chart chart-narrow"', 1)
            + wide[end:]
        )

    return both


def _n(x: float) -> str:
    """A coordinate rounded to one decimal, without a trailing '.0'."""
    r = round(x, 1)
    if r == 0:
        return "0"
    s = f"{r:.1f}"
    return s.removesuffix(".0")


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _mono_w(text: str) -> float:
    return len(text) * _MONO_PX * _MONO_CHAR


def _label_w(text: str) -> float:
    return len(text) * _LABEL_PX * _TEXT_CHAR


def _open(height: float, label: str) -> str:
    safe = _esc(label)
    return (
        f'<svg class="chart" data-chart="" viewBox="0 0 {WIDTH} {_n(height)}" role="img" '
        f'aria-label="{safe}" preserveAspectRatio="xMidYMid meet"><title>{safe}</title>'
    )


def _text(x: float, y: float, text: str, cls: str, anchor: str = "start", extra: str = "") -> str:
    anchor_attr = "" if anchor == "start" else f' text-anchor="{anchor}"'
    return f'<text class="{cls}" x="{_n(x)}" y="{_n(y)}"{anchor_attr}{extra}>{_esc(text)}</text>'


def _ticks(lo: float, hi: float) -> list[float]:
    """4-6 round tick values whose ends enclose [lo, hi].

    Steps are 1, 2 or 5 times a power of ten (and 2.5 only from 25 up), so a
    caller's value_format that rounds to integers never prints two ticks the
    same or a tick at a value it does not sit on.
    """
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError("chart values must be finite")
    if hi < lo:
        lo, hi = hi, lo
    if hi == lo:
        pad = abs(lo) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    span = hi - lo
    magnitude = math.floor(math.log10(span))
    best: tuple[tuple[float, int], list[float]] | None = None
    for exp in range(magnitude - 2, magnitude + 2):
        for mult in (1.0, 2.0, 2.5, 5.0):
            if mult == 2.5 and exp < 1:
                continue
            step = mult * 10.0**exp
            first = math.floor(lo / step + 1e-9)
            last = math.ceil(hi / step - 1e-9)
            # Too coarse a step gives 2-3 ticks: widen by a step at a time,
            # upwards first and never below zero for non-negative data.
            grow_up = True
            while last - first + 1 < 4:
                if grow_up or (lo >= 0 and first <= 0):
                    last += 1
                else:
                    first -= 1
                grow_up = not grow_up
            count = last - first + 1
            if count > 6:
                continue
            values = [round((first + i) * step, 10) for i in range(count)]
            key = ((last - first) * step / span, abs(count - 5))
            if best is None or key < best[0]:
                best = (key, values)
    if best is None:  # pragma: no cover - some step always fits
        raise ValueError(f"no ticks for {lo}..{hi}")
    return best[1]


def _scale(d0: float, d1: float, r0: float, r1: float) -> Callable[[float], float]:
    if d1 == d0:
        mid = (r0 + r1) / 2
        return lambda _v: mid
    k = (r1 - r0) / (d1 - d0)
    return lambda v: r0 + (v - d0) * k


def _wrap(text: str, max_chars: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= max_chars:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip(" ,;:") + "\u2026"


def _gap(i: int, lines: Sequence[str]) -> str:
    """A space after every line but the last, so a screen reader, which reads
    the tspans as one string, hears "born abroad" and not "bornabroad"."""
    return " " if i < len(lines) - 1 else ""


def _multiline(x: float, y: float, lines: Sequence[str], cls: str, anchor: str, lh: float) -> str:
    """A <text> with one <tspan> per line, the block centred on y."""
    if len(lines) == 1:
        return _text(x, y, lines[0], cls, anchor)
    top = y - (len(lines) - 1) * lh / 2
    anchor_attr = "" if anchor == "start" else f' text-anchor="{anchor}"'
    spans = "".join(
        f'<tspan x="{_n(x)}" y="{_n(top + i * lh)}">{_esc(line)}{_gap(i, lines)}</tspan>'
        for i, line in enumerate(lines)
    )
    return f'<text class="{cls}"{anchor_attr}>{spans}</text>'


# ---------------------------------------------------------------------------
# Confidence intervals


def ci_chart(
    rows: list[tuple[str, float, float, float]],
    *,
    label: str,
    value_format: Callable[[float], str],
    range_word: str = "to",
    row_height: float = 32.0,
) -> str:
    """Horizontal dot-and-whisker chart: one row per (label, estimate, low, high).

    Rows are drawn top to bottom in the given order. The interval is a
    ``c-ci`` path (line plus end caps, so one element scales from its centre),
    the estimate a ``c-dot`` circle and its value a ``c-value`` at the right.
    Each row's tooltip reads "name: estimate (low <range_word> high)".
    """
    if not rows:
        raise ValueError("ci_chart needs at least one row")
    label_cap = 210.0
    max_chars = int(label_cap / (_LABEL_PX * _TEXT_CHAR))
    wrapped = [_wrap(name, max_chars) for name, *_ in rows]
    label_col = min(max(_label_w(line) for lines in wrapped for line in lines), label_cap)
    values = [value_format(est) for _, est, _, _ in rows]
    value_col = max(_mono_w(v) for v in values) + 16

    left = label_col + 16
    right = WIDTH - value_col - 10
    top = 10.0
    # row_height is the least a row gets; a chart with few rows can ask for
    # more so it does not come out as a thin strip.
    heights = [max(row_height, 16.0 * len(lines) + 14) for lines in wrapped]
    plot_bottom = top + sum(heights)
    height = plot_bottom + 30

    lows = [min(lo, est, hi) for _, est, lo, hi in rows]
    highs = [max(lo, est, hi) for _, est, lo, hi in rows]
    ticks = _ticks(min(lows), max(highs))
    x = _scale(ticks[0], ticks[-1], left, right)

    # In a narrow drawing the tick labels can run into each other; then
    # only every second (or third) one is labelled.
    tick_w = max(_mono_w(value_format(t)) for t in ticks) + 8
    spacing = (right - left) / max(len(ticks) - 1, 1)
    every = max(1, math.ceil(tick_w / spacing))

    out = [_open(height, label)]
    for k, t in enumerate(ticks):
        xt = x(t)
        out.append(
            f'<line class="c-grid" x1="{_n(xt)}" y1="{_n(top)}" '
            f'x2="{_n(xt)}" y2="{_n(plot_bottom)}"/>'
        )
        if k % every == 0:
            out.append(_text(xt, plot_bottom + 18, value_format(t), "c-axis", "middle"))
    if ticks[0] < 0 < ticks[-1]:
        x0 = x(0)
        out.append(
            f'<line class="c-grid c-base" x1="{_n(x0)}" y1="{_n(top)}" '
            f'x2="{_n(x0)}" y2="{_n(plot_bottom)}"/>'
        )

    y_top = top
    for i, ((name, est, lo, hi), lines, h, shown) in enumerate(
        zip(rows, wrapped, heights, values, strict=True)
    ):
        yc = y_top + h / 2
        interval = f"{value_format(min(lo, hi))} {range_word} {value_format(max(lo, hi))}"
        tip = f"{name}: {shown} ({interval})"
        out.append(
            f'<rect class="c-hit" x="0" y="{_n(y_top)}" width="{WIDTH}" height="{_n(h)}">'
            f"<title>{_esc(tip)}</title></rect>"
        )
        xl, xh, xe = x(min(lo, hi)), x(max(lo, hi)), x(est)
        cap = 5.0
        out.append(_multiline(left - 14, yc + 4.2, lines, "c-label", "end", 15))
        out.append(
            f'<path class="c-ci" style="--i:{i}" d="M{_n(xl)} {_n(yc - cap)}V{_n(yc + cap)}'
            f'M{_n(xl)} {_n(yc)}H{_n(xh)}M{_n(xh)} {_n(yc - cap)}V{_n(yc + cap)}"/>'
        )
        out.append(f'<circle class="c-dot" style="--i:{i}" cx="{_n(xe)}" cy="{_n(yc)}" r="5"/>')
        out.append(_text(WIDTH - 8, yc + 4, shown, "c-value", "end"))
        y_top += h
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# Grouped bars

_ROT_DEG = 40
_ROT_CHARS = 26

_BAR_CLASSES = ("c-bar", "c-bar-2", "c-bar-3")
_KEY_CLASSES = ("c-key", "c-key-2", "c-key-3")


def grouped_bars(
    categories: list[str],
    series: list[tuple[str, list[float | None]]],
    *,
    label: str,
    value_format: Callable[[float], str],
) -> str:
    """Vertical grouped bars: 1-3 series of one value per category.

    A None value leaves a gap. Bars are plain ``<rect>``s (no transform) so
    CSS can scale them from their baseline; ``--i`` numbers them left to
    right for the staggered entrance.
    """
    if not categories:
        raise ValueError("grouped_bars needs at least one category")
    if not 1 <= len(series) <= 3:
        raise ValueError("grouped_bars takes 1 to 3 series")
    for name, vals in series:
        if len(vals) != len(categories):
            raise ValueError(f"series {name!r} has {len(vals)} values for {len(categories)}")

    present = [v for _, vals in series for v in vals if v is not None]
    ticks = _ticks(min([0.0, *present]), max([0.0, *present]))
    tick_labels = [value_format(t) for t in ticks]

    left = max(_mono_w(t) for t in tick_labels) + 14
    right = WIDTH - 6
    top = 34.0
    group_w = (right - left) / len(categories)

    # Category labels: wrap onto up to three lines; rotate if that is not
    # enough. Rotated labels are cut at _ROT_CHARS (the full text stays in a
    # <title> tooltip) so they cannot run off the bottom, and the plot moves
    # right until the first labels' lower-left ends stay on the canvas.
    max_chars = max(1, int((group_w - 6) / (_LABEL_PX * _TEXT_CHAR)))
    wrapped = [_wrap(c, max_chars) for c in categories]
    rotate = any(len(ls) > 3 or any(len(line) > max_chars for line in ls) for ls in wrapped)
    shown_cats = [_truncate(c, _ROT_CHARS) if rotate else c for c in categories]
    if rotate:
        cos, sin = math.cos(math.radians(_ROT_DEG)), math.sin(math.radians(_ROT_DEG))
        widths = [_label_w(c) for c in shown_cats]
        label_h = max(widths) * sin + 24
        for _ in range(3):
            group_w = (right - left) / len(categories)
            need = max(w * cos - (i + 0.5) * group_w - 4 for i, w in enumerate(widths)) + 4
            if need <= left:
                break
            left = need
        group_w = (right - left) / len(categories)
    else:
        label_h = 15.0 * max(len(ls) for ls in wrapped) + 12
    height = 300.0 + (label_h - 27 if label_h > 27 else 0)
    plot_bottom = height - label_h
    y = _scale(ticks[0], ticks[-1], plot_bottom, top)

    out = [_open(height, label)]

    # Legend.
    lx = left
    for s, (name, _) in enumerate(series):
        out.append(f'<rect class="{_KEY_CLASSES[s]}" x="{_n(lx)}" y="6" width="11" height="11"/>')
        out.append(_text(lx + 16, 15.5, name, "c-legend"))
        lx += 16 + _mono_w(name) + 22

    for t, shown in zip(ticks, tick_labels, strict=True):
        yt = y(t)
        cls = "c-grid c-base" if t == 0 else "c-grid"
        out.append(
            f'<line class="{cls}" x1="{_n(left)}" y1="{_n(yt)}" x2="{_n(right)}" y2="{_n(yt)}"/>'
        )
        out.append(_text(left - 8, yt + 3.8, shown, "c-axis", "end"))

    inner = group_w * (0.74 if len(series) > 1 else 0.6)
    gap = 1.5 if len(series) > 1 else 0.0
    bar_w = (inner - gap * (len(series) - 1)) / len(series)
    y0 = y(0)
    order = 0
    for c, category in enumerate(categories):
        gx = left + c * group_w + (group_w - inner) / 2
        for s, (series_name, vals) in enumerate(series):
            v = vals[c]
            bx = gx + s * (bar_w + gap)
            if v is not None:
                yv = y(v)
                style = f"--i:{order}" if v >= 0 else f"--i:{order};transform-origin:top"
                tip = _esc(f"{series_name}, {category}: {value_format(v)}")
                out.append(
                    f'<rect class="{_BAR_CLASSES[s]}" style="{style}" x="{_n(bx)}" '
                    f'y="{_n(min(yv, y0))}" width="{_n(bar_w)}" height="{_n(abs(y0 - yv))}">'
                    f"<title>{tip}</title></rect>"
                )
            order += 1
        cx = left + (c + 0.5) * group_w
        if rotate:
            ty = plot_bottom + 14
            tip = f"<title>{_esc(category)}</title>" if shown_cats[c] != category else ""
            out.append(
                f'<text class="c-label" x="{_n(cx + 4)}" y="{_n(ty)}" text-anchor="end" '
                f'transform="rotate(-{_ROT_DEG} {_n(cx + 4)} {_n(ty)})">'
                f"{tip}{_esc(shown_cats[c])}</text>"
            )
        else:
            lines = wrapped[c]
            spans = "".join(
                f'<tspan x="{_n(cx)}" y="{_n(plot_bottom + 18 + i * 15)}">'
                f"{_esc(line)}{_gap(i, lines)}</tspan>"
                for i, line in enumerate(lines)
            )
            out.append(f'<text class="c-label" text-anchor="middle">{spans}</text>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# Time series


def _change_points(points: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """The first point, each point whose value differs from the one before, the last."""
    kept = [points[0]]
    for prev, point in pairwise(points):
        if point[1] != prev[1]:
            kept.append(point)
    if len(points) > 1 and kept[-1] is not points[-1]:
        kept.append(points[-1])
    return kept


def _time_chart(
    points: list[tuple[str, float]],
    *,
    label: str,
    value_format: Callable[[float], str],
    x_tick_format: Callable[[str], str | None],
    steps: bool,
    band: tuple[float, float, str] | None = None,
    date_format: Callable[[str], str] | None = None,
) -> str:
    if not points:
        raise ValueError("a time chart needs at least one point")
    days = [date.fromisoformat(d).toordinal() for d, _ in points]
    vals = [v for _, v in points]
    lo, hi = min(vals), max(vals)
    if band:
        lo, hi = min(lo, band[0]), max(hi, band[1])
    pad = (hi - lo) * 0.08 if hi > lo else (abs(hi) * 0.1 or 1.0)
    # Padding must not push an all-positive series (a rate, a price) below
    # zero: an axis running to -2% under a policy rate reads as a claim.
    floor = lo - pad if lo < 0 or lo - pad >= 0 else 0.0
    ticks = _ticks(floor, hi + pad)
    tick_labels = [value_format(t) for t in ticks]
    last_label = value_format(vals[-1])

    height = 300.0
    top = 14.0
    plot_bottom = height - 30
    left = max(_mono_w(t) for t in tick_labels) + 14
    right = WIDTH - _mono_w(last_label) - 20
    x = _scale(days[0], days[-1], left, right)
    y = _scale(ticks[0], ticks[-1], plot_bottom, top)

    out = [_open(height, label)]
    for t, shown in zip(ticks, tick_labels, strict=True):
        yt = y(t)
        cls = "c-grid c-base" if t == 0 else "c-grid"
        out.append(
            f'<line class="{cls}" x1="{_n(left)}" y1="{_n(yt)}" x2="{_n(right)}" y2="{_n(yt)}"/>'
        )
        out.append(_text(left - 8, yt + 3.8, shown, "c-axis", "end"))

    if band:
        b_lo, b_hi, b_label = band
        out.append(
            f'<rect class="c-band" x="{_n(left)}" y="{_n(y(b_hi))}" width="{_n(right - left)}" '
            f'height="{_n(y(b_lo) - y(b_hi))}"/>'
        )
        out.append(_text(right - 6, y(b_lo) - 6, b_label, "c-band-label", "end"))

    # X ticks: a run of points with the same label (every day of a January in
    # daily data) gets one tick, at its first point; ticks too close to the
    # previous one are dropped so labels never overlap.
    prev_label: str | None = None
    prev_edge = -math.inf
    for (d, _), day in zip(points, days, strict=True):
        tick = x_tick_format(d)
        if tick is None or tick == prev_label:
            prev_label = tick
            continue
        prev_label = tick
        xt = x(day)
        half = _mono_w(tick) / 2
        if xt - half < prev_edge + 8:
            continue
        prev_edge = xt + half
        out.append(
            f'<line class="c-grid" x1="{_n(xt)}" y1="{_n(plot_bottom)}" '
            f'x2="{_n(xt)}" y2="{_n(plot_bottom + 5)}"/>'
        )
        out.append(_text(xt, plot_bottom + 18, tick, "c-axis", "middle"))

    if steps:
        reduced = _change_points(points)
        rx = [x(date.fromisoformat(d).toordinal()) for d, _ in reduced]
        ry = [y(v) for _, v in reduced]
        parts = [f"M{_n(rx[0])} {_n(ry[0])}"]
        for i in range(1, len(reduced)):
            parts.append(f"H{_n(rx[i])}")
            if _n(ry[i]) != _n(ry[i - 1]):
                parts.append(f"V{_n(ry[i])}")
    else:
        parts = [
            f"{'M' if i == 0 else 'L'}{_n(x(day))} {_n(y(v))}"
            for i, (day, v) in enumerate(zip(days, vals, strict=True))
        ]
    out.append(f'<path class="c-line" pathLength="1" d="{"".join(parts)}"/>')

    hover = _change_points(points) if steps else points
    for d, v in hover:
        hx, hy = x(date.fromisoformat(d).toordinal()), y(v)
        out.append(
            f'<circle class="c-hit" cx="{_n(hx)}" cy="{_n(hy)}" r="9">'
            f"<title>{_esc(date_format(d) if date_format else d)}: {_esc(value_format(v))}</title>"
            "</circle>"
        )

    xe, ye = x(days[-1]), y(vals[-1])
    out.append(f'<circle class="c-ring" cx="{_n(xe)}" cy="{_n(ye)}" r="5"/>')
    out.append(f'<circle class="c-dot c-end" cx="{_n(xe)}" cy="{_n(ye)}" r="5"/>')
    out.append(_text(xe + 10, ye + 4, last_label, "c-value c-end"))
    out.append("</svg>")
    return "".join(out)


def line_chart(
    points: list[tuple[str, float]],
    *,
    label: str,
    value_format: Callable[[float], str],
    x_tick_format: Callable[[str], str | None],
    band: tuple[float, float, str] | None = None,
    date_format: Callable[[str], str] | None = None,
) -> str:
    """A time series as one ``c-line`` path, x proportional to time.

    ``points`` are (ISO date, value) in time order. An x tick goes at each
    point for which ``x_tick_format`` returns a label; the last point gets a
    pulsing ``c-dot`` and its value. ``band`` (low, high, label) shades a
    range behind the line, such as an inflation target. ``date_format``
    writes each point's date in its tooltip (the ISO date by default).
    """
    return _time_chart(
        points,
        label=label,
        value_format=value_format,
        x_tick_format=x_tick_format,
        steps=False,
        band=band,
        date_format=date_format,
    )


@responsive
def lines_chart(
    series: list[tuple[str, str, list[tuple[str, float]]]],
    *,
    label: str,
    value_format: Callable[[float], str],
    x_tick_format: Callable[[str], str | None],
    date_format: Callable[[str], str],
) -> str:
    """Several monthly series on one scale: (CSS class, name, points), all of the same dates.

    The page names the lines in a legend of its own; each month has one hover target
    listing every series, so no line hides another's values.
    """
    dates = [d for d, _ in series[0][2]]
    if len(dates) < 2 or any([d for d, _ in points] != dates for _, _, points in series):
        raise ValueError("lines_chart needs the same dates, two or more, in every series")
    values = [v for _, _, points in series for _, v in points]
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.08 or 1.0
    ticks = _ticks(lo - pad if lo < 0 or lo - pad >= 0 else 0.0, hi + pad)
    shown = [value_format(t) for t in ticks]
    top, bottom, height = 14.0, 270.0, 300.0
    left, right = max(_mono_w(t) for t in shown) + 14, WIDTH - 14.0
    days = [date.fromisoformat(d).toordinal() for d in dates]
    x = _scale(days[0], days[-1], left, right)
    y = _scale(ticks[0], ticks[-1], bottom, top)
    out = [_open(height, label)]
    for t, text in zip(ticks, shown, strict=True):
        cls = "c-grid c-base" if t == 0 else "c-grid"
        out.append(
            f'<line class="{cls}" x1="{_n(left)}" y1="{_n(y(t))}" x2="{_n(right)}" y2="{_n(y(t))}"/>'
        )
        out.append(_text(left - 8, y(t) + 3.8, text, "c-axis", "end"))
    for d, day in zip(dates, days, strict=True):
        tick = x_tick_format(d)
        if tick:
            out.append(_text(x(day), bottom + 18, tick, "c-axis", "middle"))
    for cls, _, points in series:
        path = "".join(
            f"{'L' if i else 'M'}{_n(x(day))} {_n(y(v))}"
            for i, (day, (_, v)) in enumerate(zip(days, points, strict=True))
        )
        out.append(f'<path class="c-lines {cls}" d="{path}"/>')
    slot = (right - left) / (len(days) - 1)
    for i, (d, day) in enumerate(zip(dates, days, strict=True)):
        listed = "; ".join(f"{name} {value_format(points[i][1])}" for _, name, points in series)
        out.append(
            f'<rect class="c-hit" x="{_n(x(day) - slot / 2)}" y="{_n(top)}" width="{_n(slot)}" '
            f'height="{_n(bottom - top)}"><title>{_esc(date_format(d))}: {_esc(listed)}</title></rect>'
        )
    out.append("</svg>")
    return "".join(out)


def step_chart(
    points: list[tuple[str, float]],
    *,
    label: str,
    value_format: Callable[[float], str],
    x_tick_format: Callable[[str], str | None],
    date_format: Callable[[str], str] | None = None,
) -> str:
    """Like line_chart, drawn as steps (for a rate that changes on given days).

    Daily points are reduced to their change points first, so ~3,000 days
    of a policy rate become a path of a few dozen segments.
    """
    return _time_chart(
        points,
        label=label,
        value_format=value_format,
        x_tick_format=x_tick_format,
        steps=True,
        date_format=date_format,
    )


# ---------------------------------------------------------------------------
# Scatter

_PT_CLASSES = ("c-pt", "c-pt-2")


def scatter_chart(
    points: list[tuple[float, float, int, int, str]],
    *,
    series: list[str],
    label: str,
    x_format: Callable[[float], str],
    y_format: Callable[[float], str],
    x_title: str,
    y_title: str,
) -> str:
    """Dots at (x, y), one colour per series (at most two).

    Each point is (x, y, series index, count, tooltip). Identical points are
    passed once with their count, and the dot's area grows with it, so a
    stack of sixteen cards at one price reads as one large dot.
    """
    if not points:
        raise ValueError("scatter_chart needs at least one point")
    if len(series) > len(_PT_CLASSES):
        raise ValueError(f"scatter_chart draws at most {len(_PT_CLASSES)} series")
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    x_ticks = _ticks(min(0.0, min(xs)), max(xs))
    y_ticks = _ticks(min(ys), max(ys))
    y_labels = [y_format(t) for t in y_ticks]

    height = 340.0
    top = 44.0
    bottom = height - 48
    left = max(_mono_w(t) for t in y_labels) + 16
    right = WIDTH - 16
    x = _scale(x_ticks[0], x_ticks[-1], left, right)
    y = _scale(y_ticks[0], y_ticks[-1], bottom, top)

    out = [_open(height, label)]
    key_x = left
    for i, name in enumerate(series):
        out.append(f'<circle class="{_PT_CLASSES[i]}" cx="{_n(key_x + 5)}" cy="10" r="5"/>')
        out.append(_text(key_x + 15, 14, name, "c-legend"))
        key_x += 15 + _mono_w(name) + 22
    out.append(_text(left, 32, y_title, "c-axis"))
    for t, shown in zip(y_ticks, y_labels, strict=True):
        yt = y(t)
        out.append(
            f'<line class="c-grid" x1="{_n(left)}" y1="{_n(yt)}" x2="{_n(right)}" y2="{_n(yt)}"/>'
        )
        out.append(_text(left - 8, yt + 3.8, shown, "c-axis", "end"))
    for t in x_ticks:
        xt = x(t)
        out.append(
            f'<line class="c-grid" x1="{_n(xt)}" y1="{_n(bottom)}" x2="{_n(xt)}" y2="{_n(bottom + 5)}"/>'
        )
        out.append(_text(xt, bottom + 18, x_format(t), "c-axis", "middle"))
    out.append(_text((left + right) / 2, bottom + 38, x_title, "c-axis", "middle"))

    # Larger dots first, so small ones stay on top and hoverable.
    order = sorted(range(len(points)), key=lambda k: -points[k][3])
    for i, k in enumerate(order):
        px, py, s_idx, count, tip = points[k]
        r = min(4.5 * math.sqrt(count), 16.0)
        out.append(
            f'<circle class="{_PT_CLASSES[s_idx]}" style="--i:{i}" cx="{_n(x(px))}" '
            f'cy="{_n(y(py))}" r="{_n(r)}"><title>{_esc(tip)}</title></circle>'
        )
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# Horizontal bars on a log scale


def hbar_chart(
    rows: list[tuple[str, float]],
    *,
    label: str,
    value_format: Callable[[float], str],
    log: bool = True,
    tick_format: Callable[[float], str] | None = None,
) -> str:
    """One horizontal bar per (label, value), the value printed at its end.

    With ``log`` (the default) the scale is log10, for counts that span orders
    of magnitude (fifteen thousand series beside fifty portals), and each
    gridline is a power of ten; otherwise it is linear from zero.
    ``tick_format`` labels the gridlines when they need a shorter form than
    the values (1k, 1M), and defaults to ``value_format``.
    """
    if not rows or any(v <= 0 for _, v in rows):
        raise ValueError("hbar_chart needs positive values")
    label_col = min(max(_label_w(name) for name, _ in rows), 250.0)
    left = label_col + 16
    values = [value_format(v) for _, v in rows]
    right = WIDTH - max(_mono_w(v) for v in values) - 16
    top = 8.0
    row_h = 30.0
    bottom = top + row_h * len(rows)
    height = bottom + 26
    if log:
        decades = max(1, math.ceil(math.log10(max(v for _, v in rows))))
        x = _scale(0, decades, left, right)
        grid = [(float(d), 10.0**d) for d in range(decades + 1)]
    else:
        ticks = _ticks(0.0, max(v for _, v in rows))
        x = _scale(0, ticks[-1], left, right)
        grid = [(t, t) for t in ticks]

    def position(v: float) -> float:
        return x(math.log10(v)) if log else x(v)

    out = [_open(height, label)]
    for at, shown_tick in grid:
        xt = x(at)
        out.append(
            f'<line class="c-grid" x1="{_n(xt)}" y1="{_n(top)}" x2="{_n(xt)}" y2="{_n(bottom)}"/>'
        )
        out.append(
            _text(xt, bottom + 18, (tick_format or value_format)(shown_tick), "c-axis", "middle")
        )
    for i, ((name, v), shown) in enumerate(zip(rows, values, strict=True)):
        yc = top + i * row_h + row_h / 2
        w = position(v) - left
        out.append(_text(left - 10, yc + 4.2, _truncate(name, 40), "c-label", "end"))
        out.append(
            f'<rect class="c-hbar" style="--i:{i}" x="{_n(left)}" y="{_n(yc - 8)}" '
            f'width="{_n(max(w, 1.0))}" height="16"><title>{_esc(f"{name}: {shown}")}</title></rect>'
        )
        out.append(_text(left + w + 8, yc + 4, shown, "c-value"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# The square: names inscribed around two rounded squares, the tools as
# segments along a square track, a centre figure

SQUARE = 640.0  # the square's viewBox
_SQUARE_CHAR = 0.54  # an average glyph of the inscription (text sans, tracked), in em
# Corner radius of the outermost rule. Inner squares keep the bands an even
# width by shrinking it by their inset, down to a sharp corner.
_SQUARE_CORNER = 110.0
_SQUARE_EDGE = 312.0


def _corner(half: float) -> float:
    return max(0.0, _SQUARE_CORNER - (_SQUARE_EDGE - half))


def _rounded_square(c: float, half: float, r: float) -> str:
    """A closed rounded square, clockwise from the middle of the top: a band's rule."""
    t, b, left, right = c - half, c + half, c - half, c + half
    arc = (lambda x, y: f" A{_n(r)},{_n(r)} 0 0,1 {_n(x)},{_n(y)}") if r else (lambda x, y: "")
    return (
        f"M{_n(c)},{_n(t)} L{_n(right - r)},{_n(t)}{arc(right, t + r)}"
        f" L{_n(right)},{_n(b - r)}{arc(right - r, b)}"
        f" L{_n(left + r)},{_n(b)}{arc(left, b - r)}"
        f" L{_n(left)},{_n(t + r)}{arc(left + r, t)} Z"
    )


def _track_point(c: float, half: float, s: float) -> tuple[float, float]:
    """The point ``s`` along a sharp square, clockwise from the middle of the top."""
    side = 2 * half
    s %= 4 * side
    if s < half:
        return c + s, c - half
    s -= half
    if s < side:
        return c + half, c - half + s
    s -= side
    if s < side:
        return c + half - s, c + half
    s -= side
    if s < side:
        return c - half, c + half - s
    return c - half + (s - side), c - half


def _track_path(c: float, half: float, s0: float, s1: float) -> str:
    """The stretch of the sharp square track from ``s0`` to ``s1``, through its corners."""
    points = [_track_point(c, half, s0)]
    points += [
        _track_point(c, half, k) for k in (half, 3 * half, 5 * half, 7 * half) if s0 < k < s1
    ]
    points.append(_track_point(c, half, s1))
    return "M" + " L".join(f"{_n(x)},{_n(y)}" for x, y in points)


def _straight_runs(half: float, s0: float, s1: float) -> list[tuple[float, float, int]]:
    """(start, end, side) of each straight part of [s0, s1]; sides 0-3 are top, right, bottom, left."""
    bounds = [(0.0, half, 0), (half, 3 * half, 1), (3 * half, 5 * half, 2)]
    bounds += [(5 * half, 7 * half, 3), (7 * half, 8 * half, 0)]
    runs = []
    for lo, hi, side in bounds:
        a, b = max(s0, lo), min(s1, hi)
        if b > a:
            runs.append((a, b, side))
    return runs


def _loop_length(half: float, r: float) -> float:
    """The length of _rounded_square(): four sides less the corners, plus four quarter circles."""
    return 8 * half - (8 - 2 * math.pi) * r


def _inscription(
    ident: str, names: list[str], half: float, cls: str, seconds: float
) -> tuple[list[str], str]:
    """(defs paths, text) for names set on one closed rounded square, turning.

    The names run once round the loop, clockwise, and the loop turns:
    ``seconds`` is one revolution, negative for the other way. The text is
    drawn twice on the same path, one copy a full lap behind the other, so
    that as the start offset advances by one lap the pair covers the loop
    with no seam. The font size fills the path at the usual letter
    spacing; textLength closes the rest. Glyphs stand on the outer side of
    the path, so the baseline sits inside the band's centre line by a third
    of the size. A non-breaking dot pads the join, since SVG drops ordinary
    spaces at the ends of a text.
    """
    sep = " · "
    line = sep.join(names) + " · "
    r = _corner(half)
    total = _loop_length(half, r)
    size = min(max(total / (len(line) * _SQUARE_CHAR), 7.0), 15.0)
    inset = size * 0.33
    h = half - inset
    rr = max(0.0, r - inset)
    lap = _loop_length(h, rr)
    c = SQUARE / 2
    pid = f"{ident}-loop"
    defs = [f'<path id="{pid}" d="{_rounded_square(c, h, rr)}"/>']
    forward = seconds > 0
    dur = abs(seconds)
    texts = []
    for behind in (False, True):
        # The second copy sits a lap away from the first: behind it when the
        # loop turns forward, ahead of it when it turns back.
        start = 0.0 if not behind else -lap if forward else lap
        end = start + (lap if forward else -lap)
        texts.append(
            f'<text class="{cls}" data-band="{ident}" style="font-size:{_n(size)}px">'
            f'<textPath href="#{pid}" startOffset="{_n(start)}" textLength="{_n(lap)}" lengthAdjust="spacing">'
            f'<animate attributeName="startOffset" from="{_n(start)}" to="{_n(end)}" '
            f'dur="{_n(dur)}s" repeatCount="indefinite"/>'
            f"{_esc(line)}</textPath></text>"
        )
    return defs, "".join(texts)


def _stack_label(
    name: str, count: str, width: float, height: float
) -> tuple[float, list[str]] | None:
    """(font size, lines) setting ``name`` word-wrapped over ``count`` inside
    width x height, from 12px down to 9px; None when nothing that size fits."""
    for size in (12.0, 11.0, 10.0, 9.0):
        per_line = int(width / (size * _TEXT_CHAR))
        rows: list[str] = []
        for word in name.split():
            if rows and len(rows[-1]) + 1 + len(word) <= per_line:
                rows[-1] += f" {word}"
            else:
                rows.append(word)
        rows.append(count)
        if max(map(len, rows)) <= per_line and len(rows) * size * 1.15 <= height:
            return size, rows
    return None


def square_chart(
    outer: list[str],
    inner: list[str],
    arcs: list[tuple[str, str, int]],
    *,
    centre: str,
    centre_lines: tuple[str, str],
    label: str,
    ident: str = "square",
    centre_art: str | None = None,
) -> str:
    """The case-study finale: one square for everything the server reaches.

    ``outer`` and ``inner`` are inscribed around two bands (the federal
    publishers, then the provinces and cities). ``arcs`` are (short label,
    full label, count), laid clockwise from the middle of the top along a
    square track in the order given, each as long as its share of the count
    and labelled on its longest straight run where the label fits: upright
    on the top and bottom, turned on the sides; a segment too short for one
    line stacks its name over its count. The centre shows ``centre_art`` (an
    inline ``<svg>``) when given, else ``centre`` over two short lines.
    """
    if not outer or not arcs or any(n <= 0 for _, _, n in arcs):
        raise ValueError("square_chart needs names and positive segment counts")
    c = SQUARE / 2
    safe = _esc(label)
    out = [
        (
            f'<svg class="chart square" data-chart="" viewBox="0 0 {_n(SQUARE)} {_n(SQUARE)}" '
            f'role="img" aria-label="{safe}" preserveAspectRatio="xMidYMid meet"><title>{safe}</title>'
        )
    ]
    defs: list[str] = []
    body: list[str] = []

    # Two inscription bands, each between two thin rules.
    bands = [
        (outer, 293.0, (276.0, 312.0), "sq-script", 240.0),
        (inner, 252.0, (236.0, 268.0), "sq-script-2", -320.0),
    ]
    for n, (names, half, (lo, hi), cls, seconds) in enumerate(bands):
        if not names:
            continue
        paths, text = _inscription(f"{ident}-script-{n}", names, half, cls, seconds)
        defs.extend(paths)
        body.append(
            f'<path class="sq-rule" d="{_rounded_square(c, hi, _corner(hi))}"/>'
            f'<path class="sq-rule" d="{_rounded_square(c, lo, _corner(lo))}"/>'
            f'<g class="sq-fade">{text}</g>'
        )

    # Segments: each as long as its share, a small gap between neighbours.
    half, width = 184.0, 52.0
    perimeter = 8 * half
    gap = perimeter * 1.4 / 360
    total = sum(n for _, _, n in arcs)
    usable = perimeter - gap * len(arcs)
    pos = gap / 2
    labels: list[str] = []
    size = 12.0
    for i, (short, full, count) in enumerate(arcs):
        s0, s1 = pos, pos + usable * count / total
        pos = s1 + gap
        body.append(
            f'<path class="sq-arc" style="--i:{i}" pathLength="1" '
            f'd="{_track_path(c, half, s0, s1)}" stroke-width="{_n(width)}">'
            f"<title>{_esc(f'{full} ({count})')}</title></path>"
        )
        a, b, side = max(_straight_runs(half, s0, s1), key=lambda run: run[1] - run[0])
        room = b - a
        x, y = _track_point(c, half, (a + b) / 2)
        turn = {1: 90, 3: -90}.get(side, 0)
        named = f"{short} {count}"
        spin = f' transform="rotate({turn} {_n(x)} {_n(y)})"' if turn else ""
        if len(named) * size * _TEXT_CHAR + 12 <= room:
            labels.append(
                _text(
                    x, y + size * 0.35, named, "sq-arc-label", "middle", f' style="--i:{i}"{spin}'
                )
            )
            continue
        # A short segment stacks its name over its count, smaller, rather
        # than showing a bare number; one with no room for that has no label.
        lines = _stack_label(short, str(count), room - 12, width - 10)
        if lines is None:
            continue
        line_size, rows = lines
        lead = line_size * 1.15
        top = y - lead * (len(rows) - 1) / 2 + line_size * 0.35
        spans = "".join(
            f'<tspan x="{_n(x)}" y="{_n(top + k * lead)}">{_esc(row)}{_gap(k, rows)}</tspan>'
            for k, row in enumerate(rows)
        )
        labels.append(
            f'<text class="sq-arc-label" text-anchor="middle" style="--i:{i};font-size:{_n(line_size)}px"'
            f"{spin}>{spans}</text>"
        )

    out.append("<defs>" + "".join(defs) + "</defs>")
    out.extend(body)
    out.extend(labels)
    if centre_art:
        # The logo in the hollow, fading in with the inscriptions.
        side = 220.0
        art = centre_art.replace(
            "<svg ",
            f'<svg x="{_n(c - side / 2)}" y="{_n(c - side / 2)}" width="{_n(side)}" '
            f'height="{_n(side)}" aria-hidden="true" ',
            1,
        )
        out.append(f'<g class="sq-fade sq-logo">{art}</g>')
    else:
        out.append(_text(c, c + 14, centre, "sq-n", "middle", ' data-count=""'))
        out.append(_text(c, c + 46, centre_lines[0], "sq-sub", "middle"))
        out.append(_text(c, c + 68, centre_lines[1], "sq-sub", "middle"))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# The data behind a chart, as a table
#
# A chart is one role="img" with a label, so a screen reader never reaches
# the per-mark <title> tooltips. with_table() follows each chart with its
# numbers in a closed <details> ("Show the data"), linked from the <svg> by
# aria-details. The *_rows() helpers take the chart's own inputs and value
# formatters, so the table cannot drift from what is drawn.

Cell = str
Rows = list[list[Cell]]


def with_table(
    svg: str,
    *,
    ident: str,
    summary: str,
    caption: str,
    head: Sequence[str],
    rows: Rows,
) -> str:
    """``svg`` followed by a ``<details>`` holding its data table.

    ``ident`` must be unique on the page; the first column is a label and
    the others are numbers (set right-aligned by charts.css). ``caption``
    names the table, and says so when the rows summarise the drawn series.
    """
    if not rows:
        raise ValueError("with_table needs at least one row")
    if any(len(row) != len(head) for row in rows):
        raise ValueError("every row needs one cell per heading")
    if not svg.startswith("<svg "):
        raise ValueError("with_table takes a chart from this module")
    # Every drawing links the table: responsive() emits a wide and a narrow
    # copy, and on a phone the narrow one is the one a screen reader meets.
    linked = svg.replace('<svg class="chart', f'<svg aria-details="{_esc(ident)}" class="chart')
    heads = "".join(
        f'<th scope="col"{"" if i == 0 else ' class="num"'}>{_esc(h)}</th>'
        for i, h in enumerate(head)
    )
    body = "".join(
        f'<tr><th scope="row">{_esc(row[0])}</th>'
        + "".join(f'<td class="num">{_esc(cell)}</td>' for cell in row[1:])
        + "</tr>"
        for row in rows
    )
    return (
        f'{linked}<details class="chart-data" id="{_esc(ident)}"><summary>{_esc(summary)}</summary>'
        f'<div class="table-wrap"><table class="chart-table"><caption>{_esc(caption)}</caption>'
        f"<thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div></details>"
    )


def ci_rows(
    rows: list[tuple[str, float, float, float]], value_format: Callable[[float], str]
) -> Rows:
    """ci_chart's rows: name, estimate, low, high."""
    return [
        [name, value_format(est), value_format(min(lo, hi)), value_format(max(lo, hi))]
        for name, est, lo, hi in rows
    ]


def bar_rows(
    categories: list[str],
    series: list[tuple[str, list[float | None]]],
    value_format: Callable[[float], str],
    missing: str = "–",
) -> Rows:
    """grouped_bars' data: one row per category, one column per series."""
    return [
        [category] + [missing if vals[c] is None else value_format(vals[c]) for _, vals in series]  # type: ignore[arg-type]
        for c, category in enumerate(categories)
    ]


def time_rows(
    points: list[tuple[str, float]],
    value_format: Callable[[float], str],
    date_format: Callable[[str], str] | None = None,
    *,
    steps: bool = False,
) -> Rows:
    """A time series' points; for a step chart only the days it changes."""
    shown = _change_points(points) if steps else points
    return [[date_format(d) if date_format else d, value_format(v)] for d, v in shown]


def yearly_rows(points: list[tuple[str, float]], value_format: Callable[[float], str]) -> Rows:
    """A long series summarised by calendar year: average, lowest, highest."""
    years: dict[str, list[float]] = {}
    for d, v in points:
        years.setdefault(d[:4], []).append(v)
    return [
        [
            year,
            value_format(sum(vals) / len(vals)),
            value_format(min(vals)),
            value_format(max(vals)),
        ]
        for year, vals in years.items()
    ]


def scatter_rows(
    points: list[tuple[float, float, int, int, str]],
    series: list[str],
    x_format: Callable[[float], str],
    y_format: Callable[[float], str],
) -> Rows:
    """scatter_chart's points by series, then x, then y: series, x, y, count."""
    ordered_points = sorted(points, key=lambda p: (p[2], p[0], p[1]))
    return [[series[s], x_format(x), y_format(y), str(n)] for x, y, s, n, _ in ordered_points]


def square_rows(arcs: list[tuple[str, str, int]], count_format: Callable[[float], str]) -> Rows:
    """square_chart's segments: the full label and its count."""
    return [[full, count_format(count)] for _, full, count in arcs]
