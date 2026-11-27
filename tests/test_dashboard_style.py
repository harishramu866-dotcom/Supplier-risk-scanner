"""The dashboard's look: one risk palette, the theme file, and the HTML each part is built from."""

import tomllib
from pathlib import Path

import pytest

from app import (
    CATEGORY_ORDER,
    category_card_html,
    category_grid_html,
    completeness_html,
    hero_html,
    metric_card_html,
    risk_badge_html,
    risk_donut,
    safe_href,
    source_chip_html,
    source_domain,
    status_badge_html,
    summary_html,
)
from dashboard_style import (
    ACCENT,
    HATCH,
    RISK_LEVELS,
    RISK_PALETTE,
    risk_border,
    risk_fill,
    risk_level,
    risk_solid,
    risk_text,
)

ROOT = Path(__file__).resolve().parent.parent


def report(**overrides):
    base = {
        "supplier_name": "Acme Corp",
        "search_date": "2026-11-26",
        "overall_risk": "High",
        "summary": "Acme has a serious labor finding.",
        "data_completeness_note": "All five categories were checked.",
        "categories": {name: {"status": "Clear", "findings": []} for name in CATEGORY_ORDER},
    }
    base.update(overrides)
    return base


def luminance(hex_color: str) -> float:
    channels = [int(hex_color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


# --- the one risk palette -------------------------------------------------------------------


def test_each_risk_level_has_its_own_colors():
    assert set(RISK_PALETTE) == set(RISK_LEVELS) == {"High", "Medium", "Low", "Unknown"}
    assert len({p["solid"] for p in RISK_PALETTE.values()}) == 4
    assert len({p["soft"] for p in RISK_PALETTE.values()}) == 4


def test_unknown_is_hatched_and_dashed_while_every_other_level_is_flat_and_solid():
    assert risk_fill("Unknown") == HATCH and "repeating-linear-gradient" in HATCH
    assert "dashed" in risk_border("Unknown")
    for level in ("High", "Medium", "Low"):
        assert risk_fill(level) == RISK_PALETTE[level]["soft"]
        assert "solid" in risk_border(level) and "dashed" not in risk_border(level)


def test_unknown_differs_from_low_in_every_part_of_the_style():
    assert risk_fill("Unknown") != risk_fill("Low")
    assert risk_border("Unknown") != risk_border("Low")
    assert risk_solid("Unknown") != risk_solid("Low")
    assert risk_text("Unknown") != risk_text("Low")


def test_an_unrecognised_level_is_treated_as_unknown():
    assert risk_level("Extreme") == "Unknown" and risk_level(None) == "Unknown"
    assert risk_fill("Extreme") == HATCH


def test_the_risk_badge_marks_unknown_as_needing_verification_and_never_looks_like_low():
    unknown, low = risk_badge_html("Unknown"), risk_badge_html("Low")
    assert "needs verification" in unknown and "repeating-linear-gradient" in unknown and "dashed" in unknown
    assert "repeating-linear-gradient" not in low and "dashed" not in low
    assert unknown != low


def test_the_compact_unknown_badge_is_shorter_but_still_hatched_dashed_and_explained():
    compact = risk_badge_html("Unknown", compact=True)
    assert "needs verification" not in compact.split(">")[-2] and "⚠ Unknown" in compact
    assert "repeating-linear-gradient" in compact and "dashed" in compact
    assert 'title="Unknown: needs verification"' in compact


def test_status_pills_use_the_same_palette():
    assert risk_fill("High") in status_badge_html("Flagged")
    assert risk_fill("Low") in status_badge_html("Clear")
    assert "repeating-linear-gradient" in status_badge_html("Unknown")
    assert status_badge_html("Unknown") != status_badge_html("Clear")


# --- the theme file -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def theme():
    return tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]


def test_the_theme_defines_light_and_dark_with_a_font_and_an_accent(theme):
    assert theme["font"]
    for mode in ("light", "dark"):
        assert {"primaryColor", "backgroundColor", "secondaryBackgroundColor", "textColor"} <= set(theme[mode])


def test_the_light_theme_is_light_and_the_dark_theme_is_dark(theme):
    assert luminance(theme["light"]["backgroundColor"]) > 0.8
    assert luminance(theme["dark"]["backgroundColor"]) < 0.05


def test_text_is_easy_to_read_on_both_backgrounds(theme):
    for mode in ("light", "dark"):
        assert contrast(theme[mode]["textColor"], theme[mode]["backgroundColor"]) >= 7
        assert contrast(theme[mode]["textColor"], theme[mode]["secondaryBackgroundColor"]) >= 7
        assert contrast(theme[mode]["primaryColor"], theme[mode]["backgroundColor"]) >= 3


def test_the_accent_is_not_a_risk_color(theme):
    assert theme["light"]["primaryColor"] == ACCENT
    assert ACCENT not in {p["solid"] for p in RISK_PALETTE.values()}


def test_streamlits_own_palette_matches_the_risk_palette(theme):
    assert theme["redColor"] == RISK_PALETTE["High"]["solid"]
    assert theme["orangeColor"] == RISK_PALETTE["Medium"]["solid"]
    assert theme["greenColor"] == RISK_PALETTE["Low"]["solid"]
    assert theme["grayColor"] == RISK_PALETTE["Unknown"]["solid"]


# --- overview: metric cards and donut -------------------------------------------------------


def test_metric_cards_show_the_label_value_and_note():
    card = metric_card_html("High risk", 7, risk_border("High", 5), "40% of scanned suppliers")
    assert "High risk" in card and ">7<" in card and "40% of scanned suppliers" in card
    assert risk_solid("High") in card


def test_the_unknown_metric_card_has_a_dashed_edge():
    assert "dashed" in metric_card_html("Unknown risk", 1, risk_border("Unknown", 5), "needs verification")


def test_the_donut_has_a_slice_per_level_in_use_with_palette_colors():
    reports = [report(overall_risk=r) for r in ("High", "High", "Low", "Unknown")]
    figure = risk_donut(reports)
    pie = figure.to_dict()["data"][0]
    assert list(pie["labels"]) == ["High", "Low", "Unknown"]
    assert list(pie["values"]) == [2, 1, 1]
    assert list(pie["marker"]["colors"]) == [risk_solid(level) for level in pie["labels"]]
    assert pie["hole"] > 0.5


def test_the_donut_hatches_only_the_unknown_slice():
    reports = [report(overall_risk=r) for r in ("High", "Medium", "Low", "Unknown")]
    pie = risk_donut(reports).to_dict()["data"][0]
    assert list(pie["marker"]["pattern"]["shape"]) == ["", "", "", "/"]


def test_the_donut_counts_unrecognised_levels_as_unknown_and_shows_the_total():
    figure = risk_donut([report(overall_risk="Extreme"), report(overall_risk="High")])
    pie = figure.to_dict()["data"][0]
    assert dict(zip(pie["labels"], pie["values"])) == {"High": 1, "Unknown": 1}
    assert "<b>2</b>" in figure.to_dict()["layout"]["annotations"][0]["text"]


def test_there_is_no_donut_without_reports():
    assert risk_donut([]) is None


# --- detail: hero, summary, completeness note -----------------------------------------------


def test_an_old_report_without_identity_or_context_gets_a_plain_hero():
    hero = hero_html(report())
    assert "Acme Corp" in hero and "High" in hero and "Scanned on 2026-11-26" in hero
    assert "Identity" not in hero and "Searched with" not in hero


def test_a_new_report_shows_the_identity_badge_and_the_filters_it_was_scanned_with():
    hero = hero_html(report(
        supplier_context={"country": "Taiwan", "website_domain": "acme.com"},
        identity_check={"status": "Confirmed", "note": "The domain matches."},
    ))
    assert "Identity confirmed" in hero and "Searched with" in hero
    assert "Taiwan" in hero and "acme.com" in hero and "The domain matches." in hero


def test_a_report_scanned_without_context_says_so():
    hero = hero_html(report(identity_check={"status": "Unverified", "note": ""}))
    assert "Identity unverified" in hero and "No supplier context was supplied." in hero


def test_an_ambiguous_identity_is_flagged_in_the_hero():
    hero = hero_html(report(identity_check={"status": "Ambiguous", "note": "Two firms."}))
    assert "Identity ambiguous — needs verification" in hero


def test_the_hero_escapes_names_and_dollar_signs():
    hero = hero_html(report(supplier_name="<script>alert(1)</script> $5 Ltd"))
    assert "<script>" not in hero and "&lt;script&gt;" in hero and "$" not in hero


def test_the_summary_box_takes_its_edge_from_the_risk_level():
    assert risk_border("High", 6) in summary_html(report(overall_risk="High"))
    unknown_box = summary_html(report(overall_risk="Unknown"))
    assert risk_border("Unknown", 6) in unknown_box and "dashed" in unknown_box
    assert "Acme has a serious labor finding." in unknown_box


def test_the_completeness_note_is_amber_when_any_category_is_unknown():
    categories = {name: {"status": "Clear", "findings": []} for name in CATEGORY_ORDER}
    categories["sanctions"] = {"status": "Unknown", "findings": []}
    assert "#f59e0b" in completeness_html(report(categories=categories))


def test_the_completeness_note_is_neutral_when_nothing_is_unknown():
    html = completeness_html(report())
    assert "#f59e0b" not in html and "All five categories were checked." in html


def test_a_missing_category_counts_as_unknown_for_the_note():
    assert "#f59e0b" in completeness_html(report(categories={"labor": {"status": "Clear", "findings": []}}))


def test_no_note_means_no_box():
    assert completeness_html(report(data_completeness_note="")) == ""


# --- detail: category cards and source chips ------------------------------------------------

FLAGGED = {
    "status": "Flagged",
    "findings": [
        {"claim": "Workers struck.", "source": "https://www.reuters.com/a/b", "confidence": "High"},
        {"claim": "A union alleged unpaid <b>wages</b> of $5.", "source": "https://union.example.org/x", "confidence": "Low"},
    ],
}


def test_a_flagged_card_has_a_solid_red_left_border_a_pill_and_a_findings_count():
    card = category_card_html("labor", FLAGGED)
    assert f"border-left:{risk_border('High', 6)}" in card
    assert "Labor" in card and "Flagged" in card and "2 findings" in card


def test_findings_are_shown_as_source_chips_with_the_domain_and_confidence():
    card = category_card_html("labor", FLAGGED)
    assert "reuters.com ↗" in card and "www.reuters.com ↗" not in card
    assert "union.example.org ↗" in card
    assert 'href="https://www.reuters.com/a/b"' in card
    assert "High" in card and "Low" in card
    assert 'target="_blank"' in card and "noopener" in card


def test_claims_are_escaped():
    card = category_card_html("labor", FLAGGED)
    assert "<b>wages</b>" not in card and "&lt;b&gt;wages&lt;/b&gt;" in card and "$" not in card


def test_unknown_and_clear_cards_look_different_and_explain_themselves():
    unknown = category_card_html("sanctions", {"status": "Unknown", "findings": []})
    clear = category_card_html("sanctions", {"status": "Clear", "findings": []})
    assert "dashed" in unknown and "Could not be verified" in unknown
    assert "dashed" not in clear and "Checked: nothing found." in clear
    assert unknown != clear


def test_one_finding_is_counted_in_the_singular():
    card = category_card_html("legal", {"status": "Flagged", "findings": FLAGGED["findings"][:1]})
    assert "1 finding<" in card


def test_the_grid_has_the_five_categories_in_order():
    grid = category_grid_html(report())
    positions = [grid.index(f">{name.capitalize()}<") for name in CATEGORY_ORDER]
    assert positions == sorted(positions) and "display:grid" in grid


def test_a_report_with_no_categories_still_gives_five_unknown_cards():
    grid = category_grid_html({})
    assert grid.count("Could not be verified") == 5


@pytest.mark.parametrize(
    "url, domain",
    [
        ("https://www.reuters.com/a/b?x=1", "reuters.com"),
        ("http://Example.ORG/page", "example.org"),
        ("not a url", "source"),
        ("", "source"),
        (None, "source"),
    ],
)
def test_source_domain(url, domain):
    assert source_domain(url) == domain


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,hi", "//evil.example", "", None])
def test_only_web_links_are_clickable(url):
    assert safe_href(url) == "#"
    assert 'href="#"' in source_chip_html({"source": url, "confidence": "High"})


def test_web_links_are_kept():
    assert safe_href("https://example.com/a") == "https://example.com/a"
    assert safe_href("http://example.com") == "http://example.com"


def test_html_blocks_are_single_lines_so_markdown_cannot_turn_them_into_code():
    blocks = [
        hero_html(report(identity_check={"status": "Confirmed", "note": "ok"}, supplier_context={"country": "X"})),
        summary_html(report()),
        completeness_html(report()),
        category_grid_html(report(categories={"labor": FLAGGED})),
        metric_card_html("Total", 3, "5px solid red", "n"),
    ]
    assert all("\n" not in block for block in blocks)
