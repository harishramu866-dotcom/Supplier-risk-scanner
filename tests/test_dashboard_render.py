"""Renders the real dashboard headlessly against the reports saved in reports/ (read only)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parent.parent / "app.py"


def open_app() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not at.exception
    return at


def all_markdown(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


def test_the_overview_has_metric_cards_a_donut_and_the_report_table():
    at = open_app()
    text = all_markdown(at)
    assert "Total scanned" in text and "High risk" in text and "Unknown risk" in text
    assert len(at.get("plotly_chart")) == 1
    assert [b for b in at.button if b.label == "View"]


def test_every_saved_report_opens_in_the_detail_view_including_older_formats():
    keys = [b.key for b in open_app().button if b.label == "View"]
    assert keys, "there should be at least one saved report"
    for key in keys:
        at = open_app()
        at.button(key=key).click().run()
        assert not at.exception
        text = all_markdown(at)
        assert "Summary" in text and "Categories" in text and "display:grid" in text
        assert text.count("border-left:") >= 6  # the summary box and five category cards
