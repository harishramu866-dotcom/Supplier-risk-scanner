"""The path the New Scan tab takes (ScanRunner -> run_scan -> agent), with a fake model and a fake search."""

import json
from pathlib import Path

import pytest
from agent_fakes import FakeSearch, ScriptedModel, findings, reply, text, use

from risk_scanner import pipeline, research_agent
from risk_scanner import report as report_module
from risk_scanner.scan_runner import ScanRunner
from risk_scanner.validation import validate_report

SUMMARY = {"summary": "Acme has a labor finding.", "data_completeness_note": "Four categories are Unknown."}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SCAN_RESEARCHER", raising=False)
    monkeypatch.setattr(report_module, "generate_summary", lambda *args, **kwargs: SUMMARY)


def use_fake_agent(monkeypatch, model, search):
    real_agent_scan = research_agent.agent_scan
    monkeypatch.setattr(
        pipeline,
        "agent_scan",
        lambda name, context, log: real_agent_scan(name, context, log=log, client=model, search_fn=search),
    )


def test_a_dashboard_scan_streams_the_agents_trace_and_saves_a_valid_report(monkeypatch, tmp_path):
    model = ScriptedModel(
        reply(text("Starting with labor."), use("a", "search_web", query="acme strike")),
        reply(use("b", "submit_findings", **findings())),
    )
    use_fake_agent(monkeypatch, model, FakeSearch())

    job = ScanRunner().start("Acme Corp", {"country": "Taiwan", "website_domain": "acme.com"})
    assert job.wait(10)

    assert job.status == "done", job.error
    trace = job.lines()
    assert trace[0] == "Researcher: agent"
    assert "[turn 1] Starting with labor." in trace
    assert "[search 1/20] acme strike -> 1 results" in trace
    assert any(line.startswith("Overall risk: ") for line in trace)

    report = job.report
    validate_report(report)
    assert report["supplier_context"] == {"country": "Taiwan", "website_domain": "acme.com"}
    assert report["identity_check"]["status"] == "Confirmed"
    assert report["categories"]["labor"]["status"] == "Flagged"
    assert Path(job.report_path).parent.name == "reports"
    assert json.loads(Path(job.report_path).read_text(encoding="utf-8")) == report


def test_a_scan_that_hits_a_cap_says_so_in_the_saved_completeness_note(monkeypatch):
    model = ScriptedModel(*[reply(use(str(i), "search_web", query=f"q{i}")) for i in range(1, 4)])
    monkeypatch.setattr(pipeline, "agent_scan", lambda name, context, log: research_agent.agent_scan(
        name, context, log=log, client=model, search_fn=FakeSearch(), max_searches=1, max_turns=3
    ))

    job = ScanRunner().start("Acme Corp", None)
    assert job.wait(10)

    assert job.status == "done", job.error
    note = job.report["data_completeness_note"]
    assert note.startswith(SUMMARY["data_completeness_note"])
    assert "limit of 1 searches" in note and "limit of 3 model turns" in note
    assert all(c["status"] == "Unknown" for c in job.report["categories"].values())
    assert job.report["overall_risk"] == "Unknown"
    validate_report(job.report)


def test_a_model_error_midway_keeps_the_trace_and_saves_no_report(monkeypatch, tmp_path):
    class Exploding(ScriptedModel):
        def create(self, **kwargs):
            if self.calls:
                raise ValueError("garbled output from the model")
            return super().create(**kwargs)

    model = Exploding(reply(text("Starting."), use("a", "search_web", query="q")))
    use_fake_agent(monkeypatch, model, FakeSearch())

    job = ScanRunner().start("Acme Corp", None)
    assert job.wait(10)

    assert job.status == "error"
    assert "couldn't use" in job.error and "garbled" not in job.error
    assert "[turn 1] Starting." in job.lines()
    assert not (tmp_path / "reports").exists()
