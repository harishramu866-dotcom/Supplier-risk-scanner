import json
import sys
from pathlib import Path

import pytest

import scripts.run_iterative_scan as cli
from risk_scanner import pipeline
from risk_scanner import report as report_module
from risk_scanner.validation import validate_report

CATEGORIES = {
    name: {"status": "Clear", "findings": []}
    for name in ("labor", "environmental", "sanctions", "financial", "legal")
}
IDENTITY = {"status": "Confirmed", "note": "Domain matches."}
SUMMARY = {"summary": "Nothing found.", "data_completeness_note": "All five categories were checked."}
ADDENDUM = "The scan reached its limit of 20 searches, so some categories may be less thoroughly researched."


def fake_researcher(label, addendum=None):
    def research(name, context, log=print):
        log(f"{label} ran")
        return {
            "supplier_name": name,
            "supplier_context": {"country": "India"},
            "identity_check": IDENTITY,
            "categories": CATEGORIES,
            "completeness_addendum": addendum,
        }

    return research


def must_not_run(*args, **kwargs):
    raise AssertionError("the other researcher must not run")


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Every test works in a temp folder, uses a fake summary, and starts with no SCAN_RESEARCHER set."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SCAN_RESEARCHER", raising=False)
    monkeypatch.setattr(report_module, "generate_summary", lambda *args, **kwargs: SUMMARY)


def test_loop_researcher_saves_a_valid_report_and_logs_every_step(monkeypatch):
    monkeypatch.setattr(pipeline, "iterative_scan", fake_researcher("loop"))
    monkeypatch.setattr(pipeline, "agent_scan", must_not_run)
    lines = []

    report, path = pipeline.run_scan("Acme", {"country": "India"}, log=lines.append, researcher="loop")

    assert Path(path).parent.name == "reports" and Path(path).exists()
    assert json.loads(Path(path).read_text(encoding="utf-8")) == report
    validate_report(report)
    assert report["supplier_context"] == {"country": "India"}
    assert report["identity_check"] == IDENTITY
    assert report["data_completeness_note"] == SUMMARY["data_completeness_note"]
    assert lines[:2] == ["Researcher: loop", "loop ran"]
    assert any(line.startswith("Saved report to") for line in lines)


def test_the_agent_is_the_default_researcher(monkeypatch):
    monkeypatch.setattr(pipeline, "agent_scan", fake_researcher("agent"))
    monkeypatch.setattr(pipeline, "iterative_scan", must_not_run)
    lines = []
    pipeline.run_scan("Acme", None, log=lines.append)
    assert lines[:2] == ["Researcher: agent", "agent ran"]


def test_the_environment_variable_switches_back_to_the_old_loop(monkeypatch):
    monkeypatch.setenv("SCAN_RESEARCHER", "loop")
    monkeypatch.setattr(pipeline, "iterative_scan", fake_researcher("loop"))
    monkeypatch.setattr(pipeline, "agent_scan", must_not_run)
    lines = []
    pipeline.run_scan("Acme", None, log=lines.append)
    assert lines[:2] == ["Researcher: loop", "loop ran"]


def test_an_unknown_researcher_is_refused_before_anything_runs(monkeypatch):
    monkeypatch.setattr(pipeline, "agent_scan", must_not_run)
    monkeypatch.setattr(pipeline, "iterative_scan", must_not_run)
    with pytest.raises(ValueError, match="Unknown researcher"):
        pipeline.run_scan("Acme", None, log=lambda line: None, researcher="magic")


def test_a_cap_note_is_appended_to_the_completeness_note(monkeypatch):
    monkeypatch.setattr(pipeline, "agent_scan", fake_researcher("agent", addendum=ADDENDUM))
    monkeypatch.setattr(pipeline, "iterative_scan", must_not_run)

    report, path = pipeline.run_scan("Acme", None, log=lambda line: None)

    assert report["data_completeness_note"] == f"{SUMMARY['data_completeness_note']} {ADDENDUM}"
    validate_report(report)
    assert json.loads(Path(path).read_text(encoding="utf-8"))["data_completeness_note"].endswith(ADDENDUM)


def test_a_scan_that_fails_before_the_report_is_valid_saves_no_report(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "agent_scan", fake_researcher("agent"))
    monkeypatch.setattr(pipeline, "iterative_scan", must_not_run)

    def broken_summary(*args, **kwargs):
        raise ValueError("model returned something unusable")

    monkeypatch.setattr(report_module, "generate_summary", broken_summary)
    with pytest.raises(ValueError):
        pipeline.run_scan("Acme", None, log=lambda line: None)
    assert not (tmp_path / "reports").exists()


def test_the_command_line_calls_the_same_function_as_the_dashboard(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "run_scan", lambda name, context: calls.append((name, context)))
    monkeypatch.setattr(sys, "argv", ["run_iterative_scan", "Acme", "--country", "India", "--domain", "acme.in"])
    cli.main()
    assert calls == [("Acme", {"country": "India", "website_domain": "acme.in"})]
