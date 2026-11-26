"""The full scan, start to finish. The command line and the dashboard both call run_scan."""

import os

from risk_scanner.iterative_scan import iterative_scan
from risk_scanner.report import assemble_report, save_report
from risk_scanner.research_agent import agent_scan
from risk_scanner.validation import validate_report


def run_scan(supplier_name: str, context: dict | None = None, log=print, researcher: str | None = None) -> tuple[dict, str]:
    """Research, score, summarize, and save the report.

    researcher picks how the supplier is researched: "agent" (the model decides what to search,
    the default) or "loop" (the older fixed search-and-retry loop). When it is not given, the
    SCAN_RESEARCHER environment variable decides, so the two can be compared without changing
    any calling code.

    Every progress line goes through `log`. The report is validated before it is saved,
    so a scan that fails partway never leaves a report behind. Returns (report, report_path).
    """
    researcher = researcher or os.environ.get("SCAN_RESEARCHER", "agent")
    if researcher == "agent":
        research = agent_scan
    elif researcher == "loop":
        research = iterative_scan
    else:
        raise ValueError(f"Unknown researcher {researcher!r}: use 'agent' or 'loop'.")

    log(f"Researcher: {researcher}")
    result = research(supplier_name, context, log=log)

    log("\n=== Scoring and writing the summary ===")
    report = assemble_report(
        supplier_name,
        result["categories"],
        supplier_context=result.get("supplier_context"),
        identity_check=result["identity_check"],
    )

    addendum = result.get("completeness_addendum")
    if addendum:
        report["data_completeness_note"] = f"{report['data_completeness_note'].rstrip()} {addendum}"
        validate_report(report)

    path = save_report(report)
    log(f"Overall risk: {report['overall_risk']}")
    log(f"Saved report to {path}")
    return report, path
