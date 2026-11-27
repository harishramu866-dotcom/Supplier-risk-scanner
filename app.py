"""Streamlit dashboard for the supplier risk scanner.

Tab 1 reads every finished report from reports/ and renders an overview
(metric cards, a risk donut, a table) plus a per-supplier detail view. Tab 2
runs a new scan with live progress and saves its report to reports/.

Colors come from dashboard_style.py and the theme from .streamlit/config.toml.
Run: streamlit run app.py
"""

import hashlib
import html
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import plotly.graph_objects as go
import streamlit as st

from dashboard_style import (
    ACCENT,
    RISK_LEVELS,
    RISK_PALETTE,
    STATUS_TO_RISK,
    risk_border,
    risk_fill,
    risk_level,
    risk_solid,
    risk_text,
)
from risk_scanner.context import clean_context
from risk_scanner.scan_runner import ScanRunner

APP_DIR = Path(__file__).resolve().parent
REPORTS_DIR = APP_DIR / "reports"

CATEGORY_ORDER = ["labor", "environmental", "sanctions", "financial", "legal"]

AVATAR_PALETTE = [
    "#ef4444", "#f97316", "#f59e0b", "#84cc16", "#22c55e",
    "#14b8a6", "#06b6d4", "#3b82f6", "#6366f1", "#8b5cf6",
    "#d946ef", "#ec4899",
]

CONFIDENCE_COLORS = {
    "High": {"bg": "#e0e7ff", "text": "#3730a3"},
    "Medium": {"bg": "#eef2ff", "text": "#4338ca"},
    "Low": {"bg": "#f3f4f6", "text": "#6b7280"},
}

IDENTITY_STYLES = {
    "Confirmed": {
        "bg": "#dbeafe", "text": "#1e40af", "border": "1px solid #93c5fd",
        "label": "✓ Identity confirmed",
    },
    "Ambiguous": {
        "bg": "#ffedd5", "text": "#9a3412", "border": "2px solid #f97316",
        "label": "⚠ Identity ambiguous — needs verification",
    },
    "Unverified": {
        "bg": "#f3f4f6", "text": "#4b5563", "border": "1px dashed #9ca3af",
        "label": "? Identity unverified",
    },
}

CONTEXT_FIELDS = [
    ("country", "Country"),
    ("city", "City"),
    ("industry", "Industry"),
    ("website_domain", "Website"),
    ("parent_company", "Parent company"),
]

# Surfaces use translucent grays so they read on both the light and the dark theme.
CARD_BORDER = "1px solid rgba(127,127,127,.28)"
CARD_BG = "rgba(127,127,127,.07)"
LABEL_STYLE = "font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;opacity:.65;"

NO_FINDINGS_TEXT = {
    "Unknown": "Could not be verified: no usable findings.",
    "Clear": "Checked: nothing found.",
}


def escape_text(text: str) -> str:
    """HTML-escape text and neutralize '$' (Streamlit's markdown renders $..$ as LaTeX math)
    before embedding LLM- or JSON-sourced text into markdown or raw HTML."""
    return html.escape(str(text), quote=True).replace("$", "&#36;")


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def initials(name: str) -> str:
    words = [w for w in name.split() if w]
    return "".join(w[0].upper() for w in words[:2]) or "?"


def color_for_name(name: str) -> str:
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()
    return AVATAR_PALETTE[int(digest, 16) % len(AVATAR_PALETTE)]


def avatar_html(name: str, size: int = 40, font_size: int = 16) -> str:
    color = color_for_name(name)
    return (
        f'<div style="width:{size}px;height:{size}px;border-radius:50%;'
        f'background:{color};display:flex;align-items:center;justify-content:center;'
        f'color:white;font-weight:600;font-size:{font_size}px;flex-shrink:0;">'
        f'{escape_text(initials(name))}</div>'
    )


def risk_badge_html(risk: str, compact: bool = False) -> str:
    """The risk badge. compact drops the ' - needs verification' wording for tight table cells;
    the hatched fill, dashed border and warning icon still set Unknown apart from Low."""
    level = risk_level(risk)
    if level == "Unknown":
        label = "⚠ Unknown" if compact else "⚠ Unknown — needs verification"
    else:
        label = level
    title = ' title="Unknown: needs verification"' if level == "Unknown" else ""
    return (
        f'<span{title} style="background:{risk_fill(level)};color:{risk_text(level)};border:{risk_border(level)};'
        f'padding:3px 12px;border-radius:12px;font-weight:600;font-size:13px;white-space:nowrap;'
        f'display:inline-flex;align-items:center;gap:6px;">'
        f'<span style="width:8px;height:8px;border-radius:50%;background:{risk_solid(level)};'
        f'display:inline-block;"></span>{label}</span>'
    )


def status_badge_html(status: str) -> str:
    level = STATUS_TO_RISK.get(status, "Unknown")
    label = "⚠ Unknown" if level == "Unknown" else status
    return (
        f'<span style="background:{risk_fill(level)};color:{risk_text(level)};border:{risk_border(level)};'
        f'padding:2px 11px;border-radius:999px;font-weight:600;font-size:12px;white-space:nowrap;">'
        f'{label}</span>'
    )


def identity_badge_html(status: str) -> str:
    style = IDENTITY_STYLES.get(status, IDENTITY_STYLES["Unverified"])
    return (
        f'<span style="background:{style["bg"]};color:{style["text"]};border:{style["border"]};'
        f'padding:3px 12px;border-radius:12px;font-weight:600;font-size:13px;'
        f'white-space:nowrap;">{style["label"]}</span>'
    )


def context_chips_html(context: dict) -> str:
    """One chip per supplier_context field that has a value; '' when there are none."""
    chips = []
    for key, label in CONTEXT_FIELDS:
        value = context.get(key)
        if isinstance(value, str) and value.strip():
            chips.append(
                f'<span style="background:rgba(127,127,127,.16);color:inherit;padding:4px 10px;border-radius:8px;'
                f'font-size:13px;"><span style="opacity:.65;">{label}</span> '
                f'<strong>{escape_text(value)}</strong></span>'
            )
    if not chips:
        return ""
    return f'<div style="display:flex;flex-wrap:wrap;gap:8px;">{"".join(chips)}</div>'


def confidence_badge_html(confidence: str) -> str:
    c = CONFIDENCE_COLORS.get(confidence, CONFIDENCE_COLORS["Low"])
    return (
        f'<span style="background:{c["bg"]};color:{c["text"]};padding:2px 8px;'
        f'border-radius:8px;font-size:11px;font-weight:600;white-space:nowrap;">'
        f'{confidence} confidence</span>'
    )


def source_domain(url) -> str:
    """'https://www.reuters.com/a/b' -> 'reuters.com'. Falls back to 'source'."""
    host = urlparse(str(url)).netloc.lower().removeprefix("www.")
    return host or "source"


def safe_href(url) -> str:
    """Only http(s) links are clickable; anything else (javascript:, data:, ...) becomes '#'."""
    return str(url).strip() if urlparse(str(url).strip()).scheme in ("http", "https") else "#"


def source_chip_html(finding: dict) -> str:
    """A link chip: the source's domain plus the finding's confidence."""
    confidence = finding.get("confidence", "Low")
    c = CONFIDENCE_COLORS.get(confidence, CONFIDENCE_COLORS["Low"])
    href = escape_text(safe_href(finding.get("source", "")))
    return (
        f'<a href="{href}" target="_blank" rel="noopener noreferrer" '
        f'style="display:inline-flex;align-items:center;gap:8px;text-decoration:none;color:inherit;'
        f'border:1px solid rgba(127,127,127,.4);border-radius:999px;padding:2px 3px 2px 11px;font-size:.78rem;">'
        f'{escape_text(source_domain(finding.get("source", "")))} ↗'
        f'<span style="background:{c["bg"]};color:{c["text"]};border-radius:999px;padding:1px 9px;'
        f'font-weight:600;font-size:.72rem;">{escape_text(confidence)}</span></a>'
    )


@st.cache_data
def load_reports(mtime_key: float) -> list[dict]:
    """mtime_key busts the cache when reports/ changes (see call site)."""
    reports = []
    for path in sorted(REPORTS_DIR.glob("*.json")):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        data["_path"] = str(path)
        reports.append(data)
    return reports


def reports_mtime_key() -> float:
    if not REPORTS_DIR.exists():
        return 0.0
    return max((p.stat().st_mtime for p in REPORTS_DIR.glob("*.json")), default=0.0)


def metric_card_html(label: str, value: int, border: str, note: str = "") -> str:
    return (
        f'<div style="border:{CARD_BORDER};border-left:{border};border-radius:14px;background:{CARD_BG};'
        f'padding:16px 20px;"><div style="{LABEL_STYLE}">{label}</div>'
        f'<div style="font-size:2.3rem;font-weight:700;line-height:1.15;">{value}</div>'
        f'<div style="font-size:.82rem;opacity:.65;min-height:1.2em;">{note}</div></div>'
    )


def risk_counts(reports: list[dict]) -> dict:
    return {level: sum(1 for r in reports if risk_level(r.get("overall_risk")) == level) for level in RISK_LEVELS}


def risk_donut(reports: list[dict]):
    """A donut of how many reports sit at each risk level, or None when there are no reports."""
    counts = risk_counts(reports)
    present = [level for level in RISK_LEVELS if counts[level]]
    if not present:
        return None

    unknown = RISK_PALETTE["Unknown"]
    figure = go.Figure(
        go.Pie(
            labels=present,
            values=[counts[level] for level in present],
            hole=0.62,
            sort=False,
            direction="clockwise",
            textinfo="value",
            textfont={"size": 15, "color": "#ffffff"},
            hovertemplate="%{label}: %{value} supplier(s)<extra></extra>",
            marker={
                "colors": [risk_solid(level) for level in present],
                "line": {"color": "rgba(0,0,0,0)", "width": 2},
                # Unknown is hatched so it cannot be read as one of the flat risk colors.
                "pattern": {
                    "shape": ["/" if level == "Unknown" else "" for level in present],
                    "fgcolor": [risk_solid(level) for level in present],
                    "bgcolor": [unknown["soft"] if level == "Unknown" else risk_solid(level) for level in present],
                    "size": 7,
                    "solidity": 0.5,
                },
            },
        )
    )
    figure.update_layout(
        height=290,
        margin={"l": 8, "r": 8, "t": 8, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "x": 0.5, "xanchor": "center", "y": -0.02},
        annotations=[
            {"text": f"<b>{sum(counts.values())}</b><br>scanned", "x": 0.5, "y": 0.5,
             "showarrow": False, "font": {"size": 18}}
        ],
    )
    return figure


def render_overview(reports: list[dict]) -> None:
    st.subheader("Supplier Reports")

    counts = risk_counts(reports)
    total = len(reports)
    high_note = f"{round(100 * counts['High'] / total)}% of scanned suppliers" if total else ""

    c1, c2, c3 = st.columns(3)
    c1.markdown(metric_card_html("Total scanned", total, f"5px solid {ACCENT}", "supplier reports"), unsafe_allow_html=True)
    c2.markdown(metric_card_html("High risk", counts["High"], risk_border("High", 5), high_note), unsafe_allow_html=True)
    c3.markdown(
        metric_card_html("Unknown risk", counts["Unknown"], risk_border("Unknown", 5), "needs verification"),
        unsafe_allow_html=True,
    )

    st.write("")
    chart_col, table_col = st.columns([1, 2], gap="large")

    with chart_col:
        st.markdown(f'<div style="{LABEL_STYLE}">Risk levels</div>', unsafe_allow_html=True)
        st.plotly_chart(risk_donut(reports), theme="streamlit", width="stretch", config={"displayModeBar": False})

    with table_col:
        selected_risk = st.selectbox("Filter by risk level", ["All", *RISK_LEVELS])
        filtered = reports if selected_risk == "All" else [r for r in reports if risk_level(r.get("overall_risk")) == selected_risk]

        if not filtered:
            st.info("No suppliers match this filter.")
            return

        widths = [3.4, 1.9, 1.7, 1]
        header = st.columns(widths)
        header[0].markdown("**Supplier**")
        header[1].markdown("**Risk**")
        header[2].markdown("**Scanned**")

        st.markdown('<hr style="margin:4px 0 8px 0;">', unsafe_allow_html=True)

        for report in filtered:
            name = report.get("supplier_name", "Unknown supplier")
            row = st.columns(widths, vertical_alignment="center")
            row[0].markdown(
                f'<div style="display:flex;align-items:center;gap:12px;min-width:0;">'
                f'{avatar_html(name, size=36, font_size=14)}'
                f'<strong style="min-width:0;line-height:1.25;">{escape_text(name)}</strong></div>',
                unsafe_allow_html=True,
            )
            row[1].markdown(risk_badge_html(report.get("overall_risk", "Unknown"), compact=True), unsafe_allow_html=True)
            row[2].write(report.get("search_date", "—"))
            if row[3].button("View", key=f"view_{report['_path']}"):
                st.session_state.selected_report_path = report["_path"]
                st.session_state.view = "detail"
                st.rerun()


def render_detail(reports: list[dict]) -> None:
    report = next((r for r in reports if r["_path"] == st.session_state.selected_report_path), None)
    if report is None:
        st.session_state.view = "overview"
        st.rerun()
        return

    if st.button("← Back to overview"):
        st.session_state.view = "overview"
        st.rerun()

    st.write("")
    render_report_body(report)


def header_badges_html(report: dict) -> str:
    """Risk badge, plus the identity badge for reports that have an identity check."""
    badges = risk_badge_html(report.get("overall_risk", "Unknown"))
    identity = report.get("identity_check")
    if isinstance(identity, dict) and identity:
        badges += identity_badge_html(identity.get("status", "Unverified"))
    return f'<div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">{badges}</div>'


def hero_html(report: dict) -> str:
    """Large avatar, name, risk and identity badges, and the filters (context) the scan used.

    Reports saved before the identity check existed have neither field and simply omit that part.
    """
    name = report.get("supplier_name", "Unknown supplier")
    identity = as_dict(report.get("identity_check"))
    context = as_dict(report.get("supplier_context"))

    searched_with = ""
    if identity or context:
        chips = context_chips_html(context)
        note = escape_text(identity.get("note", "")) if identity.get("status") != "Ambiguous" else ""
        if not chips:
            chips = f'<span style="font-size:.85rem;opacity:.7;">{note or "No supplier context was supplied."}</span>'
            note = ""
        searched_with = (
            f'<div style="margin-top:14px;"><div style="{LABEL_STYLE}margin-bottom:5px;">Searched with</div>{chips}'
            + (f'<div style="margin-top:6px;font-size:.85rem;opacity:.7;">{note}</div>' if note else "")
            + "</div>"
        )

    return (
        '<div style="display:flex;gap:24px;align-items:center;flex-wrap:wrap;padding:26px 28px;border-radius:18px;'
        f'border:{CARD_BORDER};background:linear-gradient(135deg,rgba(79,70,229,.15),rgba(127,127,127,.05));">'
        f'{avatar_html(name, size=92, font_size=34)}'
        '<div style="min-width:240px;flex:1;">'
        f'<div style="font-size:2rem;font-weight:700;line-height:1.2;">{escape_text(name)}</div>'
        f'<div style="margin-top:10px;">{header_badges_html(report)}</div>'
        f'{searched_with}'
        f'<div style="margin-top:12px;font-size:.85rem;opacity:.65;">Scanned on {escape_text(report.get("search_date", "unknown date"))}</div>'
        '</div></div>'
    )


def summary_html(report: dict) -> str:
    """The summary in a highlighted box whose left edge carries the report's risk color."""
    level = risk_level(report.get("overall_risk"))
    summary = escape_text(report.get("summary", "No summary available."))
    return (
        f'<div style="padding:18px 22px;border-radius:14px;background:rgba(79,70,229,.09);'
        f'border:{CARD_BORDER};border-left:{risk_border(level, 6)};">'
        f'<div style="{LABEL_STYLE}margin-bottom:6px;">Summary</div>'
        f'<div style="font-size:1.07rem;line-height:1.65;">{summary}</div></div>'
    )


def callout_html(kind: str, title: str, text: str) -> str:
    """A boxed note. 'warning' is amber; anything else is neutral gray."""
    color, background, icon = (
        ("#f59e0b", "rgba(245,158,11,.15)", "⚠") if kind == "warning" else ("#6b7280", "rgba(127,127,127,.10)", "ℹ")
    )
    return (
        f'<div style="margin-top:14px;padding:14px 18px;border-radius:12px;background:{background};'
        f'border:1px solid {color}66;border-left:5px solid {color};">'
        f'<div style="font-weight:700;margin-bottom:3px;">{icon} {escape_text(title)}</div>'
        f'<div style="line-height:1.55;">{text}</div></div>'
    )


def has_unknown_category(report: dict) -> bool:
    categories = as_dict(report.get("categories"))
    return any(as_dict(categories.get(name)).get("status", "Unknown") == "Unknown" for name in CATEGORY_ORDER)


def completeness_html(report: dict) -> str:
    """The completeness note: amber when any category is Unknown, neutral otherwise."""
    note = report.get("data_completeness_note")
    if not note:
        return ""
    kind = "warning" if has_unknown_category(report) else "neutral"
    return callout_html(kind, "Data completeness", escape_text(note))


def category_card_html(name: str, data: dict) -> str:
    status = data.get("status", "Unknown")
    level = STATUS_TO_RISK.get(status, "Unknown")
    findings = [f for f in (data.get("findings") or []) if isinstance(f, dict)]

    if findings:
        body = "".join(
            f'<div style="padding:10px 0;border-top:1px solid rgba(127,127,127,.2);">'
            f'<div style="font-size:.93rem;line-height:1.5;">{escape_text(f.get("claim", ""))}</div>'
            f'<div style="margin-top:7px;">{source_chip_html(f)}</div></div>'
            for f in findings
        )
        count = f'{len(findings)} finding{"s" if len(findings) != 1 else ""}'
    else:
        body = f'<div style="font-size:.9rem;opacity:.7;padding-top:6px;">{NO_FINDINGS_TEXT.get(status, "No findings.")}</div>'
        count = ""

    return (
        f'<div style="border:{CARD_BORDER};border-left:{risk_border(level, 6)};border-radius:14px;'
        f'background:{CARD_BG};padding:16px 20px;">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:4px;">'
        f'<div style="font-size:1.12rem;font-weight:700;">{escape_text(name.capitalize())}</div>'
        f'{status_badge_html(status)}</div>'
        f'<div style="font-size:.8rem;opacity:.6;min-height:1.1em;margin-bottom:4px;">{count}</div>'
        f'{body}</div>'
    )


def category_grid_html(report: dict) -> str:
    categories = as_dict(report.get("categories"))
    cards = "".join(category_card_html(name, as_dict(categories.get(name))) for name in CATEGORY_ORDER)
    return f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:16px;">{cards}</div>'


def render_report_body(report: dict) -> None:
    st.markdown(hero_html(report), unsafe_allow_html=True)
    st.write("")
    st.markdown(summary_html(report), unsafe_allow_html=True)
    st.markdown(completeness_html(report), unsafe_allow_html=True)

    identity = as_dict(report.get("identity_check"))
    if identity.get("status") == "Ambiguous":
        st.markdown(
            callout_html("warning", "Identity needs verification", escape_text(identity.get("note", ""))),
            unsafe_allow_html=True,
        )

    st.write("")
    st.markdown("#### Categories")
    st.markdown(category_grid_html(report), unsafe_allow_html=True)


def render_supplier_reports_tab() -> None:
    if "view" not in st.session_state:
        st.session_state.view = "overview"
    if "selected_report_path" not in st.session_state:
        st.session_state.selected_report_path = None

    reports = load_reports(reports_mtime_key())

    if not reports:
        st.info("No reports found in reports/ yet. Run scripts/run_report.py to generate one.")
        return

    if st.session_state.view == "detail" and st.session_state.selected_report_path:
        render_detail(reports)
    else:
        render_overview(reports)


@st.cache_resource
def get_scan_runner() -> ScanRunner:
    """One runner shared by every session, so only one paid scan can run at a time."""
    return ScanRunner()


def render_scan_progress(runner: ScanRunner) -> None:
    job = runner.job
    if job is None:
        return

    name = escape_text(job.supplier_name)
    label = {"running": f"Scanning {name}...", "done": f"Scan of {name} complete", "error": f"Scan of {name} failed"}
    state = {"running": "running", "done": "complete", "error": "error"}
    with st.status(label[job.status], state=state[job.status], expanded=True):
        st.code("\n".join(job.lines()) or "Starting the scan...", language=None, wrap_lines=True)

    if job.status == "running":
        return

    # The form and the Supplier Reports tab were drawn while the scan was still running,
    # so redraw the whole page once: this re-enables Run scan and lists the new report.
    if st.session_state.get("scan_finalized_job") != job.id:
        st.session_state.scan_finalized_job = job.id
        load_reports.clear()
        st.rerun()

    if job.status == "error":
        st.error(escape_text(job.error))
        st.caption("The trace above shows how far the scan got. Nothing was saved to reports/.")
        return

    report = job.report
    st.success(f"Scan complete. The report was saved as {Path(job.report_path).name}.")
    st.markdown(header_badges_html(report), unsafe_allow_html=True)
    st.write("")
    st.markdown(summary_html(report), unsafe_allow_html=True)
    st.write("")
    if st.button("Open full report", key=f"open_{job.id}"):
        st.session_state.scan_open_report_path = str(REPORTS_DIR / Path(job.report_path).name)
        st.rerun()


def render_new_scan_tab() -> None:
    runner = get_scan_runner()

    open_path = st.session_state.get("scan_open_report_path")
    if open_path:
        report = next((r for r in load_reports(reports_mtime_key()) if r["_path"] == open_path), None)
        if report is not None:
            if st.button("← Back to New Scan"):
                st.session_state.scan_open_report_path = None
                st.rerun()
            st.write("")
            render_report_body(report)
            return
        st.session_state.scan_open_report_path = None

    running = runner.is_running()
    st.subheader("New Scan")

    with st.form("new_scan_form"):
        name = st.text_input("Supplier name (required)", key="scan_name", disabled=running)
        left, right = st.columns(2)
        country = left.text_input("Country", key="scan_country", disabled=running)
        city = right.text_input("City", key="scan_city", disabled=running)
        industry = left.text_input("Industry", key="scan_industry", disabled=running)
        domain = right.text_input("Website domain", key="scan_domain", placeholder="example.com", disabled=running)
        parent = st.text_input("Parent company", key="scan_parent", disabled=running)
        submitted = st.form_submit_button("Run scan", type="primary", disabled=running)
        st.caption("Each scan uses paid API calls.")

    if submitted:
        if not name.strip():
            st.error("Please enter a supplier name before running a scan.")
        else:
            context = clean_context({
                "country": country, "city": city, "industry": industry,
                "website_domain": domain, "parent_company": parent,
            })
            if runner.start(name.strip(), context) is None:
                st.warning("A scan is already running. Wait for it to finish before starting another.")
            else:
                st.rerun()

    if runner.job is not None:
        st.write("")
        polling = st.fragment(render_scan_progress, run_every=1.0 if running else None)
        polling(runner)


def main() -> None:
    # The scan writes to output/ and reports/ relative to the working directory,
    # so pin it to the project folder no matter where Streamlit was launched from.
    os.chdir(APP_DIR)
    st.set_page_config(page_title="Supplier Risk Scanner", layout="wide")
    st.title("Supplier Risk Scanner")

    tab1, tab2 = st.tabs(["Supplier Reports", "New Scan"])
    with tab1:
        render_supplier_reports_tab()
    with tab2:
        render_new_scan_tab()


if __name__ == "__main__":
    main()
