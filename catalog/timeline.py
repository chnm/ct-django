"""Records-over-time chart data for the database pages.

Pure Python: turns records into one labelled row per circulation phase, each a
histogram of 5-year bars, for the SVG partial in templates/database/_swimlane.html
so the template holds no arithmetic. Records whose dates span more than one bar
are drawn as pale bands behind the bars instead, so they never cover the bars.

A row is one record in one circulation phase: anything with id, start, end
(integer years or None), approximate, date_display and circulation (a phase
code or None). A record with two phases is two rows; counts are per record.
"""

from dataclasses import dataclass, field
from math import ceil, floor


@dataclass(frozen=True)
class Phase:
    code: str | None
    label: str
    hex: str
    text_class: str
    bg_class: str


PHASES: dict[str, Phase] = {
    "pr": Phase(
        "pr", "Production", "#3a6b52", "text-madras-green", "bg-tag-green"
    ),
    "td": Phase(
        "td",
        "Trade & Distribution",
        "#9a7328",
        "text-madras-gold",
        "bg-tag-gold",
    ),
    "co": Phase(
        "co", "Consumption", "#9c3a2e", "text-madras-red", "bg-tag-red"
    ),
}
UNASSIGNED = Phase(None, "Unassigned", "#9a978c", "text-sub", "bg-paper-2")
# circulation_stage term labels in the catalog -> phase codes
PHASE_BY_LABEL = {p.label: code for code, p in PHASES.items()}


def phase_for(code):
    return PHASES.get(code, UNASSIGNED)


def is_approximate(item):
    """Anything but a stated single year: circa, ranges, decades, centuries, inferred dates."""
    return item.date_precision != "year" or item.date_certainty == "inferred"


@dataclass
class Bin:
    start: int
    end: int
    count: int
    x: float
    w: float
    y: float
    h: float
    highlighted: bool = False
    dimmed: bool = False


@dataclass
class Span:
    record_id: str
    year_text: str
    start: int
    end: int
    x: float
    w: float
    highlighted: bool = False
    dimmed: bool = False


@dataclass
class Lane:
    code: str
    label: str
    hex: str
    count: int
    y_label: float
    y_top: float
    y_base: float
    row_h: float
    bins: list[Bin] = field(default_factory=list)
    spans: list[Span] = field(default_factory=list)


@dataclass
class Tick:
    x: float
    label: str


@dataclass
class Timeline:
    lanes: list[Lane]
    ticks: list[Tick]
    domain: tuple[int, int]
    width: int
    height: int
    gutter: int
    plot_right: int
    axis_y: float
    placed: int
    total: int
    undated: int
    unassigned: int
    band: tuple[float, float] | None
    band_width: float | None
    selected: tuple[int, int] | None
    selection: tuple[float, float] | None


WIDTH, GUTTER, RIGHT_PAD = 1000, 12, 12
COMPACT_WIDTH, COMPACT_GUTTER, COMPACT_RIGHT_PAD = 400, 8, 8  # drawn about 1:1 in the record page sidebar
TOP = 4
AXIS_H = 26
BIN = 5
DEFAULT_DOMAIN = (1700, 1900)
MIN_SPAN = 50


def _domain(spans):
    if not spans:
        return DEFAULT_DOMAIN
    lo = floor(min(s for s, _ in spans) / 10) * 10
    hi = floor(max(e for _, e in spans) / 10) * 10 + 10  # the last year's bar fits inside
    if hi - lo < MIN_SPAN:
        mid = (lo + hi) / 2
        lo, hi = int(mid - MIN_SPAN / 2), int(mid + MIN_SPAN / 2)
    return lo, hi


def _tick_step(lo, hi):
    span = hi - lo
    if span > 300:
        return 100
    if span > 100:
        return 50
    return 10


def _ticks(lo, hi, x):
    step = _tick_step(lo, hi)
    first = ceil(lo / step) * step
    # Skip inner ticks within half a step of either end so their labels don't collide.
    inner = [
        v for v in range(first, hi + 1, step) if lo + step / 2 <= v <= hi - step / 2
    ]
    values = [lo] + inner + [hi]
    return [Tick(x(v), str(v)) for v in values]


def build_timeline(records, highlight_id=None, compact=False, selected=None):
    """selected: the (lo, hi) year range the table is filtered to, drawn as the brush."""
    label_h, row_h, gap, bar_gap = (13, 26, 6, 0.5) if compact else (16, 44, 10, 1)
    width, gutter, right_pad = (
        (COMPACT_WIDTH, COMPACT_GUTTER, COMPACT_RIGHT_PAD)
        if compact
        else (WIDTH, GUTTER, RIGHT_PAD)
    )
    parsed = []  # (record, start, end)
    all_ids, undated, unassigned = set(), set(), set()
    for r in records:
        all_ids.add(r.id)
        if r.circulation not in PHASES:
            unassigned.add(r.id)
            continue
        if r.start is None:
            undated.add(r.id)
            continue
        parsed.append((r, r.start, max(r.end if r.end is not None else r.start, r.start)))

    lo, hi = _domain([(s, e) for _, s, e in parsed])
    plot_right = width - right_pad

    def x(year):
        year = min(max(year, lo), hi)
        return round(gutter + (year - lo) / (hi - lo) * (plot_right - gutter), 1)

    def outside(s, e):
        return selected is not None and (e < selected[0] or s > selected[1])

    # Records within one bar are counted; longer dates become bands.
    counts = {}  # (phase, bin start) -> record ids
    spans = {code: [] for code in PHASES}
    for r, s, e in parsed:
        if s // BIN == e // BIN:
            counts.setdefault((r.circulation, s // BIN * BIN), set()).add(r.id)
        else:
            spans[r.circulation].append((r, s, e))
    max_count = max((len(ids) for ids in counts.values()), default=1)

    lanes = []
    band = band_width = None
    y = TOP
    for code, phase in PHASES.items():
        members = {r.id for r, _, _ in parsed if r.circulation == code}
        y_base = y + label_h + row_h
        lane = Lane(code=code, label=phase.label, hex=phase.hex, count=len(members),
                    y_label=y + label_h - 4, y_top=y + label_h, y_base=y_base, row_h=row_h)  # fmt: skip
        for (c, start), ids in sorted(counts.items()):
            if c != code:
                continue
            h = max(round(len(ids) / max_count * row_h, 1), 2)
            highlighted = highlight_id in ids
            lane.bins.append(
                Bin(start=start, end=start + BIN - 1, count=len(ids),
                    x=round(x(start) + bar_gap / 2, 1),
                    w=round(max(x(start + BIN) - x(start) - bar_gap, 1), 1),
                    y=round(y_base - h, 1), h=h, highlighted=highlighted,
                    dimmed=(highlight_id is not None and not highlighted)
                    or outside(start, start + BIN - 1))  # fmt: skip
            )
        for r, s, e in spans[code]:
            highlighted = r.id == highlight_id
            lane.spans.append(
                Span(record_id=r.id, year_text=r.date_display or f"{s}–{e}", start=s,
                     end=e, x=x(s), w=round(x(e + 1) - x(s), 1), highlighted=highlighted,
                     dimmed=(highlight_id is not None and not highlighted) or outside(s, e))  # fmt: skip
            )
        lanes.append(lane)
        y = y_base + gap

    for r, s, e in parsed:
        if r.id == highlight_id:
            band = (x(s), x(e + 1))
            band_width = max(round(band[1] - band[0], 1), 3)
            break

    selection = None
    if selected is not None:
        selection = (x(selected[0]), round(x(selected[1] + 1) - x(selected[0]), 1))

    axis_y = y - gap
    return Timeline(
        lanes=lanes,
        ticks=_ticks(lo, hi, x),
        domain=(lo, hi),
        width=width,
        height=round(axis_y + AXIS_H),
        gutter=gutter,
        plot_right=plot_right,
        axis_y=axis_y,
        placed=len({r.id for r, _, _ in parsed}),
        total=len(all_ids),
        undated=len(undated),
        unassigned=len(unassigned - {r.id for r, _, _ in parsed}),
        band=band,
        band_width=band_width,
        selected=selected,
        selection=selection,
    )
