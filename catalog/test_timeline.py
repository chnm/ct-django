from types import SimpleNamespace

from catalog.timeline import (
    PHASE_BY_LABEL,
    PHASES,
    UNASSIGNED,
    build_timeline,
    is_approximate,
    phase_for,
)


def rec(id, start, end=None, circulation="pr", approximate=False):
    return SimpleNamespace(
        id=id,
        start=start,
        end=end,
        approximate=approximate,
        date_display=str(start),
        circulation=circulation,
    )


def test_phase_lookup():
    assert phase_for("td").label == "Trade & Distribution"
    assert phase_for(None) is UNASSIGNED
    assert phase_for("zz") is UNASSIGNED
    assert list(PHASES) == ["pr", "td", "co"]
    assert PHASE_BY_LABEL["Consumption"] == "co"


def test_is_approximate():
    def item(precision, certainty="stated"):
        return SimpleNamespace(date_precision=precision, date_certainty=certainty)

    assert not is_approximate(item("year"))
    assert is_approximate(item("year", "inferred"))
    for precision in ["circa", "range", "circa_range", "decade", "century", None]:
        assert is_approximate(item(precision))


def test_single_years_become_bars_and_longer_dates_become_bands():
    t = build_timeline(
        [rec(1, 1748), rec(2, 1747, 1749, approximate=True),
         rec(3, 1855, 1879, "td", approximate=True)]
    )  # fmt: skip
    prod, trade = t.lanes[0], t.lanes[1]
    assert (prod.code, prod.label, prod.count) == ("pr", "Production", 2)
    (bin_,) = prod.bins  # 1747-1749 stays inside the 1745-1749 bar
    assert (bin_.start, bin_.end, bin_.count) == (1745, 1749, 2)
    assert trade.bins == []
    (span,) = trade.spans
    assert (span.start, span.end) == (1855, 1879) and span.w > 0
    assert t.placed == 3 and t.total == 3


def test_bar_heights_share_one_scale_across_lanes():
    t = build_timeline([rec(1, 1750), rec(2, 1751), rec(3, 1752, circulation="co")])
    (tall,) = t.lanes[0].bins
    (short,) = t.lanes[2].bins
    assert tall.h == t.lanes[0].row_h and short.h == tall.h / 2
    assert tall.y + tall.h == t.lanes[0].y_base


def test_undated_and_unassigned_are_counted_not_drawn():
    t = build_timeline([rec(1, None), rec(2, 1800, circulation=None), rec(3, 1800)])
    assert t.undated == 1
    assert t.unassigned == 1
    assert t.placed == 1
    assert sum(b.count for lane in t.lanes for b in lane.bins) == 1


def test_record_in_two_phases_is_drawn_twice_but_counted_once():
    t = build_timeline(
        [rec("a", 1750, circulation="pr"), rec("a", 1750, circulation="co")]
    )
    assert [len(lane.bins) for lane in t.lanes] == [1, 0, 1]
    assert (t.placed, t.total) == (1, 1)


def test_domain_rounds_outward_to_decades_and_is_at_least_fifty_years():
    t = build_timeline([rec(1, 1748), rec(2, 1752)])
    assert t.domain == (1725, 1775)  # 1740-1760 widened symmetrically to 50
    t = build_timeline([rec(1, 1701), rec(2, 1899)])
    assert t.domain == (1700, 1900)


def test_empty_input_has_default_domain_and_no_bars():
    t = build_timeline([])
    assert t.domain == (1700, 1900)
    assert t.placed == 0 and all(lane.bins == [] for lane in t.lanes)
    assert t.ticks[0].label == "1700" and t.ticks[-1].label == "1900"


def test_ticks_scale_with_domain():
    labels = [k.label for k in build_timeline([rec(1, 600, 699), rec(2, 2022)]).ticks]
    assert labels[0] == "600" and labels[-1] == "2030"
    assert all(
        int(v) % 100 == 0 for v in labels[1:-1]
    )  # century ticks over a wide domain
    assert "1000" in labels and len(labels) <= 20


def test_highlight_dims_others_and_sets_band():
    t = build_timeline(
        [rec(1, 1748), rec(2, 1800, circulation="co"), rec(3, 1700, 1760, "td")],
        highlight_id=2,
    )
    (other,) = t.lanes[0].bins
    (mine,) = t.lanes[2].bins
    (span,) = t.lanes[1].spans
    assert mine.highlighted and not mine.dimmed
    assert other.dimmed and span.dimmed and not other.highlighted
    assert t.band[0] == mine.x - 0.5  # x of 1800; the bar is inset by half its gap
    assert t.band_width >= 3


def test_selected_range_sets_brush_and_dims_outside():
    t = build_timeline(
        [rec(1, 1748), rec(2, 1800), rec(3, 1700, 1760, "td")], selected=(1790, 1810)
    )
    early, late = t.lanes[0].bins
    assert early.dimmed and not late.dimmed
    assert t.lanes[1].spans[0].dimmed
    assert t.selected == (1790, 1810)
    x, w = t.selection
    assert x < late.x and x + w > late.x + late.w
    assert build_timeline([rec(1, 1748)]).selection is None


def test_compact_reduces_height():
    full = build_timeline([rec(1, 1748)])
    compact = build_timeline([rec(1, 1748)], compact=True)
    assert compact.height < full.height
    assert compact.width < full.width
    assert compact.gutter < full.gutter


def test_end_labels_do_not_crowd_inner_ticks():
    labels = [k.label for k in build_timeline([rec(1, 1600), rec(2, 2015)]).ticks]
    assert labels == ["1600", "1700", "1800", "1900", "2020"]
